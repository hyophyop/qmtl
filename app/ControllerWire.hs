{-# LANGUAGE OverloadedStrings #-}
module ControllerWire (run,errors) where

import Control.Monad (unless,when)
import Data.Aeson
import Data.Aeson.Types (Parser)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Qmtl.Placement.Controller
import qualified Qmtl.Placement.Choice as C
import qualified Qmtl.Placement.Identity as I
import Qmtl.Publication (generation)
import Qmtl.Strategy.Definition (validName)
import PlacementWire (placement,result)
import StrategyWire (strict,reason)

errors :: [Text]
errors = ["lineage_conflict","invalid_identity","invalid_lineage","invalid_position","invalid_generation",
          "invalid_policy","invalid_plan","duplicate_plan","empty_plan","unqualified"]

rights :: Text -> Parser I.Rights
rights label = case label of
  "none" -> pure I.NoAccess
  "read" -> pure I.PublicationOnly
  "source" -> pure I.SourceOnly
  "compute" -> pure I.ComputeOnly
  "read_source" -> pure I.PublicationAndSource
  "read_compute" -> pure I.PublicationAndCompute
  "source_compute" -> pure I.SourceAndCompute
  "both" -> pure I.Both
  _ -> fail "unsupported_schema"

inputs :: Value -> Parser [I.SourceVersion]
inputs value = do
  records <- parseJSON value
  mapM (\(src,v,n,key) -> reason (I.sourceVersion src v n key)) records

decisionRow :: Value -> Parser Row
decisionRow value = do
  (n,values,kind,contents) <- parseJSON value
  meaning <- case (kind :: Text,contents) of
    ("ready",number) -> Ready <$> parseJSON number
    ("held",String why) -> pure (Held why)
    ("none",Null) -> pure NoOutput
    _ -> fail "invalid_input"
  sources <- inputs values
  reason (row n sources meaning)

client :: Object -> Parser Client
client item = do
  strict item ["name","rights","limits","generation","row"]
  Client <$> item .: "name" <*> (item .: "rights" >>= rights)
         <*> item .: "limits" <*> (item .: "generation" >>= reason . generation)
         <*> (item .: "row" >>= decisionRow)

initialState :: Object -> Parser State
initialState item = do
  strict item ["operation","context","producer","source","observed","order","required",
               "consumers","current","age","approved","versions","until","input","load",
               "rates","k","h","residence","margin"]
  tag <- item .: "operation"
  unless (tag==String "placement@1") (fail "unsupported_schema")
  (graph,artifact,world,domain,cut,part,schema) <- item .: "context"
  c <- reason (I.context graph artifact world domain cut part schema)
  (name,grants) <- item .: "producer"
  unless (validName name) (fail "invalid_identity")
  permitted <- rights grants
  sources <- item .: "source" >>= inputs
  at <- item .: "observed"
  order <- item .: "order"
  snap <- reason (I.snapshot c sources at order I.Immutable)
  window <- item .: "k" :: Parser Integer
  unless (window>0 && window<=4096) (fail "invalid_policy")
  policy <- Spec c (I.Access name permitted snap) at order <$> item .: "required"
      <*> (item .: "consumers" >>= mapM client) <*> (item .: "current" >>= traverse placement)
      <*> item .: "age" <*> (item .: "approved" >>= mapM placement) <*> item .: "versions"
      <*> item .: "until" <*> item .: "input" <*> item .: "load" <*> item .: "rates"
      <*> pure (fromInteger window) <*> item .: "h" <*> item .: "residence" <*> item .: "margin"
  reason (open policy)

trial :: Object -> Parser Trial
trial o = do
  strict o ["layout","input","load","expires","windows","setup","readers"]
  let examine (name,samples,remaining,delay) = Observation name samples remaining delay
  Trial <$> (o .: "layout" >>= placement) <*> o .: "input" <*> o .: "load"
        <*> o .: "expires" <*> o .: "windows" <*> o .: "setup"
        <*> (map examine <$> o .: "readers")

event :: Object -> Parser Event
event o = do
  kind <- o .: "kind" :: Parser Text
  let check keys = strict o (["at","versions","kind"]++keys)
      hand constructor = constructor <$> o .: "consumer" <*> (o .: "generation" >>= reason . generation)
                                     <*> (o .: "row" >>= decisionRow)
  action <- case kind of
    "review" -> check ["id","trials"] >> (Assess <$> o .: "id" <*> (o .: "trials" >>= mapM trial))
    "warm" -> check ["id","consumer","generation","row"] >> (o .: "id" >>= hand . Warm)
    "commit" -> check ["id"] >> (Commit <$> o .: "id")
    "deliver" -> check ["consumer","generation","row"] >> hand Deliver
    _ -> fail "unsupported_operation"
  Event <$> o .: "at" <*> o .: "versions" <*> pure action

frame :: State -> Decision -> Value
frame state (Decision label review) =
  let (active,candidate,enabled,positions) = summary state
      showReview (Review report rejected prices h) = object
        ["preview" .= result report, "rejected" .= [(C.code l,n,why) | (l,n,why) <- rejected],
         "prices" .= M.fromList [(C.code l,values) | (l,values) <- prices],
         "qualified" .= map C.code (C.qualified report),"horizon" .= h]
  in object ["result" .= label,"current" .= fmap C.code active,"publishing" .= enabled,
             "pending" .= fmap (\(key,l) -> (key,C.code l)) candidate,"positions" .= positions,
             "review" .= fmap showReview review]

run :: Object -> Parser Value
run o = do
  strict o ["op","plan","events"]
  start <- o .: "plan" >>= initialState
  events <- o .: "events"
  when (length events>256) (fail "buffer_limit")
  let go _ [] = pure []
      go prior (item:items) = do
        action <- event item
        (next,output) <- reason (step prior action)
        (frame next output :) <$> go next items
  rows <- go start events
  pure (object ["frames" .= rows])
