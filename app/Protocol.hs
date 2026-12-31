{-# LANGUAGE OverloadedStrings #-}
module Protocol (respond, respondWith) where

import Control.Monad (unless)
import Data.Aeson hiding (pairs)
import Data.Aeson.Types (Parser, parseEither)
import qualified Data.Aeson.KeyMap as KM
import qualified Data.ByteString as BS
import qualified Data.Map.Strict as M
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)
import Qmtl.Discovery
import Qmtl.Plan
import qualified Qmtl.Publication as P
import Qmtl.Stream
import qualified StrategyWire as SW
import qualified ForecastWire as FW
import qualified SubscriptionWire as Sub
import qualified PlacementWire as PW
import qualified ControllerWire
import qualified HandoffWire
import qualified IntentWire
import DispatchWire (dispatchRequest)
import ReplayWire (replayRequest,checkInputs)
import PolicyWire (policy)
import qualified BookWire
import qualified RebalanceWire
import qualified CampaignWire

-- The gateway rejects duplicate JSON object members before transport. The
-- domain boundary below also rejects unknown fields and operation versions.
respond :: BS.ByteString -> Value
respond = snd . respondWith (\o -> (,) () <$> request o)

-- A refused request invalidates any provisional journal state.
respondWith :: (Object -> Parser (a,Value)) -> BS.ByteString -> (Maybe a,Value)
respondWith parseInput bs = case eitherDecodeStrict' bs >>= parseEither parseInput of
  Right (next,value) -> (Just next, object ["ok" .= True, "value" .= value])
  Left err -> (Nothing, object (("ok" .= False) : refusal err))
  where
    -- Never echo raw JSON, credentials, parser messages or secret values.
    refusal err = case T.stripPrefix "Error in $: " (T.pack err) of
      Just t | t `elem` publicErrors -> ["error" .= t]
             | Just path <- FW.delayedPath t ->
                 ["error" .= String "noncausal_input", "bidRise@1" .= path]
      _ -> ["error" .= String "invalid_input"]

publicErrors :: [Text]
publicErrors = ["invalid_resources","invalid_price"] ++ ControllerWire.errors ++ HandoffWire.errors ++ IntentWire.errors ++ FW.errors ++ SW.errors ++ BookWire.errors ++ RebalanceWire.errors ++ CampaignWire.errors ++
  ["invalid_tags","unsupported_operation","unsupported_ir","unknown_field","invalid_source_port",
   "unknown_port","duplicate_port","missing_port","unsupported_query","unsupported_window",
   "unsupported_market","unsupported_storage","invalid_type","forbidden","read_revoked",
   "unknown_world","invalid_quote","conflict","wrong_session","buffer_limit","invalid_source",
   "invalid_checkpoint","invalid_observation","invalid_position","ambiguous","waiting_input",
   "invalid_action","invalid_catalog","ownership_lost","unsupported_rule","unqualified","different_lineage","invalid_generation","gap"]

only :: Object -> [Key] -> Parser ()
only o allowed = unless (all (`elem` allowed) (KM.keys o)) (fail "unknown_field")

valueIs :: Object -> Key -> Text -> String -> Parser ()
valueIs o key expected reason = do
  value <- o .: key
  unless (value == expected) (fail reason)

domain :: Either Text a -> Parser a
domain = either (fail . T.unpack) pure

parseTags :: Object -> Parser Tags
parseTags o = o .: "tags" >>= domain . tags

parsePlan :: Object -> Parser DataPlan
parsePlan o = do
  only o ["ir","source","output"]
  ir <- o .: "ir"
  unless (ir == (1 :: Int)) (fail "unsupported_ir")
  src <- o .: "source"
  dest <- o .: "output"
  valueIs src "type" "quote_ticks" "invalid_type"
  operation <- dest .: "op" :: Parser Text
  case operation of
    "publish@1" -> do
      only src ["op","type","provider","instrument"]
      only dest ["op","storage","tags"]
      valueIs src "op" "market@1" "unsupported_operation"
      valueIs src "provider" "demo" "unsupported_market"
      valueIs src "instrument" "BTC" "unsupported_market"
      valueIs dest "storage" "questdb@1" "unsupported_storage"
      PublishDemo <$> parseTags dest
    "observe@1" -> do
      only src ["op","tags","type","match","expect","membership"]
      only dest ["op","spread","mean"]
      valueIs src "op" "tag_query@1" "unsupported_operation"
      valueIs src "match" "all" "unsupported_query"
      valueIs src "expect" "one" "unsupported_query"
      valueIs src "membership" "fixed" "unsupported_query"
      diff <- dest .: "spread"
      mean <- dest .: "mean"
      only diff ["op","ports"]
      only mean ["op","input","last"]
      valueIs diff "op" "subtract_ticks@1" "unsupported_operation"
      valueIs mean "op" "mean@1" "unsupported_operation"
      valueIs mean "input" "spread" "invalid_source_port"
      window <- mean .: "last"
      unless (window == (3 :: Int)) (fail "unsupported_window")
      ObserveThree <$> parseTags src <*> (diff .: "ports" >>= domain . ports)
    _ -> fail "unsupported_operation"

