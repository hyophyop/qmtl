{-# LANGUAGE OverloadedStrings #-}
-- | GRAPH-TAGQUERY. All events here belong to one recorded scope. A matching
-- notification can invalidate a binding, but only a complete authoritative
-- snapshot can establish it or grant a reader access.
module Qmtl.Subscription
  ( Book, Scope, scope, Screen, screen, Line(..), Event(..), Answer(..)
  , Port, port, spreadPort, View(..), Result(..), Cut(..), open, step, transition, inspect, tapes, resolved
  ) where

import Control.Monad (foldM, unless, when)
import Data.Graph (SCC(..), stronglyConnComp)
import Data.Maybe (mapMaybe)
import qualified Data.Map.Strict as M
import qualified Data.Set as S
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)
import Qmtl.Discovery
import Qmtl.Plan (Tags)
import qualified Qmtl.Production as P
import Qmtl.Publication (Generation)
import Qmtl.Strategy.Definition (validName)

data Scope = Scope !Text !Text !Integer !Text deriving (Eq,Show)
scope :: Text -> Text -> Integer -> Text -> Either Text Scope
scope world domain asOf partition
  | all validName [world,domain,partition] = Right (Scope world domain asOf partition)
  | otherwise = Left "invalid_scope"

-- The dependency list is over immutable stream versions in this finite DAG.
data Port = Port !Text !Text !Text deriving (Eq,Show)

port :: Text -> Text -> Text -> Either Text Port
port schema unit timing
  | all (\x -> T.length x <= 80 && not (T.null (T.strip x))) [schema,unit,timing] =
      Right (Port schema unit timing)
  | otherwise = Left "invalid_port"

spreadPort :: Port
spreadPort = Port "spread@1" "ticks" "event"

incompatible :: Line -> Maybe Text
incompatible (Line _ _ _ _ (Port s u t))
  | s/=schema = Just "schema_mismatch"
  | u/=unit = Just "unit_mismatch"
  | t/=timing = Just "timing_mismatch"
  | otherwise = Nothing
  where Port schema unit timing = spreadPort

data Line = Line !Member !Tags ![Member] !P.Mode !Port deriving (Eq,Show)
data Screen = Screen !Natural !(S.Set Member) !(S.Set Member) deriving (Eq,Show)

screen :: Natural -> [Member] -> [Member] -> Either Text Screen
screen revision visible granted = do
  let distinct rows = length rows == S.size (S.fromList rows)
  unless (revision>0 && distinct visible && distinct granted) (Left "invalid_catalog")
  pure (Screen revision (S.fromList visible) (S.fromList granted))

data Event
  = Snapshot !Scope !Screen
  | Catalog !Scope !Screen ![Line]
  | LookupFailed !Scope !Text
  | Notice !Text !(Maybe Query) !Natural ![Member]
  | Publish !Member !Generation !Natural !Integer !Natural
  | Correct !Member !Generation !Natural !Integer !Natural !Natural
  | Transfer !Member !Generation
  | Restore !Member !Generation !Natural ![Natural]
  | Stop !Text
  deriving (Eq,Show)

data Answer = Ready ![Natural] | Warming | Repair | Waiting | Multiple | Denied | Reload | Unready !Text deriving (Eq,Show)
type Point = (Member,Natural)
data View = View !Natural ![Point] !Answer deriving (Eq,Show)
data Cut = Cut !Text ![Point] ![Point] deriving (Eq,Show)
data Result = Result !Text ![Cut] ![Text] deriving (Eq,Show)

data Reader = Reader !Query !(Maybe Binding) !Discovery deriving (Eq,Show)
type Readers = M.Map Text Reader
type Feeds = M.Map Member P.Tape
data Book = Book !Scope !(M.Map Member Line) !Screen !Readers !Feeds deriving (Eq,Show)

tapes :: Book -> [(Member,P.Tape)]
tapes (Book _ _ _ _ producers) = M.toAscList producers

