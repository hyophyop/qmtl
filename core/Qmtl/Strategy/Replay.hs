{-# LANGUAGE OverloadedStrings #-}
-- | A recording-only interpreter. No credential, IO handle or transport is
-- accessible to the program. Reservations and notices share one owner.
module Qmtl.Strategy.Replay
  ( Config(..), Replay, Frame(..), Report(..), launch, launchFor, apply, applyWith, run
  , Arrival, Recommendation, Staged, accept, recommend, stage, commit
  , forceInput, forceProposal, forceReservation, forceFrame
  , view, ledger, inventory, slot, marketViews
  ) where

import Control.Monad (unless,when)
import Data.Foldable (foldlM)
import Data.Text (Text)
import Data.Map.Strict (Map)
import qualified Data.Map.Strict as M
import qualified Data.Text as T
import Numeric.Natural (Natural)
import Qmtl.Execution.Account hiding (Trade)
import qualified Qmtl.Execution.Account as A
import Qmtl.Execution.Authority
import Qmtl.Execution.Planner
import Qmtl.Strategy.Definition
import qualified Qmtl.Strategy.Composition as C
import Qmtl.Strategy.Input
import qualified Qmtl.Strategy.BarWindow as W
import Qmtl.Strategy.State
import qualified Qmtl.Strategy.Features as F
import qualified Qmtl.Stream as Q

data Config = Config
  { cut :: !Integer, initialInventory :: !Natural, riskLimit :: !Natural
  , firstOrder :: !Natural, maxAge :: !Natural, policyEnd :: !Integer
  } deriving (Eq,Show)

-- The second market of a cross-market strategy owns an independent
-- order slot. Only the first input may initialize a confirmed balance.
data Secondary = Single | AtStart !Scope | Observing !Scope !(Maybe Text) deriving (Eq,Show)

type Working = (Text,Integer,Natural)
type MarketView = (Text,Natural,Maybe Working)

data Replay = Replay
  { owner :: !Scope, settings :: !Config, state :: !DecisionState, book :: !Account
  , currentOrder :: !(Maybe Text), nextId :: !Natural, peer :: !Secondary
  } deriving (Eq,Show)

data Report = Idle | Declined !Text | Recorded !Issued deriving (Eq,Show)
data Frame = Frame
  { event :: !Datum, automatic :: !Bool, result :: !Step, proposed :: !Plan
  , report :: !Report, held :: !Natural, watermark :: ![(Text,Natural)]
  , alarm :: !(Maybe (Natural,Integer)), ledgerVersion :: !Natural
  , using :: !Natural, locked :: !Natural, free :: !Integer
  , privateState :: !(Maybe (Natural,Map Text C.Cell)), operationCalls :: ![C.Call]
  , selectedWindows :: ![(W.Query,W.Report)], observations :: !C.Named
  , openOrder :: !(Maybe Working), signalAt :: !(Maybe Natural), marketsState :: ![MarketView]
  } deriving (Eq,Show)

view :: Replay -> DecisionState
view = state

ledger :: Replay -> Account
ledger = book

inventory :: Replay -> Natural
inventory r = initialInventory (settings r) + purchases (owner r) (book r)

slot :: Replay -> Maybe Order
slot r = currentOrder r >>= (\k -> order k (book r))

activeOrder :: Maybe Order -> Maybe Working
activeOrder (Just existing) | leaves existing>0 =
  let (p,n)=working existing in Just (orderId (offer existing),p,n)
activeOrder _ = Nothing

marketViews :: Replay -> [MarketView]
marketViews r = case peer r of
  Single -> []
  AtStart y -> pair y Nothing
  Observing y outstanding -> pair y outstanding
  where
    name k = let (_,_,_,m) = coordinates k in m
    pair y outstanding =
      [(name (owner r),inventory r,activeOrder (slot r)),
       (name y,purchases y (book r),activeOrder (outstanding >>= (\k -> order k (book r))))]

launch :: Evaluation -> Program -> Config -> [Candle] -> Either Text Replay
launch = launchFor "instance"

launchFor :: Text -> Evaluation -> Program -> Config -> [Candle] -> Either Text Replay
launchFor name evaluation program config history = do
  let begin = cut config
  _ <- bounded (policyEnd config)
  unless (all (\n -> n<=9223372036854775807)
    [firstOrder config,initialInventory config,riskLimit config,maxAge config]
    && firstOrder config>0 && maxAge config>0) (Left "invalid_size")
  s <- start evaluation program begin history
  scopeKey <- scope "recording" name "simulated" (primaryMarket program)
  a <- account "simulated" (riskLimit config)
  let restorePeer = fmap AtStart . scope "recording" name "simulated"
  secondary <- case decision program of
    Cross _ y _ _ _ _ -> restorePeer y
    Composed c | Just _ <- C.freshness c, [_,y] <- C.markets c -> restorePeer y
    _ -> pure Single
  pure (Replay scopeKey config s a Nothing (firstOrder config) secondary)

-- A simulated venue accepts an open immediately, while cancellation remains
-- pending until the recording supplies its cumulative final. A price change
-- is confirmed separately, after it has been consumed and recorded.
data Pending = Done !Report | Opening !Submission | Reducing !Text | Repricing !Text !Integer
  deriving (Eq,Show)

-- The reservation is part of the state carried to the last check. Holding a
-- candidate is distinct from having authority to write its command.
prepare :: Plan -> Replay -> Either Text (Replay,Pending)
prepare proposal r = case proposal of
  Keep -> pure (r,Done Idle)
  Reconcile why -> pure (r,Done (Declined why))
  Create p n -> do
    request <- buy ("O"<>T.pack (show (nextId r))) (owner r) p n
    let a = book r
    case reserve (version a) (generation a) request a of
      Left why -> pure (r,Done (Declined why))
      Right reservedBook -> pure (r {book=reservedBook},Opening request)
  Stop ident -> pure (r,Reducing ident)
  Amend ident ticks' -> pure (r,Repricing ident ticks')

