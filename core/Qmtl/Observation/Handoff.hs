{-# LANGUAGE OverloadedStrings #-}
-- | An ordered consumer of published values. Publication, receipt and
-- application have separate owners. The only way to create a consumer is
-- through a current binding and a verified prefix of each producer's tape.
module Qmtl.Observation.Handoff
  ( State, empty, refresh, Action(..), Stamp(..), step
  , Report(..), Position(..), Selection(..), Frozen(..)
  ) where

import Control.Monad (foldM, unless, when)
import Data.List (mapAccumL)
import qualified Data.Map.Strict as M
import qualified Data.Set as S
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Discovery (Member)
import qualified Qmtl.Production as P
import Qmtl.Strategy.Definition (validName)
import Qmtl.Subscription (Book, resolved)

data Stamp = Stamp !Text !Natural !Integer
type Origin = (Member,Natural,Natural,Natural) -- generation, history start, protected live start
data Action
  = Protect !Stamp !Text !Natural !Natural ![Origin]
  | Receive !Stamp !Member !Natural !Natural !Integer !Natural !(Maybe Natural)
  | Apply !Stamp !Member !Natural
  | Recover !Stamp !Member
  | Freeze !Stamp !Text !Natural

data Receipt = Receipt !P.Entry !Integer !Natural deriving (Eq,Show)
data Applied = Applied !Receipt !Integer !Natural deriving (Eq,Show)
data Lane = Lane
  { writer :: !Natural, start :: !Natural, boundary :: !Natural, protected :: !Natural
  , records :: !(M.Map Natural Receipt), overrun :: !(Maybe (Natural,P.Entry))
  , repairThrough :: !(Maybe Natural)
  , committed :: !Natural, latest :: !(Maybe Applied)
  }
data Consumer = Consumer
  { query :: !Text, revision :: !Natural, clock :: !Text, policy :: !Natural
  , now :: !Integer, cutoff :: !Integer, capacity :: !Natural
  , lanes :: !(M.Map Member Lane), deliveries :: !Natural, applications :: !Natural
  , triggers :: !(S.Set Text)
  }
data State = Empty | Tracking !Consumer | Blocked !Text

data Position = Position !Member !Natural !Natural !Natural !Natural ![(Natural,Natural)]
data Selection = Selection !Member !Natural !Integer !Natural !Integer !Integer !Natural !(Maybe Natural) !Natural
data Frozen = Frozen !Text !Natural ![Selection]
data Report = Report !Text !Text !Natural !Stamp !Natural !Natural ![Position] !(Maybe Frozen)
            | Stopped !Text

empty :: State
empty = Empty

-- Match the ordered, unique binding once. A current binding can still
-- require more publications before it is safe to advance a decision.
active :: Book -> Consumer -> Either Text (M.Map Member P.Tape,Bool)
active book c = do
  (v,_,tapes) <- resolved (query c) book
  unless (v==revision c && map fst tapes==M.keys (lanes c)) (Left "eligibility_changed")
  let paired = zip (M.elems (lanes c)) (map snd tapes)
      current (lane,tape) = writer lane==P.writer tape
      ready (lane,tape) = P.state tape==P.Producing &&
        maybe True (<=P.committed tape) (repairThrough lane)
  unless (all current paired) (Left "session_changed")
  pure (M.fromDistinctAscList tapes,all ready paired)

-- A failed append is not a receipt. Preserve the observed high water while
-- requiring the original writer to restore the prefix and close its gap.
refresh :: Book -> Maybe (Member,Natural,P.Outcome) -> State -> State
refresh book changed previous@(Tracking c) =
  case active book c of
    Left why -> Blocked why
    Right (tapes,_)
      | Just (m,n,outcome) <- changed
      , Just lane <- M.lookup m (lanes c)
      , Just tape <- M.lookup m tapes ->
          case outcome of
            P.Gap ->
              let pending = lane {repairThrough=max (Just n) (repairThrough lane)}
              in Tracking c {lanes=M.insert m pending (lanes c)}
            P.Conflict -> Blocked "quarantined"
            P.Added | Just row <- P.publishedAt n tape, not (agrees lane n row) -> Blocked "quarantined"
            _ -> previous
      | otherwise -> previous
refresh _ _ previous = previous

agrees :: Lane -> Natural -> P.Entry -> Bool
agrees lane n entry =
  maybe True (\(Receipt seen _ _) -> seen==entry) (M.lookup n (records lane)) &&
  maybe True (\(lost,seen) -> n/=lost || seen==entry) (overrun lane)

-- History always starts at a consumer-specific lower bound. The reference
-- must be in that prefix, not just on the writer's longer tape.
inScope :: Natural -> P.Entry -> Bool
inScope first row = let (_,_,original) = P.details row in maybe True (>=first) original

protect :: Book -> Stamp -> Text -> Natural -> Natural -> [Origin] -> Either Text Consumer
protect book (Stamp basis version at) name rev size origins = do
  (binding,untilTime,tapes) <- resolved name book
  unless (rev==binding && [m | (m,_,_,_) <- origins]==map fst tapes) (Left "eligibility_changed")
  unless (version>0 && validName basis && at>=0) (Left "invalid_clock")
  unless (size>0 && size<=64) (Left "buffer_limit")
  let make (offset,acc) ((m,t),(_,generation,first,live)) = do
        unless (generation==P.writer t) (Left "session_changed")
        unless (P.state t==P.Producing) (Left "recovery_required")
        let end = P.committed t
        unless (first>0 && first<=end+1 && live>0 && live<=end+1) (Left "gap")
        let rows = [(n,row) | (n,row) <- P.published t, n>=first]
        mapM_ (\(_,row) -> do
          let (time,_,_) = P.details row
          when (time>at || time<0) (Left "noncausal_input")
          unless (inScope first row) (Left "invalid_correction")) rows
        let seen = M.fromDistinctAscList
              [(n,Receipt row at i) | ((n,row),i) <- zip rows [offset+1..]]
            lane = Lane generation first end live seen Nothing Nothing (first-1) Nothing
        pure (offset+fromIntegral (length rows),M.insert m lane acc)
  (count,opened) <- foldM make (0,M.empty) (zip tapes origins)
  pure (Consumer name rev basis version at untilTime size opened count 0 S.empty)

high :: Lane -> Natural
high lane = max (maybe 0 fst (overrun lane))
                (maybe (start lane-1) fst (M.lookupMax (records lane)))

-- Sparse positions can be very far apart. Do not enumerate the missing values.
gaps :: Lane -> [(Natural,Natural)]
gaps lane =
  let advance next n = (n+1,[(next,n-1) | next<n])
      (after,skips) = mapAccumL advance (start lane) (M.keys (records lane))
  in concat skips ++ [(after,high lane) | after<=high lane]

report :: Text -> Consumer -> Maybe Frozen -> (State,Report)
report label c frozen =
  let describe (m,l) = Position m (writer l) (boundary l) (high l) (committed l) (gaps l)
      stamp = Stamp (clock c) (policy c) (now c)
  in (Tracking c,Report label (query c) (revision c) stamp (deliveries c) (applications c)
                        (map describe (M.toAscList (lanes c))) frozen)

select :: (Member,Lane) -> Maybe Selection
select (m,l) = do
  Applied (Receipt row received i) applied rank <- latest l
  let (t,v,original) = P.details row
  pure (Selection m (committed l) t v received applied rank original i)

freeze :: Consumer -> Text -> Natural -> Either Text (State,Report)
freeze c trigger stateVersion
  | not (validName trigger) || stateVersion==0 = Left "invalid_observation"
  | S.member trigger (triggers c) = Left "duplicate_trigger"
  | any ((/=Nothing) . overrun) sources = held "overflow"
  | any (not . null . gaps) sources = held "gap"
  | any (\l -> committed l<boundary l) sources = held "warming"
  | Just values <- mapM select (M.toAscList sources) =
      Right (report "frozen" c {triggers=S.insert trigger (triggers c)}
                    (Just (Frozen trigger stateVersion values)))
  | otherwise = held "warming"
  where
    sources = lanes c
    held label = Right (report label c Nothing)

step :: Book -> State -> Action -> Either Text (State,Report)
step book Empty (Protect stamp name rev size origins) = do
  c <- protect book stamp name rev size origins
  pure (report "protected" c Nothing)
step _ Empty _ = Left "invalid_observation"
step _ (Blocked why) _ = Right (Blocked why,Stopped why)
step _ (Tracking _) (Protect {}) = Left "invalid_observation"
step book (Tracking previous) action = do
  (tapes,ready) <- active book previous
  let whenReady (Stamp basis version at) continue = do
        unless (basis==clock previous && at>=now previous) (Left "invalid_clock")
        unless (version==policy previous) (Left "wrong_policy")
        let c = previous {now=at}
        if ready then continue c
          else Right (Tracking c,Stopped "recovery_required")
      source m = maybe (Left "wrong_scope") Right (M.lookup m (lanes previous))
      save label c m l = Right (report label c {lanes=M.insert m l (lanes c)} Nothing)
      hold why = Right (Blocked why,Stopped why)
  case action of
    Freeze stamp trigger version -> whenReady stamp $ \c -> freeze c trigger version
    Receive stamp m generation n t ticks link -> whenReady stamp $ \c -> do
      l <- source m
      value <- P.publication n t ticks link
      let record = Receipt value (now c) (deliveries c+1)
          counted = c {deliveries=deliveries c+1}
          pending = M.size (snd (M.split (max (boundary l) (committed l)) (records l)))
      unless (t>=0 && t<=now c && t<=cutoff c) (Left "noncausal_input")
      unless (n>=protected l && n>=start l) (Left "invalid_position")
      unless (maybe True (\p -> p<=committed l && M.member p (records l)) link)
             (Left "invalid_correction")
      tape <- maybe (Left "wrong_scope") Right (M.lookup m tapes)
      if generation/=writer l then hold "session_changed"
      else if maybe False (/=value) (P.publishedAt n tape) then hold "quarantined"
      else case M.lookup n (records l) of
          Just (Receipt old _ _) | old/=value -> hold "quarantined"
                                 | otherwise -> save "duplicate" counted m l
          Nothing
            | Just _ <- overrun l -> Left "recovery_required"
            | fromIntegral pending >= capacity c -> save "overflow" counted m l {overrun=Just (n,value)}
            | otherwise ->
                let updated = l {records=M.insert n record (records l)}
                in save (if null (gaps updated) then "received" else "gap") counted m updated
    Apply stamp m n -> whenReady stamp $ \c -> do
      l <- source m
      unless (n>=start l) (Left "invalid_position")
      case M.lookup n (records l) of
        _ | n<=committed l -> save "duplicate" c m l
        Just row | n==committed l+1 ->
          let rank = applications c+1
          in save "applied" c {applications=rank} m l {committed=n,latest=Just (Applied row (now c) rank)}
        _ -> save (if null (gaps l) then "pending_input" else "gap") c m l
    Recover stamp m -> whenReady stamp $ \c -> do
      l <- source m
      tape <- maybe (Left "wrong_scope") Right (M.lookup m tapes)
      let end = maybe (high l) (max (high l)) (repairThrough l)
          rows = [(n,row) | (n,row) <- P.published tape, n>=start l, n<=end]
          matches (n,row) =
            let (t,_,_) = P.details row
            in t>=0 && t<=now c && inScope (start l) row && agrees l n row
          missing = filter (\(n,_) -> M.notMember n (records l)) rows
          restored = M.fromDistinctAscList [(n,Receipt v (now c) i) | ((n,v),i) <- zip missing [deliveries c+1..]]
      if P.committed tape < end then save "recovery_required" c m l
      else if not (all matches rows) then hold "quarantined"
      else save "recovered" c {deliveries=deliveries c+fromIntegral (length missing)}
                            m l {records=M.union (records l) restored, overrun=Nothing, repairThrough=Nothing}