catalogMap :: [Line] -> Either Text (M.Map Member Line)
catalogMap catalog = do
  let dictionary = M.fromList [(m,line) | line@(Line m _ _ _ _) <- catalog]
      keys = M.keysSet dictionary
      valid (Line (Member name v) _ deps _ _) =
        validName name && v>0 && all (`S.member` keys) deps
          && length deps == S.size (S.fromList deps)
      acyclic (AcyclicSCC _) = True
      acyclic (CyclicSCC _) = False
      components = stronglyConnComp [(m,m,deps) | Line m _ deps _ _ <- catalog]
  when (length catalog > 8) (Left "buffer_limit")
  unless (length catalog == M.size dictionary && all valid catalog && all acyclic components)
         (Left "invalid_catalog")
  pure dictionary

emptyTape :: Line -> Either Text P.Tape
emptyTape (Line _ _ _ mode _) = P.empty mode

open :: Scope -> [Line] -> [(Text,Query)] -> Either Text Book
open key catalog queries = do
  dictionary <- catalogMap catalog
  let initial = M.fromList [(name, Reader q Nothing WaitingForInput) | (name,q) <- queries]
  unless (not (null queries) && length queries == M.size initial &&
          all (validName . fst) queries) (Left "unsupported_query")
  feeds <- traverse emptyTape dictionary
  pure (Book key dictionary (Screen 0 S.empty S.empty) initial feeds)

-- Only an active, authorized resolution can supply historical publications.
resolved :: Text -> Book -> Either Text (Natural,Integer,[(Member,P.Tape)])
resolved name (Book (Scope _ _ cutoff _) _ _ watches feeds) =
  case M.lookup name watches of
    Just (Reader _ _ (Bound b)) -> do
      entries <- mapM (\m -> maybe (Left "invalid_catalog") (Right . (,) m) (M.lookup m feeds)) (members b)
      pure (version b,cutoff,entries)
    _ -> Left "eligibility_changed"

targets :: Reader -> [Member]
targets (Reader _ _ (Bound b)) = members b
targets _ = []

positions :: Feeds -> Reader -> [Point]
positions feeds r = [(key,P.committed t) | key <- targets r, Just t <- [M.lookup key feeds]]

-- The cache holds at most what tailValues reads from the durable publication
-- log. Re-materialization never calls the underlying spread operator.
answer :: Feeds -> Reader -> Answer
answer feeds r@(Reader _ _ d) = case d of
  Bound _ | any ((/=P.Producing) . P.state) sources -> Repair
          | length sources/=length (targets r) || any ((<2) . length) windows -> Warming
          | otherwise -> Ready (map sum windows)
  WaitingForInput -> Waiting
  Ambiguous -> Multiple
  Stopped -> Denied
  Refresh -> Reload
  Unavailable why -> Unready why
  where
    sources = mapMaybe (`M.lookup` feeds) (targets r)
    windows = map P.tailValues sources

inspect :: Book -> (Natural, M.Map Text View)
inspect (Book _ _ (Screen revision _ _) watches feeds) = (revision, fmap asView watches)
  where
    asView r@(Reader _ _ d) = View (case d of Bound b -> version b; _ -> revision)
      (positions feeds r) (answer feeds r)

-- Attach incoming readers before removing outgoing readers. At no time does
-- an overlapping handoff retire a producer that still has demand.
-- Observers need the publisher's actual outcome, including fenced and
-- out-of-order attempts. Do not infer a gap from a requested position.
type Transition = (Book,Result,Maybe (Member,Natural,P.Outcome))