-- Canonical shape used for comparisons. Every other property is fixed by the
-- constructor and wire revision. Swapping port values changes this identity.
logical :: DataPlan -> Value
logical plan = case plan of
  PublishDemo ts -> object ["ir" .= (1::Int), "kind" .= String "publish", "tags" .= tagList ts]
  ObserveThree ts p -> object ["ir" .= (1::Int), "kind" .= String "analyze",
                               "tags" .= tagList ts, "ports" .= bindings p]

parseAction :: Text -> Parser Action
parseAction action = case action of
  "publish" -> pure Append
  "analyze" -> pure Analyze
  "lookup" -> pure Lookup
  "evaluate" -> pure Evaluate
  "simulate" -> pure Simulate
  "withdraw" -> pure Withdraw
  "campaign" -> pure Campaign
  "fit" -> pure Fit
  "forecast" -> pure Forecast
  "grade" -> pure Grade
  "receive" -> pure Receive
  "promote" -> pure Promote
  "order" -> pure Order
  _ -> fail "invalid_action"

ready :: Object -> Parser Value
ready o = do
  only o ["op","services","events","storage","published","contiguous"]
  services <- o .: "services"
  events <- o .: "events"
  storage <- o .: "storage"
  published <- o .: "published"
  contiguous <- o .: "contiguous"
  let deps | not services = ServicesUnavailable
           | not events = EventsUnavailable
           | not storage = StorageUnavailable
           | otherwise = Progress published contiguous
      state action = case readiness deps action of
        Ready -> "ready"
        Blocked reason -> reason
        Waiting reason -> reason
  pure (object ["publish" .= state Append, "analyze" .= state Analyze,
                "fit" .= state Fit, "forecast" .= state Forecast, "grade" .= state Grade,
                "receive" .= state Receive, "lookup" .= state Lookup, "order" .= state Order, "promote" .= state Promote])

matchSource :: Object -> Parser Value
matchSource o = do
  only o ["op","tags","catalog","version"]
  wanted <- parseTags o
  rows <- o .: "catalog" :: Parser [(Text, Natural, [Text])]
  gen <- o .: "version"
  pairs <- mapM (\(k,v,ts) -> do
    unless (not (T.null k) && v > 0) (fail "invalid_catalog")
    t <- domain (tags ts)
    pure (Member k v, t)) rows
  let catalog = M.fromList pairs
  unless (length pairs == M.size catalog) (fail "invalid_catalog")
  case discover (Query wanted All Fixed One) gen catalog (M.keysSet catalog) Nothing of
    Bound b -> case members b of
      [Member k v] -> pure (object ["stream" .= k, "version" .= v, "resolution" .= version b])
      _ -> fail "invalid_catalog"
    WaitingForInput -> fail "waiting_input"
    Ambiguous -> fail "ambiguous"
    _ -> fail "invalid_catalog"

checked :: Either Fault a -> Parser a
checked = either (fail . message) pure
  where
    message (Conflict _) = "conflict"
    message WrongSession = "wrong_session"
    message InvalidSource = "invalid_source"
    message (BufferLimit _) = "buffer_limit"
    message BadCheckpoint = "invalid_checkpoint"
    message _ = "invalid_quote"

parseSource :: Object -> Parser Source
parseSource o = do
  (provider, stream, rev, session) <- o .: "source_key"
  checked (source provider stream rev session)

type Row = (Natural,Integer,Integer,Integer)

readRow :: Source -> Row -> Parser Quote
readRow src (n,t,b,a) = checked (quote src n (t*1000) b a Nothing)

renderRow :: Quote -> Row
renderRow q = (number q, atMicros q `div` 1000, bid q, ask q)

