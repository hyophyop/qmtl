{-# LANGUAGE OverloadedStrings #-}
-- | Validate each request before admission. Scoring only consumes checked
-- ancestors supplied in chronological order by the durable research owner.
module ForecastWire (errors, delayedPath, prepare, run) where

import Control.Monad (unless, when)
import Data.Aeson
import qualified Data.Aeson.KeyMap as KM
import Data.Aeson.Types (Parser)
import Data.Ratio (numerator, denominator)
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)
import qualified Qmtl.Forecast.Training as F
import qualified Qmtl.Forecast.Decision as D
import StrategyWire (strict, reason)

errors :: [Text]
errors = ["invalid_feature","invalid_history","future_label","future_input","expired_prediction",
          "future_model","different_lineage","no_estimate","wrong_target","invalid_policy",
          "invalid_expiry","invalid_price","unsupported_order","invalid_reference"]

data Operation = Train F.Model | Predict D.Request | Assess F.Released
data Request = Request !Value !Operation

-- An optional value is omitted. An explicit null is never a valid object.
optional :: Object -> Key -> (Object -> Parser a) -> Parser (Maybe a)
optional o k parse = if KM.member k o then Just <$> (o .: k >>= parse) else pure Nothing

expect :: Object -> Key -> Value -> String -> Parser ()
expect o k v errorCode = do
  actual <- o .: k
  unless (actual == v) (fail errorCode)

reference :: Object -> Parser Value
reference o = do
  strict o ["run","digest"]
  runId <- o .: "run"
  digest <- o .: "digest"
  let valid n t = T.length t == n && T.all (`elem` ("0123456789abcdef" :: String)) t
  unless (valid 32 runId && valid 64 digest) (fail "invalid_reference")
  pure (Object o)

readQuote :: F.Series -> Value -> Parser F.Quote
readQuote key v = do
  (n,event,received,applied,bid,ask) <- parseJSON v
  reason (F.quote key n event received applied bid ask)

expression :: Int -> Value -> Parser F.Expr
expression remaining v = do
  when (remaining == 0) (fail "invalid_feature")
  pieces <- parseJSON v
  let child = expression (remaining-1)
  case pieces of
    [String "spread@1"] -> pure F.Spread
    [String "bidRise@1"] -> pure F.BidRise
    [String "ticks@1", n] -> F.Ticks <$> parseJSON n
    [String "integer@1", x] -> F.IntegerView <$> child x
    [String "stored@1", x] -> F.Stored <$> child x
    [String "maximum@1", x, y] -> F.Maximum <$> child x <*> child y
    _ -> fail "invalid_feature"

renderFeature :: F.Expr -> Value
renderFeature e = case e of
  F.Spread -> toJSON [String "spread@1"]
  F.BidRise -> toJSON [String "bidRise@1"]
  F.Ticks n -> toJSON [String "ticks@1", toJSON n]
  F.Stored x -> toJSON [String "stored@1", renderFeature x]
  F.IntegerView x -> toJSON [String "integer@1", renderFeature x]
  F.Maximum x y -> toJSON [String "maximum@1", renderFeature x, renderFeature y]

-- Parser failures travel through Aeson's string channel. Only named
-- operands from the closed syntax can cross the public error boundary.
checked :: F.Expr -> Parser F.Feature
checked expr = case F.checkFeature expr of
  Left F.InvalidFeature -> fail "invalid_feature"
  Left (F.Delayed path) -> fail ("bidRise@1:" ++ map step path)
  Right allowed -> pure allowed
  where
    step F.Input = 'i'
    step F.OnLeft = 'l'
    step F.OnRight = 'r'

delayedPath :: Text -> Maybe Text
delayedPath message = do
  path <- T.stripPrefix "bidRise@1:" message
  if T.length path <= 7 && T.all (`elem` ("ilr" :: String)) path
    then Just path else Nothing

readPolicy :: Object -> Parser D.Policy
readPolicy o = do
  strict o ["rule","flatten_bps","decrease_bps","increase_bps","size","order"]
  expect o "rule" (String "threshold@1") "invalid_policy"
  size <- optional o "size" $ \s -> do
    strict s ["down_to","up_to"]
    (,) <$> s .: "down_to" <*> s .: "up_to"
  order <- o .: "order"
  strict order ["kind","ticks","expires_ms"]
  expect order "kind" (String "limit") "unsupported_order"
  p <- D.policy <$> o .: "flatten_bps" <*> o .: "decrease_bps" <*> o .: "increase_bps"
        <*> pure size <*> order .: "ticks" <*> order .: "expires_ms"
  reason p

readOrder :: Object -> Parser D.Standing
readOrder o = do
  strict o ["status","side","lots","ticks","expires_ms"]
  status <- (o .: "status" :: Parser Text) >>= \s -> case s of
    "live" -> pure D.Live
    "unknown" -> pure D.Unknown
    _ -> fail "invalid_order"
  side <- (o .: "side" :: Parser Text) >>= \s -> case s of
    "buy" -> pure D.Buy
    "sell" -> pure D.Sell
    _ -> fail "invalid_order"
  pending <- D.order side <$> o .: "lots" <*> o .: "ticks" <*> o .: "expires_ms"
  D.outstanding status <$> reason pending

