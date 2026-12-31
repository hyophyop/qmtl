{-# LANGUAGE OverloadedStrings #-}
-- | Pure strategy state, with no order authority. A fill trigger is delivered
-- only after the ledger proves that both inventory and leaves have advanced.
module Qmtl.Strategy.State
  ( Evaluation(..), Intent(..), Extent(..), Step(..), DecisionState
  , start, advance, advanceWith, supply, produced, tick, expiry, activeQuotes, positions, latest, clock, due
  , Frozen, freeze, frozen, decide
  , signalPosition, barVersions, historyNeeds, privateView, invocations, barWindows, namedOutputs
  ) where

import Control.Monad (unless,when)
import qualified Data.Map.Strict as M
import qualified Data.Set as S
import qualified Data.Map.Lazy as Pending
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Plan (difference)
import qualified Qmtl.Stream as Q
import qualified Qmtl.Strategy.Composition as C
import Qmtl.Strategy.Definition
import Qmtl.Strategy.Input
import qualified Qmtl.Strategy.BarWindow as W
import qualified Qmtl.Strategy.Features as F

data Evaluation = Reference | Incremental deriving (Eq,Show)
data Extent = Full | Partial deriving (Eq,Show)
data Intent = Desired !Text !Natural | Bid !Extent !Text !Integer !Natural
            | Empty !Text | Withdraw !Text | Unchanged
            | Unavailable !Text !(Maybe Integer)
            deriving (Eq,Show)
data Step = Skipped !Text | Judged !Intent !(Maybe Integer) !(Maybe Integer)
          deriving (Eq,Show)

-- Keep the original arrival for freshness and the full source row for
-- distinguishing a retry from an input with different content at the same key.
data Book = Book !Stamp !Q.Quote deriving (Eq,Show)
data SignalRow = SignalRow !Natural !Integer !Integer !Integer deriving (Eq,Show)
data Cache = Single !Integer !(Either Integer Integer)
           | Series !Integer !(M.Map Natural Span) deriving (Eq,Show)
data DecisionState = State
  { program :: !Program, mode :: !Evaluation, current :: !Integer
  , books :: !(M.Map Text Book)
  , seen :: !(M.Map (Text,Natural) Q.Quote)
  , lastSequence :: !(M.Map Text (Q.Source,Natural))
  , history :: !Window, cached :: !(Maybe Cache)
  , computations :: !F.Counts
  , private :: !(Maybe C.Private), invocations :: ![C.Call]
  , barWindows :: !(M.Map W.Query W.Report), namedOutputs :: !C.Named
  , timer :: !(Maybe (Natural,Integer)), signal :: !(Maybe SignalRow)
  } deriving (Eq,Show)

allowsHistory :: Program -> Bool
allowsHistory p = case decision p of
  Composed c -> C.primaryHistory c
  Cross {} -> False
  _ -> True

start :: Evaluation -> Program -> Integer -> [Candle] -> Either Text DecisionState
start kind p cut bars = do
  _ <- bounded cut
  initial <- makeWindow cut bars
  unless (null bars || allowsHistory p) (Left "unsupported_alignment")
  let slots = case decision p of
        Composed c -> Just (C.initial c)
        _ -> Nothing
  pure (State p kind cut M.empty M.empty M.empty initial Nothing mempty slots [] M.empty M.empty Nothing Nothing)

privateView :: DecisionState -> Maybe (Natural,M.Map Text C.Cell)
privateView = fmap C.snapshot . private

clock :: DecisionState -> Integer
clock = current

positions :: DecisionState -> [(Text,Natural)]
positions = M.toAscList . fmap snd . lastSequence

activeQuotes :: DecisionState -> [(Text,Stamp,Q.Quote)]
activeQuotes s = [(name,t,q) | (name,Book t q)<-M.toAscList (books s)]

latest :: Text -> DecisionState -> Maybe (Stamp,Q.Quote)
latest name s = case M.lookup name (books s) of
  Just (Book t q) -> Just (t,q)
  Nothing -> Nothing

barVersions :: DecisionState -> [(Integer,Natural)]
barVersions = revisions . history

-- History is negotiated at the preparation cut. If the newest confirmed
-- close is expired or absent, request the scheduled window. A live earlier
-- anchor still requires all of its predecessors, including holes.
historyNeeds :: C.Checked -> DecisionState -> [(Integer,Natural)]
historyNeeds c s =
  [(required,n) | n <- S.toList (C.windows c)] ++
  [(selectedEnd cut spec (spanAt cut n (history s)),n) | spec <- S.toList (C.limits c), let n=W.count spec]
  where
    cut = current s
    required = minuteEnd cut

signalPosition :: DecisionState -> Maybe Natural
signalPosition s = case signal s of
  Just (SignalRow n _ _ _) -> Just n
  Nothing -> Nothing

expiry :: DecisionState -> Maybe (Natural,Integer)
expiry = timer

-- Do not invent a tie order. Explicit same-time events have the recorded
-- priority. A restore must catch up through the cut, including equality.
due :: Datum -> DecisionState -> Maybe (Natural,Integer)
due event s = do
  x@(_,end) <- timer s
  let t = applied (time event)
  if end<t || (end==t && message event==Restore) then Just x else Nothing

produced :: DecisionState -> F.Counts
produced = computations

hot :: Integer -> DecisionState -> Maybe (Either Integer Integer)
hot at s
  | mode s==Incremental, Just (Single end x)<-cached s, minuteEnd at==end = Just x
  | otherwise = Nothing

-- A new candle or correction clears the table. Reuse only the range
-- over the selected bars, never an earlier event's acceptance decision.
ranges :: C.Checked -> DecisionState -> (DecisionState,Natural -> Span)
ranges c s
  | mode s==Reference = (s,compute)
  | otherwise =
    let table = case cached s of
          Just (Series end ready) | end==minuteEnd cut -> ready
          _ -> cut `seq` bars `seq` Pending.fromSet compute counts
        counts = S.union (C.windows c) (S.map W.count (C.limits c))
        next = s {cached=Just (Series (minuteEnd cut) table)}
    in (next,\n -> Pending.findWithDefault (compute n) n table)
  where
    cut = current s
    bars = history s
    compute count = spanAt cut count bars

-- Optional pre-production for an authorized peer. A missing or late trigger
-- remains the consumer's own decision. Its order and inventory never move.
supply :: Bool -> Bool -> Datum -> DecisionState -> Either Text (F.Values,F.Counts)
supply priceShared rangeShared e s = case (message e,decision (program s)) of
  (Price m q,Quotes x ports _ _ _ _ _ _) | m==x -> do
    let at = applied (time e)
        price = if priceShared then Just (ports,q) else Nothing
        bars = if rangeShared && hot at s==Nothing then Just (at,history s) else Nothing
    F.provide price bars
  _ -> pure (F.local,mempty)

range :: F.Values -> DecisionState -> Either Text (DecisionState,Either Integer Integer)
range values s = case hot (current s) s of
  Just x -> pure (s,x)
  Nothing -> do
    (x,work) <- F.widthFor values (current s) (history s)
    pure (s {cached=Just (Single (minuteEnd (current s)) x),computations=computations s<>work},x)

judge :: F.Values -> Natural -> C.Cause -> DecisionState -> Either Text (DecisionState,Step)
judge values owned cause s = case decision (program s) of
  Composed c -> do
    earlier <- maybe (Left "recovery_required") Right (private s)
    let observed = occurred . fst <$> latest (C.primary c) s
        aligned (Book t q) =
          let use = case C.freshness c of
                Just age -> current s < received t + toInteger age
                Nothing -> Just (occurred t)==observed
          in if use then Just (Q.bid q,Q.ask q) else Nothing
        quotes = M.mapMaybe aligned (books s)
        (next,bars) = ranges c s
        required = requiredWidth (current s) . bars
        limited spec = boundedWidth (current s) spec (bars (W.count spec))
    C.Transition later outcome edge width calls proof outputs <- C.step c cause earlier quotes owned required limited
    let result = case outcome of
          C.Unready why at -> Unavailable why at
          C.Proposed C.Clear -> Empty (C.primary c)
          C.Proposed (C.Want px n) -> Bid Full (C.primary c) px n
          C.Requoted C.Leave -> Unchanged
          C.Requoted (C.Change px n) -> Bid Partial (C.primary c) px n
    pure (next {private=Just later,invocations=calls,barWindows=proof,namedOutputs=outputs},Judged result edge width)
  Target {} -> pure (s,Skipped "no_trigger")
  Quotes x ports minimumEdge limit cap size _ registered ->
    case latest x s of
      Nothing -> unavailable "quote" Nothing
      Just (_,q) -> do
        (raw,work) <- F.spreadFor values ports q
        edge <- case (registered,signal s) of
          (Nothing,_) -> pure (Just raw)
          (Just (Registration _ _ expr), Just (SignalRow _ value end _))
            | current s<end -> Just <$> evaluate raw value expr
          _ -> pure Nothing
        (next,window) <- range values s {computations=computations s<>work}
        case (edge,window) of
          (Nothing,_) -> pure (next,Judged (Unavailable "signal" Nothing) Nothing Nothing)
          (_,Left missing) -> pure (next,Judged (Unavailable "closed.minute" (Just missing)) edge Nothing)
          (Just ticks',Right width) -> do
            _ <- bounded width
            let result | ticks'>=minimumEdge && width<=toInteger limit && owned+size<=cap =
                           Bid Full x (Q.bid q) size
                       | otherwise = Empty x
            pure (next,Judged result edge (Just width))
  Cross x y ports cutoff size ttl -> case (latest x s,latest y s) of
    (Just (tx,qx),Just (ty,qy))
      | all (\t -> current s < received t + toInteger ttl) [tx,ty] -> do
          left <- bounded (difference ports qx)
          right <- bounded (difference ports qy)
          edge <- bounded (left-right)
          let intent | edge>=cutoff = Bid Partial x (Q.bid qx) size
                     | otherwise = Unchanged
          pure (s,Judged intent (Just edge) Nothing)
    _ -> unavailable "alignment" Nothing
  where
    unavailable why end = pure (s,Judged (Unavailable why end) Nothing Nothing)

tick :: Stamp -> DecisionState -> Either Text DecisionState
tick t s
  | applied t<current s = Left "invalid_time"
  | otherwise = Right s {current=applied t,invocations=[],barWindows=M.empty,namedOutputs=M.empty}

advance :: Natural -> Datum -> DecisionState -> Either Text (DecisionState,Step)
advance = advanceWith F.local

advanceWith :: F.Values -> Natural -> Datum -> DecisionState -> Either Text (DecisionState,Step)
advanceWith values owned event original = freeze event original >>= decide values owned

-- Only the observation boundary produces a frozen input. In particular, a
-- subsequently applied quote or fill cannot enter a delayed decision.
data Frozen = Needs !C.Cause !DecisionState | AtClose !DecisionState !C.Checked !Integer
            | Known !DecisionState !Step deriving (Eq,Show)

frozen :: Frozen -> DecisionState
frozen (Needs _ s) = s
frozen (AtClose s _ _) = s
frozen (Known s _) = s

decide :: F.Values -> Natural -> Frozen -> Either Text (DecisionState,Step)
decide values owned (Needs cause s) = judge values owned cause s
decide _ _ (AtClose s c close) = do
  (size,calls) <- C.closeStep c close
  pure (s {invocations=calls}, Judged (Desired (C.primary c) size) Nothing Nothing)
decide _ _ (Known s result) = pure (s,result)

expiration :: Decision -> Maybe (Text,Natural)
expiration (Quotes x _ _ _ _ _ (Expiring ttl) _) = Just (x,ttl)
expiration (Composed p) = (,) (C.primary p) <$> C.ttl p
expiration _ = Nothing

freeze :: Datum -> DecisionState -> Either Text Frozen
freeze event original = do
  when (at < current original) (Left "invalid_time")
  case message event of
    Price market q -> do
      inScope market
      let seqNo = Q.number q
          src = Q.origin q
          position = M.lookup market (lastSequence s)
      case position of
        Just (prev,n) -> do
          when (prev/=src) (Left "wrong_session")
          when (seqNo>n+1) (Left "gap")
        Nothing -> pure ()
      case M.lookup (market,seqNo) (seen s) of
        Just prior | prior==q -> skip "duplicate"
                   | otherwise -> Left "conflict"
        Nothing | Just (_,n) <- position, seqNo < n -> skip "outdated"
        Nothing -> do
          let next = s {books=M.insert market (Book t q) (books s)
                       ,seen=M.insert (market,seqNo) q (seen s)
                       ,lastSequence=M.insert market (src,seqNo) (lastSequence s)}
          case decision p of
            Target {} -> pure (Known next (Skipped "no_trigger"))
            Composed c | OnQuote `notElem` C.triggers c ||
                         (market/=C.primary c && C.freshness c==Nothing) ->
              pure (Known next (Skipped "no_trigger"))
            rule | Just (_,ttl) <- expiration rule -> do
              end <- bounded (received t+toInteger ttl)
              if at>=end
                -- This observation cannot install a new quote. A prior
                -- order still requires its own withdrawal at expiry.
                then pure (Known next {books=M.delete market (books next)} (
                           Judged (Unavailable "stale_quote" Nothing) Nothing Nothing))
                else pure (Needs C.QuoteArrival next {timer=Just (seqNo,end)})
            _ -> pure (Needs C.QuoteArrival next)
    -- The account owner must restore the opening balance before the
    -- strategy can observe any subsequent fills.
    Standing {} -> Left "invalid_checkpoint"
    Trade market _ _ _ _ -> do
      inScope market
      if OnFill `elem` triggers p then pure (Needs C.AppliedFill s) else skip "no_trigger"
    CancelledAt _ _ -> skip "no_trigger"
    -- Advancing an idle recording at a cut is not a delivery of an old
    -- timer key. Only a timer due at that cut can fire here.
    Advance -> case timer s of
      Just (n,end) | end==at -> do
        notice <- datum t (Alarm n)
        freeze notice original
      _ -> skip "no_trigger"
    Alarm ident -> case (timer s,decision p) of
      (Just (n,end),rule) | ident==n && at>=end, Just (x,_) <- expiration rule -> do
        slots <- case rule of
          Composed c -> maybe (Left "recovery_required") (pure . Just . C.expire c) (private s)
          _ -> pure (private s)
        let next = s {timer=Nothing,books=M.delete x (books s),private=slots}
        pure (Known next (Judged (Withdraw x) Nothing Nothing))
      (Just (n,_),_) | ident==n -> Left "early_timer"
      _ -> skip "superseded"
    Bar market b -> do
      inScope market
      unless (market==primaryMarket p && allowsHistory p) (Left "unsupported_alignment")
      (bars,change) <- addCandle (history s) b
      case change of
        Provisional -> skip "unconfirmed"
        Outdated -> skip "outdated"
        Repeated -> skip "duplicate"
        Accepted -> do
          let next = s {history=bars,cached=Nothing}
          case decision p of
            Composed c | OnBar `elem` C.triggers c -> pure (AtClose next c (closePrice b))
            Target x threshold size ->
              pure (Known next (Judged (Desired x (if closePrice b>=threshold then size else 0)) Nothing Nothing))
            _ -> pure (Known next (Skipped "no_trigger"))
    SignalValue v value end -> do
      case decision p of
        Quotes _ _ _ _ _ _ _ (Just _) -> pure ()
        _ -> Left "invalid_port"
      let row = SignalRow v value end (occurred t)
      case signal s of
        Just prev@(SignalRow ver _ _ _)
          | ver==v -> if row==prev then skip "duplicate" else Left "conflict"
          | ver>v -> skip "outdated"
        _ -> pure (Known s {signal=Just row} (Skipped "no_trigger"))
    Restore -> skip "restored"
  where
    t = time event
    at = applied t
    s = original {current=at,invocations=[],barWindows=M.empty,namedOutputs=M.empty}
    p = program s
    inScope m = unless (m `elem` marketNames p) (Left "wrong_scope")
    skip label = pure (Known s (Skipped label))