positionResponse :: Object -> Parser Value
positionResponse o = do
  only o ["op","source_key","rows"]
  src <- parseSource o
  qs <- o .: "rows" >>= mapM (readRow src)
  (c,_,dup) <- checked (replay (begin src 4096) qs)
  pure (object ["max_seen" .= highWater c,"contiguous" .= position c,
                "missing" .= missing c, "duplicates" .= dup, "history" .= map renderRow (history c)])

observe :: Object -> Parser Value
observe o = do
  only o ["op","source_key","dag","history","live","resume"]
  src <- parseSource o
  plan <- o .: "dag" >>= parsePlan
  p <- case plan of
    ObserveThree _ b -> pure b
    _ -> fail "invalid_observation"
  past <- o .: "history" >>= mapM (readRow src)
  live <- o .: "live" >>= mapM (readRow src)
  (c,_,_) <- checked (replay (begin src 4096) past)
  resume <- o .: "resume"
  start <- if resume then checked (restore src 4096 (snapshot c)) else pure c
  (final, fresh, dup) <- checked (replay start live)
  let results = compute p final
      row obs = (sequenceId obs, differenceTicks obs, sumOfThree obs)
  pure (object ["contiguous" .= position final, "missing" .= missing final,
                "duplicates" .= dup, "applied" .= map sequenceId results,
                "new" .= map number fresh, "results" .= map row results,
                "mean_denominator" .= (3::Int)])

ownership :: Object -> Parser Value
ownership o = do
  only o ["op","active","offered"]
  active <- o .: "active" >>= domain . P.generation
  offered <- o .: "offered" >>= domain . P.generation
  toJSON . P.serial <$> domain (P.transfer active offered)

publication :: Object -> Parser Value
publication o = do
  only o ["op","source_key","active","offered","recorded","batch"]
  src <- parseSource o
  active <- o .: "active" >>= domain . P.generation
  offered <- o .: "offered" >>= domain . P.generation
  recorded <- o .: "recorded" >>= mapM (readRow src)
  batch <- o .: "batch" >>= mapM (readRow src)
  decision <- domain (P.decideAppend active offered src recorded batch)
  pure $ toJSON $ case decision of
    P.Duplicate -> []
    P.Extend q rest -> map renderRow (q:rest)

request :: Object -> Parser Value
request o = do
  op <- o .: "op" :: Parser Text
  case op of
    "subscriptions" -> Sub.run o
    "strategyPlan" -> SW.compileRequest o
    "researchPlan" -> FW.prepare o
    "researchRun" -> FW.run o
    "comparePair" -> PW.comparePair o
    "placementHandoff" -> ControllerWire.run o
    "selectPlan" -> PW.selectPlan o
    "orderPlan" -> IntentWire.orderPlan o
    "accountReplay" -> dispatchRequest o
    "strategyReplay" -> replayRequest o
    "recordingInputs" -> checkInputs o
    "policyCheck" -> policy o
    "book" -> BookWire.replay o
    "campaignBook" -> BookWire.chargedBook o
    "rebalance" -> RebalanceWire.preview o
    "diversification" -> RebalanceWire.diversification o
    "allocationSeries" -> RebalanceWire.series o
    "campaignPrepare" -> CampaignWire.evaluateCut CampaignWire.Prepare o
    "campaignFirst" -> CampaignWire.evaluateCut CampaignWire.FirstJudgment o
    "campaignAssess" -> CampaignWire.evaluateCut CampaignWire.Assess o
    "campaignGate" -> CampaignWire.gate o
    "campaignShare" -> CampaignWire.share o
    "campaignCompare" -> CampaignWire.comparisons o
    "contribution" -> BookWire.experiment o
    "plan" -> only o ["op","dag"] >> (logical <$> (o .: "dag" >>= parsePlan))
    "admit" -> do
      only o ["op","world","read","action"]
      world <- o .: "world"
      hasRead <- o .: "read"
      action <- o .: "action" >>= parseAction
      domain (authorize world hasRead action)
      pure (Bool True)
    "transfer" -> ownership o
    "append" -> publication o
    "match" -> matchSource o
    "ready" -> ready o
    "sample" -> do
      only o ["op","source_key"]
      src <- parseSource o
      toJSON . map renderRow <$> checked (sample src)
    "position" -> positionResponse o
    "observe" -> observe o
    _ -> fail "unsupported_operation"