send :: Pending -> Replay -> Either Text (Replay,Report)
send proposal r = case proposal of
  Done report' -> pure (r,report')
  Opening request -> do
    let ident = orderId request
    case issue Exposure (Open request) of
      Left why -> do
        released <- discardUnsent gen ident a
        pure (r {book=released,nextId=nextId r+1},Declined why)
      Right (issued,receipt) -> do
        (confirmedBook,_) <- applyNotice (Acknowledged ident) issued
        pure (r {book=confirmedBook,currentOrder=Just ident,nextId=nextId r+1},Recorded receipt)
  Reducing ident -> case issue (Reduction ident) (Cancel ("C"<>suffix) ident) of
    Left why -> pure (r,Declined why)
    Right (updated,receipt) -> pure (r {book=updated,nextId=nextId r+1},Recorded receipt)
  Repricing ident ticks' -> do
    let modifier = "M"<>suffix
    case issue Exposure (Reprice modifier ident ticks') of
      Left why -> pure (r,Declined why)
      Right (issued,receipt) -> do
        (updated,_) <- applyNotice (AmendFinal modifier) issued
        pure (r {book=updated,nextId=nextId r+1},Recorded receipt)
  where
    suffix = T.pack (show (nextId r))
    a = book r
    gen = generation a
    now = clock (state r)
    (_,_,_,market) = coordinates (owner r)
    fresh = maybe False (\(t,_) -> now<received t+toInteger (maxAge (settings r))) (latest market (state r))
    issue purpose' cmd =
      let until' = case purpose' of
            Reduction _ -> now+1
            _ -> policyEnd (settings r)
          bound = fromInteger (max 0 (until'-now))
          policy = Permit (owner r) purpose' gen until' (Bounded bound 0) Nothing Nothing
          proof = Evidence now now gen True fresh True (Just Process) Process True
      in consume policy proof (version a) cmd a

-- A matched fill and the position it changes have one logical application
-- cut. Each intermediate type admits exactly the next processing stage.
data Cause = Unmatched | Observed !Frozen | Settled !Step deriving (Eq,Show)
data Arrival = Arrival !Bool !Datum !Replay !Cause deriving (Eq,Show)
data Recommendation = Suppressed !Replay | Chosen !Bool !Datum !Replay !Step !Plan deriving (Eq,Show)
data Staged = Silent !Replay | Prepared !Bool !Datum !Replay !Step !Plan !Pending deriving (Eq,Show)

arrive :: Bool -> Replay -> Datum -> Either Text Arrival
arrive synthetic original e = do
  s <- tick (time e) (state original)
  let nextPeer = case peer original of
        AtStart other -> Observing other Nothing
        other -> other
      r = original {state=s,peer=nextPeer}
      record next effect = pure (Arrival synthetic e next effect)
      observe next = freeze e (state next) >>= record next . Observed
      marketName k = let (_,_,_,m) = coordinates k in m
      scopeFor m | m==marketName (owner r) = Right (owner r)
                 | Observing other _ <- peer r, m==marketName other = Right other
                 | otherwise = Left "wrong_scope"
  case message e of
    Standing market k p n -> case peer original of
      AtStart other -> do
        unless (marketName other==market) (Left "wrong_scope")
        unless (applied (time e)==cut (settings r)) (Left "invalid_checkpoint")
        prior <- buy k other p n
        updated <- restoreWorking prior (book r)
        record r {book=updated,peer=Observing other (Just k)} (Settled (Skipped "standing"))
      _ -> Left "invalid_checkpoint"
    Trade market k ident size conditional -> do
      expected <- scopeFor market
      case order k (book r) of
        Nothing | conditional -> record r Unmatched
                | otherwise -> Left "recovery_required"
        Just existing -> do
          -- Check scope even for duplicate matches.
          unless (scopeOf (offer existing)==expected) (Left "wrong_scope")
          (updated,change) <- applyNotice (A.Trade k ident size) (book r)
          case change of
            Duplicate -> record r (Settled (Skipped "duplicate"))
            AppliedFill who _ | who==expected -> observe r {book=updated}
            _ -> Left "wrong_scope"
    CancelledAt ident cumulative -> do
      (updated,change) <- applyNotice (CancelFinal ident cumulative) (book r)
      record r {book=updated} (Settled (Skipped (if change==Duplicate then "duplicate" else "confirmed")))
    _ -> observe r

recommend :: F.Values -> Arrival -> Either Text Recommendation
recommend values (Arrival synthetic e r cause) = case cause of
  Unmatched -> pure (Suppressed r)
  Observed input -> decide values (inventory r) input >>= uncurry (select synthetic e r)
  Settled step -> select synthetic e r (state r) step

select :: Bool -> Datum -> Replay -> DecisionState -> Step -> Either Text Recommendation
select synthetic e r next output = do
  let a = book r
      (_,_,_,name) = coordinates (owner r)
      best = Q.bid . snd <$> latest name next
  snap <- snapshot (version a,inventory r) (version a,slot r)
  let selected = plan snap best output
  pure (Chosen synthetic e r {state=next} output selected)

stage :: Recommendation -> Either Text Staged
stage (Suppressed r) = pure (Silent r)
stage (Chosen synthetic e r output change) = do
  (reservedBook,pending) <- prepare change r
  pure (Prepared synthetic e reservedBook output change pending)

commit :: Staged -> Either Text (Replay,[Frame])
commit (Silent r) = pure (r,[])
commit (Prepared synthetic e r output change pending) = do
  (next,record) <- send pending r
  let after = book next
      active = activeOrder (slot next)
      row = Frame e synthetic output change record (inventory next) (positions (state next))
            (expiry (state next)) (version after) (used after) (reserved after) (available after)
            (privateView (state next)) (invocations (state next))
            (M.toAscList (barWindows (state next))) (namedOutputs (state next))
            active (signalPosition (state next)) (marketViews next)
  pure (next,[row])

-- Optional probes force observations explicitly, without traversing the
-- entire retained input history. The default evaluation policy is unchanged.
forceInput :: Arrival -> ()
forceInput (Arrival _ _ r cause) =
  let s = case cause of
        Observed frozenInput -> frozen frozenInput
        _ -> state r
  in inventory r `seq` positions s `seq` clock s `seq` expiry s `seq` ()

forceProposal :: Recommendation -> ()
forceProposal (Suppressed _) = ()
forceProposal (Chosen _ _ _ chosen proposal) =
  proposal `seq` case chosen of
    Skipped why -> why `seq` ()
    Judged intent edge width ->
      let forceNumber = maybe () (\n -> n `seq` ())
      in intent `seq` forceNumber edge `seq` forceNumber width

forceReservation :: Staged -> ()
forceReservation (Silent _) = ()
forceReservation (Prepared _ _ r _ _ pending) =
  pending `seq` available (book r) `seq` reserved (book r) `seq` ()

forceFrame :: Frame -> ()
forceFrame row = report row `seq` held row `seq` using row `seq` locked row `seq` free row `seq` ()

accept :: Replay -> Datum -> Either Text (Arrival,[Frame])
accept r e = do
  (before,expired) <- case due e (state r) of
    Nothing -> pure (r,[])
    Just (n,t) -> do
      when (t<clock (state r)) (Left "recovery_required")
      triggered <- stamp t t t >>= (\when' -> datum when' (Alarm n))
      arrive True r triggered >>= recommend F.local >>= stage >>= commit
  appliedInput <- arrive False before e
  pure (appliedInput,expired)

apply :: Replay -> Datum -> Either Text (Replay,[Frame])
apply = applyWith F.local

applyWith :: F.Values -> Replay -> Datum -> Either Text (Replay,[Frame])
applyWith values r e = do
  (input,expired) <- accept r e
  (after,rows) <- recommend values input >>= stage >>= commit
  pure (after,expired++rows)

run :: Replay -> [Datum] -> Either Text (Replay,[Frame])
run initial events = do
  (final,acc) <- foldlM one (initial,[]) events
  pure (final,reverse acc)
  where
    one (r,acc) e = do
      (next,rows) <- apply r e
      let accumulated = reverse rows ++ acc
      accumulated `seq` pure (next,accumulated)
