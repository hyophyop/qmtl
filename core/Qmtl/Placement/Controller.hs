{-# LANGUAGE OverloadedStrings #-}
-- | Recorded placement decisions for a single immutable subgraph. Layout
-- entries follow consumer order. Each consumer owns its own result cursor.
module Qmtl.Placement.Controller
  ( Versions, Resources, Output(..), Row, row, Client(..), Spec(..), open
  , Observation(..), Trial(..), Command(..), Event(..), State, step
  , Review(..), Decision(..), summary
  ) where

import Control.Monad (unless, when)
import qualified Data.Map.Strict as M
import Data.Maybe (fromMaybe,isJust)
import qualified Data.Set as S
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Placement.Choice as C
import qualified Qmtl.Placement.Identity as I
import Qmtl.Publication (Generation, serial, transfer)
import Qmtl.Strategy.Definition (validName)

type Versions = (Natural,Natural,Natural,Natural,Natural)
type Resources = (Natural,Natural,Natural,Natural)
type Limits = (Natural,Natural,Natural,Natural,Natural)
data Output = Ready !Integer | Held !Text | NoOutput deriving (Eq,Show)
data Row = Row !Natural ![I.SourceVersion] !Output deriving (Eq,Show)

row :: Natural -> [I.SourceVersion] -> Output -> Either Text Row
row n values output = do
  unless (n>0 && not (null values)) (Left "invalid_position")
  I.validateInputs values
  case output of
    Held why -> unless (validName why) (Left "invalid_input")
    Ready amount -> when (abs amount>9223372036854775807) (Left "overflow")
    NoOutput -> pure ()
  pure (Row n values output)

data Client = Client !Text !I.Rights !Limits !Generation !Row
data Spec = Spec
  { context :: !I.Context, producer :: !I.Access, observed :: !Integer, trigger :: !Natural
  , required :: ![Natural], consumers :: ![Client], initial :: !(Maybe C.Layout)
  , age :: !Natural, approved :: ![C.Layout], versions :: !Versions, untilWindow :: !Natural
  , inputKey :: !Text, loadKey :: !Text, rates :: !(Maybe Resources)
  , windows :: !Int, horizon :: !(Maybe Natural), residence :: !Natural, margin :: !Natural
  }

-- Input position, elapsed time including waits, age and queue wait.
data Observation = Observation !Text ![(Natural,Natural,Natural,Natural)] !Natural !Natural
data Trial = Trial !C.Layout !Text !Text !Natural ![Resources] !Natural ![Observation]
data Command = Assess !Text ![Trial] | Warm !Text !Text !Generation !Row
             | Commit !Text | Deliver !Text !Generation !Row
data Event = Event !Natural !Versions !Command
data Review = Review !C.Report ![(C.Layout,Text,Text)] ![(C.Layout,[Natural])] !(Maybe Natural)
data Decision = Decision !Text !(Maybe Review)
data Cursor = Cursor !Generation !Row
-- Eligibility and prices are immutable during warm-up. Only the remaining
-- forecast can change before a commit in the same approval scope.
data Basis = Fallback | Forecast !Natural !Natural ![C.Measurement] !Review
data Replacement = Replacement
  { proposal :: !Text, target :: !C.Layout, expiresAt :: !Natural
  , changing :: !(S.Set Text), compared :: !(S.Set Text), basis :: !Basis
  }
-- One frozen authorization per consumer and mode. Candidates share
-- this result, while each trial still checks independent delivery evidence.
data Reader = Reader !Text !Limits (Either Text ()) (Either Text ())
data State = State
  { spec :: !Spec, access :: ![Reader], running :: !(Maybe (C.Layout,Natural))
  , eligibleUntil :: !(Maybe Natural), pending :: !(Maybe Replacement)
  , cursors :: !(M.Map Text Cursor), lastWindow :: !(Maybe Natural)
  , attempts :: !(S.Set Text), retired :: !Bool, lineage :: !I.Lineage
  }

current :: State -> Maybe C.Layout
current s = fst <$> running s

time :: State -> Natural
time = fromMaybe 0 . lastWindow

open :: Spec -> Either Text State
open p = do
  let names = [name | Client name _ _ _ _ <- consumers p]
      distinct xs = length xs == S.size (S.fromList xs)
      credentials (Client name rights limits@(deadline,_,_,_,_) _ (Row _ sources _)) = do
        unless (validName name && deadline>0) (Left "invalid_policy")
        frozen <- I.snapshot (context p) sources (observed p) (trigger p) I.Immutable
        let reader = I.Access name rights frozen
        pure (Reader name limits (I.recompute reader) (() <$ I.reuse (producer p) [reader]))
      (a,b,c,d,e) = versions p
  unless (not (null names) && distinct names && length names<=16 &&
          all (>0) [a,b,c,d,e,untilWindow p] && all validName [inputKey p,loadKey p]) (Left "invalid_policy")
  unless (not (null (required p)) && all (>0) (required p) &&
          required p == S.toAscList (S.fromList (required p))) (Left "invalid_position")
  unless (distinct (approved p) && all ((==length names) . length . C.locations)
          (maybe id (:) (initial p) (approved p))) (Left "invalid_plan")
  _ <- C.policy (windows p) (horizon p) C.Worst (margin p) (residence p)
  clients <- mapM credentials (consumers p)
  let pinned = M.fromList [(name,Cursor gen r) | Client name _ _ gen r <- consumers p]
  seen <- I.pin [inputs | Client _ _ _ _ (Row _ inputs _) <- consumers p]
  let prior = fmap (\path -> (path,age p)) (initial p)
  pure (State p clients prior Nothing Nothing pinned Nothing S.empty False seen)

checkReader :: Spec -> Reader -> C.Site -> Observation -> Either Text ()
checkReader p (Reader _ (deadline,allowed,ageLimit,waitLimit,recovery) local shared)
            site (Observation _ rows backlog recovered) = do
  if site==C.Independent then local else shared
  unless ([n | (n,_,_,_) <- rows] == required p) (Left "required_input")
  when (any (\(_,elapsed,_,wait) -> wait>elapsed) rows) (Left "invalid_evidence")
  when (fromIntegral (length [() | (_,elapsed,_,_) <- rows, elapsed>deadline])>allowed) (Left "deadline")
  when (any (\(_,_,a,_) -> a>ageLimit) rows) (Left "stale_input")
  when (any (\(_,_,_,wait) -> wait>waitLimit) rows) (Left "queue_wait")
  when (backlog/=0) (Left "backlog")
  when (recovered>recovery) (Left "recovery")

eligible :: State -> Trial -> Either (Text,Text) ()
eligible s (Trial path input load expires _ _ readers)
  | path `notElem` approved p = refused "outside_approval"
  | input/=inputKey p || load/=loadKey p = refused "unmatched"
  | expires<=time s = refused "expired"
  | [n | Observation n _ _ _ <- readers] /= names = refused "coverage"
  | otherwise = mapM_ check (zip3 (access s) (C.locations path) readers)
  where
    p = spec s
    names = [n | Reader n _ _ _ <- access s]
    refused reason = Left ("",reason)
    check (reader@(Reader name _ _ _),site,seen) =
      either (\why -> Left (name,why)) Right (checkReader p reader site seen)

price :: Resources -> Resources -> Natural
price (a,b,c,d) (w,x,y,z) = a*w+b*x+c*y+d*z

choose :: State -> Maybe Natural -> [C.Measurement] -> Either Text C.Report
choose s remaining observations = do
  let p = spec s
  policy <- C.policy (windows p) remaining C.Worst (margin p) (residence p)
  C.choose policy (running s) (approved p) observations

assess :: State -> Text -> [Trial] -> Either Text (State,Decision)
assess s key choices = do
  let p = spec s
      evaluate trial@(Trial path _ _ expires samples setup _) =
        let costs = maybe [] (\r -> map (price r) samples) (rates p)
        in (path,expires,setup,costs,eligible s trial)
      rows = map evaluate choices
      failures = [(layout,name,why) | (layout,_,_,_,Left (name,why)) <- rows]
      prices = [(layout,xs) | (layout,_,_,xs,Right ()) <- rows]
      expiry = M.fromList [(layout,end) | (layout,end,_,_,Right ()) <- rows]
      common = minimum (untilWindow p : M.elems expiry) - time s
      expected = if isJust (rates p) then min common <$> horizon p else Nothing
      crossing = fromIntegral . length . filter (==C.Remote) . C.locations
      input = [C.measurement layout (either (Left . snd) (const (Right xs)) ok) setup (crossing layout)
              | (layout,_,setup,xs,ok) <- rows]
  unless (validName key && S.notMember key (attempts s)) (Left "duplicate_plan")
  unless (length choices<=64 && all (\(Trial path _ _ _ _ _ _) ->
           length (C.locations path)==length (consumers p)) choices) (Left "invalid_plan")
  report <- choose s expected input
  let base = s {pending=Nothing,eligibleUntil=current s >>= flip M.lookup expiry,
                attempts=S.insert key (attempts s)}
      evidence = Review report failures prices expected
      review = Just evidence
      proof = case expected of
        Nothing -> Fallback
        Just h -> Forecast (time s) (time s+h) input evidence
      prepare path end =
        let old = maybe (repeat Nothing) (map Just . C.locations) (current s)
            changed = S.fromList [name | (Client name _ _ _ _,was,site) <- zip3 (consumers p) old (C.locations path),
                                        was /= Just site]
        in base {pending=Just (Replacement key path end changed S.empty proof)}
  case C.selected report of
    C.Keep _ -> pure (base,Decision "kept" review)
    C.Hold _ -> pure (base,Decision "held" review)
    C.Prepare layout _ -> case M.lookup layout expiry of
      Just end -> pure (prepare layout end,Decision "prepared" review)
      Nothing -> Left "unqualified"

summary :: State -> (Maybe C.Layout, Maybe (Text,C.Layout), Bool, [(Text,Natural,Natural)])
summary s = (current s, candidate, isJust (eligibleUntil s),
             [(name,serial generation,n) | (name,Cursor generation (Row n _ _)) <- M.toAscList (cursors s)])
  where candidate = fmap (\r -> (proposal r,target r)) (pending s)

-- No second calculation for a same-window commit or an untimed fallback.
recheck :: State -> Basis -> Either Text (Maybe Review)
recheck _ Fallback = Right Nothing
recheck s (Forecast start end input (Review original failures prices _))
  | time s==start = Right Nothing
  | time s>=end = Right (updated 0 original {C.selected=C.Hold "review_required"})
  | otherwise = do
      let h = end-time s
      updated h <$> choose s (Just h) input
  where updated h report = Just (Review report failures prices (Just h))

commit :: State -> Replacement -> Either Text (State,Decision)
commit s r = do
  updated <- recheck s (basis r)
  let unchanged (Review result _ _ _) = case C.selected result of
        C.Prepare path _ -> path==target r
        _ -> False
      switch name item@(Cursor writer lastRow)
        | S.member name (changing r) = flip Cursor lastRow <$> transfer writer writer
        | otherwise = Right item
      released = s {pending=Nothing}
  if maybe True unchanged updated then do
    next <- M.traverseWithKey switch (cursors s)
    let active = released {running=Just (target r,0), eligibleUntil=Just (expiresAt r), cursors=next}
    pure (active,Decision "committed" updated)
  else pure (released,Decision "review_required" updated)

step :: State -> Event -> Either Text (State,Decision)
step before (Event at actual command)
  | at < time before = Left "invalid_time"
  | actual /= versions p || retired before = answer "review_required" (stop {retired=True})
  | at >= untilWindow p = answer "expired" stop
  | otherwise = case command of
      Assess key trials -> assess s key trials
      Deliver name gen value -> do
        Cursor writer old@(Row n prior _) <- cursor name
        let Row pos sources _ = value
        if gen/=writer then answer "ownership_lost" s
        else if not (isJust (eligibleUntil s)) then answer "unqualified" s
        else if old==value then answer "duplicate" s
        else if pos<=n then answer "conflict" stop {retired=True}
        else if pos/=n+1 then answer "gap" s {pending=invalidate name <$> pending s}
        else case I.extend prior sources (lineage s) of
          Left problem -> answer problem stop {retired=True}
          Right seen -> answer "applied" s {lineage=seen, cursors=M.insert name (Cursor gen value) (cursors s),
                                            pending=invalidate name <$> pending s}
      Warm key name gen value -> case pending s of
        Nothing -> unavailable
        Just r -> do
          unless (proposal r==key && S.member name (changing r)) (Left "invalid_plan")
          Cursor writer currentRow <- cursor name
          next <- transfer writer writer
          if next/=gen then answer "ownership_lost" s
          else if value/=currentRow then answer "warm_mismatch" s {pending=Nothing}
          else answer "compared" s {pending=Just r {compared=S.insert name (compared r)}}
      Commit key -> case pending s of
        Nothing -> unavailable
        Just r
          | proposal r/=key -> Left "invalid_plan"
          | changing r/=compared r -> answer "warming" s
          | otherwise -> commit s r
  where
    p = spec before
    fresh = case pending before of
      Just r | expiresAt r<=at -> Nothing
      other -> other
    elapsed = maybe 0 (at-) (lastWindow before)
    advance (path,lived) = (path,lived+elapsed)
    s = before {lastWindow=Just at,running=advance <$> running before,
                pending=fresh, eligibleUntil=eligibleUntil before >>= \end ->
                if at<end then Just end else Nothing}
    stop = s {eligibleUntil=Nothing,pending=Nothing}
    answer label state = Right (state,Decision label Nothing)
    unavailable = answer (if isJust (pending before) then "expired" else "not_prepared") s
    cursor name = maybe (Left "invalid_identity") Right (M.lookup name (cursors s))
    invalidate name r = r {compared=S.delete name (compared r)}