readAccount :: F.Observation -> D.Policy -> Object -> Parser D.Request
readAccount obs p o = do
  strict o ["observed_ms","position","orders"]
  pos <- o .: "position"
  orders <- o .: "orders"
  strict pos ["lots","fills"]
  strict orders ["fills","standing"]
  candidate <- D.request obs p <$> o .: "observed_ms" <*> pos .: "lots" <*> pos .: "fills"
               <*> orders .: "fills" <*> optional orders "standing" readOrder
  reason candidate

parseRequest :: Object -> Parser Request
parseRequest o = do
  let common = ["kind","ir","market","series","version"]
  expect o "ir" (Number 1) "unsupported_ir"
  kind <- o .: "kind" :: Parser Text
  market <- o .: "market"
  series <- o .: "series"
  version <- o .: "version"
  key <- reason (F.series market series version)
  let plan extras = object (["ir" .= (1::Int),"kind" .= kind, "market" .= market,
                             "series" .= series,"version" .= version] ++ extras)
      withRef field = do
        parent <- o .: field >>= reference
        pure (plan [field .= parent])
      sample validate = do
        q <- o .: "quote" >>= readQuote key
        now <- o .: "cut_ms"
        reason (validate q now)
  case kind of
    "fit" -> do
      strict o (common ++ ["quotes","completed_ms","horizon_ms","method","feature"])
      expect o "method" (String "bidRise@1") "unsupported_operation"
      expect o "horizon_ms" (toJSON F.horizon) "unsupported_window"
      feature <- o .: "feature" >>= expression 8 >>= checked
      rows <- o .: "quotes"
      when (length rows > F.limit) (fail "invalid_history")
      input <- mapM (readQuote key) rows
      done <- o .: "completed_ms"
      Request (plan []) . Train <$> reason (F.fit feature done input)
    "forecast" -> do
      strict o (common ++ ["quote","cut_ms","account","policy","model"])
      desc <- withRef "model"
      obs <- sample F.observe
      p <- o .: "policy" >>= readPolicy
      Request desc . Predict <$> (o .: "account" >>= readAccount obs p)
    "grade" -> do
      strict o (common ++ ["quote","cut_ms","prediction"])
      desc <- withRef "prediction"
      Request desc . Assess <$> sample F.release
    _ -> fail "unsupported_operation"

prepare :: Object -> Parser Value
prepare o = do
  strict o ["op","dag"]
  Request plan _ <- o .: "dag" >>= parseRequest
  pure plan

-- Re-evaluate immutable inputs through the same pure functions. No external
-- counts, feature values, probabilities or proposed lots are accepted.
run :: Object -> Parser Value
run o = do
  strict o ["op","dag","parents"]
  Request _ operation <- o .: "dag" >>= parseRequest
  parents <- o .: "parents" :: Parser [Object]
  when (length parents > 2) (fail "invalid_reference")
  chain <- mapM parseRequest parents
  case (chain,operation) of
    ([],Train model) -> pure (renderFit model)
    ([Request _ (Train model)],Predict input) ->
      renderDecision (D.decisionCut input) <$> reason (D.decide model input)
    ([Request _ (Train model),Request _ (Predict input)],Assess actual) -> do
      result <- reason (D.decide model input)
      renderGrade <$> reason (F.grade (D.prediction result) actual)
    _ -> fail "invalid_reference"

renderFit :: F.Model -> Value
renderFit model = object
  ["method" .= String "bidRise@1", "horizon_ms" .= F.horizon, "completed_ms" .= F.completed model,
   "feature" .= renderFeature (F.describe (F.definition model)), "labels" .= F.labels model,
   "last_available_ms" .= F.lastAvailable model, "buckets" .= F.buckets model]

fraction :: Rational -> (Integer,Integer)
fraction r = (numerator r,denominator r)

renderGrade :: F.Grade -> Value
renderGrade (F.Grade n t a up loss) = object
  ["origin" .= n,"target_ms" .= t,"available_ms" .= a,"rise" .= up,"brier" .= fraction loss]

renderOrder :: D.Order -> Value
renderOrder o = object ["kind" .= String "limit","side" .= action,"lots" .= lots,
                        "ticks" .= ticks,"expires_ms" .= end]
  where
    (side,lots,ticks,end) = D.terms o
    action = case side of D.Buy -> String "buy"; D.Sell -> String "sell"

renderDecision :: Natural -> D.Decision -> Value
renderDecision now result = object
  ["origin" .= F.origin value,"target_ms" .= F.target value,"cut_ms" .= now,
   "feature_ticks" .= F.measured value,"score" .= score,"direction" .= advice,
   "target" .= target,"intent" .= fmap renderOrder intent,
   "proposal" .= fmap renderOrder proposal,"reason" .= why]
  where
    value = D.prediction result
    score = object ["target" .= String "bidRise@1", "unit" .= String "probability",
                    "horizon_ms" .= F.horizon, "rate" .= fraction (F.rate value)]
    (target,intent,proposal,why) = D.plan result
    advice = case D.direction result of
      D.Increase -> String "increase"
      D.Decrease -> String "decrease"
      D.Hold -> String "hold"
      D.Flatten -> String "flatten"
