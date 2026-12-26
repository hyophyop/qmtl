{-# LANGUAGE OverloadedStrings #-}
module SubscriptionWire (run) where

import Control.Monad (unless, when)
import Data.Aeson hiding (Result)
import Data.Aeson.Types (Parser)
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Discovery
import Qmtl.Plan (tags)
import qualified Qmtl.Production as P
import Qmtl.Publication (generation)
import Qmtl.Subscription
import StrategyWire (strict,reason)

type QueryRow = (Text,Text,Text,Text,[Text])
type MemberRow = (Text,Natural)

query :: QueryRow -> Parser (Text,Query)
query (name,match,expect,membership,names) = do
  ts <- reason (tags names)
  check <- case match of
    "any" -> pure Any
    "all" -> pure All
    _ -> fail "unsupported_query"
  cardinality <- case expect of
    "one" -> pure One
    "many" -> pure Many
    _ -> fail "unsupported_query"
  how <- case membership of
    "fixed" -> pure Fixed
    "following" -> pure Following
    _ -> fail "unsupported_query"
  pure (name, Query ts check how cardinality)

line :: (Text,Natural,[Text],[MemberRow],Text) -> Parser Line
line (name,v,labels,parents,mode) = do
  ts <- reason (tags labels)
  source <- case mode of
    "collection" -> pure P.Collected
    "demand" -> pure P.OnDemand
    _ -> fail "unsupported_operation"
  pure (Line (Member name v) ts (map (uncurry Member) parents) source)

readScope :: Object -> Parser Scope
readScope o = do
  (world,domain,cut,partition) <- o .: "scope"
  reason (scope world domain cut partition)

initial :: Object -> Parser Book
initial o = do
  strict o ["scope","operation","catalog","queries"]
  operation <- o .: "operation"
  unless (operation==("published_spread_ticks@1"::Text)) (fail "unsupported_operation")
  key <- readScope o
  catalog <- o .: "catalog" >>= mapM line
  readers <- o .: "queries" >>= mapM query
  when (length catalog>8 || length readers>6) (fail "buffer_limit")
  reason (open key catalog readers)

event :: Object -> Parser Event
event o = do
  kind <- o .: "kind" :: Parser Text
  let member = uncurry Member <$> o .: "member"
      rows key = map (uncurry Member) <$> o .: key
      owner = o .: "writer" >>= reason . generation
  case kind of
    "snapshot" -> do
      strict o ["kind","scope","revision","visible","allowed"]
      key <- readScope o
      v <- o .: "revision"
      seen <- rows "visible"
      grants <- rows "allowed"
      Snapshot key <$> reason (screen v seen grants)
    "notice" -> do
      strict o ["kind","name","query","revision","members"]
      name <- o .: "name"
      criteria <- o .:? "query" >>= traverse query
      case criteria of
        Just (target,_) | target/=name -> fail "wrong_scope"
        _ -> Notice name (snd <$> criteria) <$> o .: "revision" <*> rows "members"
    "publish" -> do
      strict o ["kind","member","writer","n","time","ticks"]
      Publish <$> member <*> owner <*> o .: "n" <*> o .: "time" <*> o .: "ticks"
    "transfer" -> do
      strict o ["kind","member","writer"]
      Transfer <$> member <*> owner
    "restore" -> do
      strict o ["kind","member","writer","n","tail"]
      Restore <$> member <*> owner <*> o .: "n" <*> o .: "tail"
    "stop" -> strict o ["kind","name"] >> Stop <$> o .: "name"
    _ -> fail "unsupported_operation"

point :: (Member,Natural) -> (Text,Natural,Natural)
point (Member name rev,n) = (name,rev,n)

view :: View -> Value
view (View revision inputs result) =
  object ["resolution" .= revision, "positions" .= map point inputs,
          "state" .= status,"value" .= sums]
  where
    (status,sums) = case result of
      Ready x -> ("ready"::Text, Just x)
      Warming -> ("warming",Nothing)
      Repair -> ("recovery_required",Nothing)
      Waiting -> ("waiting_input",Nothing)
      Multiple -> ("ambiguous",Nothing)
      Denied -> ("stopped",Nothing)
      Reload -> ("refresh",Nothing)

trial :: Book -> Result -> Value
trial b (Result outcome changes applied) =
  let (revision,readers)=inspect b
      cut (Cut name old new) = (name,map point old,map point new)
      writer (Member name rev,t) =
        object ["member" .= (name,rev), "writer" .= P.writer t, "n" .= P.committed t,
                "state" .= show (P.state t),"readers" .= P.startPositions t]
  in object ["membership" .= fmap view readers, "revision" .= revision,
             "result" .= outcome, "applied" .= applied, "cuts" .= map cut changes,
             "producers" .= map writer (tapes b)]

run :: Object -> Parser Value
run o = do
  strict o ["op","plan","events"]
  book <- o .: "plan" >>= initial
  xs <- o .: "events" >>= mapM event
  when (length xs>64) (fail "buffer_limit")
  let go _ [] = pure []
      go b (x:rest) = do
        (next,result) <- reason (step b x)
        (trial next result :) <$> go next rest
  frames <- go book xs
  pure (object ["frames" .= frames])