change :: Text -> Screen -> Readers -> Book -> Either Text Transition
change action screen' next (Book key dictionary _ previous feeds) = do
  let match m = M.keysSet (M.filter (\r -> m `elem` targets r) next)
      revise m t = do
        let want = match m
        connected <- foldM (flip P.subscribe) t (S.toList want)
        foldM (flip P.unsubscribe) connected [n | n <- P.readers t, n `S.notMember` want]
      cut name =
        let old = maybe [] (positions feeds) (M.lookup name previous)
            now = maybe [] (positions feeds) (M.lookup name next)
        in if map fst old==map fst now then Nothing
           else Just (Cut name old [(m,n+1) | (m,n) <- now])
      changes = mapMaybe cut (S.toAscList (M.keysSet previous `S.union` M.keysSet next))
  updated <- M.traverseWithKey revise feeds
  pure (Book key dictionary screen' next updated, Result action changes [],Nothing)

step :: Book -> Event -> Either Text (Book,Result)
step book event = do
  (next,result,_) <- transition book event
  pure (next,result)

transition :: Book -> Event -> Either Text Transition
transition book@(Book key@(Scope _ _ cutoff _) dictionary active@(Screen rev _ _) watches feeds) event =
  case event of
    LookupFailed requested name -> do
      unless (key==requested) (Left "wrong_scope")
      Reader q pin _ <- reader name
      change "lookup_failed" active (M.insert name (Reader q pin (Unavailable "lookup_failed")) watches) book
    Catalog requested next@(Screen v _ _) additions -> do
      unless (key==requested) (Left "wrong_scope")
      let incoming = M.fromList [(m,row) | row@(Line m _ _ _ _) <- additions]
          overlap = M.intersectionWith (==) incoming dictionary
          fresh = M.difference incoming dictionary
      if v<rev then unchanged "old" else do
        unless (length additions == M.size incoming && and overlap) (Left "invalid_catalog")
        if v==rev && not (M.null fresh) then change "conflict" active (fmap pause watches) book
        else do
          extended <- catalogMap (M.elems dictionary ++ M.elems fresh)
          added <- traverse emptyTape fresh
          transition (Book key extended active watches (M.union feeds added)) (Snapshot requested next)
    Snapshot requested next@(Screen v visible allowed) -> do
      unless (key==requested) (Left "wrong_scope")
      unless ((visible `S.union` allowed) `S.isSubsetOf` M.keysSet dictionary) (Left "invalid_catalog")
      let labels (Line _ ts _ _ _) = ts
          candidates = fmap labels (M.restrictKeys dictionary visible)
          mismatch m = M.lookup m dictionary >>= incompatible
          resolve (Reader q pin _) =
            let d = discoverWith mismatch q v candidates allowed pin
            in Reader q (case d of Bound binding -> Just binding; _ -> pin) d
      if v<rev then unchanged "old"
      else if v==rev && active/=next
        then change "conflict" active (fmap pause watches) book
        else change "snapshot" next (fmap resolve watches) book
    Notice name candidate v members' -> do
      r@(Reader q _ resolution) <- reader name
      let expected = case resolution of Bound b -> members b; _ -> []
      if v<rev then unchanged "old"
      else if maybe False (/=q) candidate then unchanged "unrelated"
      else if v==rev && candidate==Just q && expected==members' then unchanged "duplicate"
      else change "refresh" active (M.insert name (pause r) watches) book
    Stop name -> reader name >> change "stopped" active (M.delete name watches) book
    Publish m generation pos at ticks -> publish m generation pos at ticks Nothing
    Correct m generation pos at ticks original -> publish m generation pos at ticks (Just original)
    Transfer m from -> producer m >>= P.handover from >>= \t -> save m "transferred" t [] Nothing
    Restore m w n history -> producer m >>= P.confirm w n history >>= \t -> save m "restored" t [] Nothing
  where
    publish m generation pos at ticks original = do
      when (at>cutoff) (Left "noncausal_input")
      row <- P.publication pos at ticks original
      t <- producer m
      let (new,outcome) = P.append generation row t
          label = case outcome of
            P.Added -> "published"
            P.Fenced -> "ownership_lost"
            P.NeedHistory -> "recovery_required"
            P.Duplicate -> "duplicate"
            P.Gap -> "gap"
            P.Conflict -> "conflict"
          applied = if outcome==P.Added then P.readers new else []
      save m label new applied (Just (m,pos,outcome))
    reader name = maybe (Left "unsupported_query") Right (M.lookup name watches)
    producer m = maybe (Left "invalid_catalog") Right (M.lookup m feeds)
    pause (Reader q binding _) = Reader q binding Refresh
    unchanged name = Right (book,Result name [] [],Nothing)
    save m label t applied notice = Right
      (Book key dictionary active watches (M.insert m t feeds), Result label [] applied,notice)
