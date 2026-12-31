{-# LANGUAGE OverloadedStrings #-}
module PlacementWire (comparePair, selectPlan, placement, workload, stats, result) where

import Control.Monad (when,unless)
import Data.Aeson
import Data.Aeson.Types (Parser)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import qualified Data.Text as T
import Qmtl.Placement.Choice
import Qmtl.Placement.Pair
import Qmtl.Strategy.Features (Counts(..))
import Qmtl.Strategy.Input (Candle,Datum)
import Qmtl.Strategy.Definition (Program)
import Qmtl.Strategy.Replay (Config,launch,run,inventory)
import Qmtl.Strategy.State (Evaluation(..))
import ReplayWire (recording,frame,config,parseEvent)
import StrategyWire (reason,strict,strategy)

placement :: Text -> Parser Layout
placement name = mapM label (T.unpack name) >>= reason . layout
  where
    label 'L' = pure Independent
    label 'I' = pure InProcess
    label 'R' = pure Remote
    label _ = fail "unsupported_operation"

result :: Report -> Value
result report = case selected report of
  Keep path -> object ["kind" .= String "keep","layout" .= code path]
  Prepare path gain -> object ["kind" .= String "prepare","layout" .= code path,"gain" .= gain]
  Hold why -> object ["kind" .= String "hold","reason" .= why]

stats :: Pair -> Value
stats pair =
  let (a,b,common)=counts pair
      (x,y)=private pair
      metric (Counts spread range) = object ["spread" .= spread,"range" .= range]
  in object ["A" .= metric a,"B" .= metric b,"producer" .= metric common,
             "total" .= metric (a<>b<>common),"inventory" .= [inventory x,inventory y]]

workload :: Object -> Parser (Pair,[Datum])
workload o = do
  (initial,inputs,_,_,_) <- pairedInput o
  pure (initial,inputs)

pairedInput :: Object -> Parser (Pair,[Datum],Program,[Candle],(Config,Config))
pairedInput o = do
  selectedPlan <- o .: "layout" >>= placement
  program <- o .: "strategy" >>= strategy >>= either (const (fail "invalid_type")) pure
  (left,bars,inputs) <- o .: "recording" >>= recording
  right <- o .: "other" >>= config
  how <- o .: "evaluation" >>= \label -> case (label::Text) of
    "reference" -> pure Reference
    "incremental" -> pure Incremental
    _ -> fail "invalid_action"
  pair <- reason (launchPair selectedPlan how program (left,right) bars)
  chunks <- o .:? "continuation" .!= [] :: Parser [[Object]]
  when (length chunks>64 || any (\xs -> null xs || length xs>1024) chunks) (fail "buffer_limit")
  extra <- mapM parseEvent (concat chunks)
  pure (pair,inputs++extra,program,bars,(left,right))

comparePair :: Object -> Parser Value
comparePair o = do
  strict o ["op","layout","strategy","recording","other","evaluation","details","continuation"]
  details <- o .: "details"
  (initial,inputs,program,history,(left,right)) <- pairedInput o
  when (details && length inputs>1200) (fail "buffer_limit")
  (pair,a,b) <- reason (traces initial inputs)
  -- Compare each private state to a separately instantiated, full local
  -- strategy. A difference identifies the first consumer and input record.
  let control cfg = reason (launch Reference program cfg history >>= (`run` inputs))
      difference xs ys = mismatch (1 :: Int) xs ys
      mismatch i (x:xs) (y:ys)
        | x==y = mismatch (i+1) xs ys
        | otherwise = Just i
      mismatch _ [] [] = Nothing
      mismatch i _ _ = Just i
  (_,first) <- control left
  (_,second) <- control right
  let extra = if details then ["A" .= map frame a, "B" .= map frame b] else []
  pure (object (["work" .= stats pair,"rows" .= [length a,length b],
                 "first_difference" .= [difference (map frame first) (map frame a),
                                        difference (map frame second) (map frame b)]]++extra))

selectPlan :: Object -> Parser Value
selectPlan o = do
  strict o ["op","k","h","rank","margin","residence","current","age","fallback","trials","search"]
  method <- maybe Worst (uncurry Lower) <$> o .: "rank"
  k <- o .: "k"
  h <- o .: "h"
  margin <- o .: "margin"
  residence <- o .: "residence"
  pricing <- reason (policy k h method margin residence)
  prior <- o .: "current" >>= traverse placement
  age <- o .: "age"
  fallback <- o .: "fallback" >>= mapM placement
  candidates <- o .: "trials" >>= mapM trial
  let byId = M.fromList candidates
  unless (length candidates==M.size byId) (fail "invalid_input")
  how <- o .: "search" :: Parser Text
  names <- case (how,prior) of
    ("listed",_) -> pure (map fst candidates)
    ("exhaustive",Just current) | length (locations current)<=6 -> pure (alternatives current)
    ("single",Just current) -> pure (neighborhood current)
    _ -> fail "invalid_input"
  let check missing = measurement missing (Left "unmeasured") 0 0
      plans = enumerate names (\x -> M.findWithDefault (check x) x byId)
  report <- reason (choose pricing (fmap (\current -> (current,age)) prior) fallback plans)
  pure (object ["selected" .= result report, "inspected" .= map code (inspected report),
     "refused" .= [(code x,why) | (x,why)<-refused report],
     "qualified" .= map code (qualified report)])
  where
    trial row = do
      strict row ["layout","cost","refusal","setup","crossings"]
      path <- row .: "layout" >>= placement
      when (length (locations path)>32) (fail "invalid_input")
      why <- row .: "refusal"
      prices <- row .: "cost"
      evidence <- case (why,prices) of
        (Just problem,Nothing) -> pure (Left problem)
        (Nothing,Just values) -> pure (Right values)
        _ -> fail "invalid_input"
      measured <- measurement path evidence <$> row .: "setup" <*> row .: "crossings"
      pure (path,measured)
