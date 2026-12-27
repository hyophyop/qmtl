{-# LANGUAGE OverloadedStrings #-}
-- | Closed, versioned strategy wire format. Parse wire shape before binding
-- units or operator semantics. Only the checked canonical graph is persisted.
module StrategyWire
  ( strategy, logical, compileRequest, strict, reason, refusal, errors
  ) where

import qualified CompositionWire as C
import Control.Monad (unless, when)
import Data.Aeson
import qualified Data.Aeson.KeyMap as KM
import Data.Aeson.Types (Parser)
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)
import Qmtl.Strategy.Definition

errors :: [Text]
errors = ["unsupported_schema","duplicate_field","unauthorized_effect","invalid_port",
          "no_artifact","unsupported_trigger","type_mismatch","invalid_size","overflow",
          "unsupported_state_version","invalid_time","invalid_bar","invalid_fill",
          "unsupported_alignment","invalid_clock","invalid_sequence","invalid_order","insufficient_limit","recovery_required","wrong_scope","early_timer","pending_input",
          "noncausal_input","foreign_state","unsupported_market","invalid_scope","invalid_reservation"]

strict :: Object -> [Key] -> Parser ()
strict o keys = unless (all (`elem` keys) (KM.keys o)) (fail "unsupported_schema")

reason :: Either Text a -> Parser a
reason = either (fail . T.unpack) pure

expression :: Int -> Value -> Parser Expression
expression d value = do
  when (d > 8) (fail "unsupported_operation")
  args <- parseJSON value
  case args of
    [String "spread"] -> pure Spread
    [String "signal"] -> pure Signal
    [String "constant",n] -> Constant <$> parseJSON n
    [String op,l,r] -> do
      prim <- case op of
        "add" -> pure Add
        "subtract" -> pure Subtract
        "min" -> pure Minimum
        "max" -> pure Maximum
        _ -> fail "unsupported_operation"
      Binary prim <$> expression (d+1) l <*> expression (d+1) r
    _ -> fail "unsupported_operation"

encodeExpr :: Expression -> Value
encodeExpr Spread = toJSON [String "spread"]
encodeExpr Signal = toJSON [String "signal"]
encodeExpr (Constant n) = toJSON [String "constant",toJSON n]
encodeExpr (Binary op x y) = toJSON [String name, encodeExpr x, encodeExpr y]
  where
    name = case op of
      Add -> "add"
      Subtract -> "subtract"
      Minimum -> "min"
      Maximum -> "max"

registration :: Value -> Parser Registration
registration (Object o) = do
  strict o ["name","revision","ticks"]
  Registration <$> o .: "name" <*> o .: "revision" <*> (o .: "ticks" >>= expression 0)
registration _ = fail "no_artifact"

requiredOp :: Object -> Key -> Text -> Parser ()
requiredOp raw k expected = do
  x <- raw .: k
  unless (x == expected) (fail "unsupported_operation")

parseRule :: Object -> Parser Rule
parseRule o = do
  op <- o .: "op" :: Parser Text
  case op of
    "target@1" -> do
      strict o ["op","threshold","lots"]
      Goal <$> o .: "threshold" <*> o .: "lots"
    "quotes@1" -> do
      strict o ["op","spread","width","minimum","maximum","ceiling","lots","ttl_ms","filter"]
      requiredOp o "spread" "subtractTicks@1"
      requiredOp o "width" "rangeTicks@1"
      ttl <- traverse parseJSON (KM.lookup "ttl_ms" o)
      registered <- traverse registration (KM.lookup "filter" o)
      Make <$> o .: "minimum" <*> o .: "maximum" <*> o .: "ceiling"
           <*> o .: "lots" <*> pure ttl <*> pure registered
    "cross@1" -> do
      strict o ["op","spread","minimum","lots","ttl_ms"]
      requiredOp o "spread" "subtractTicks@1"
      Compare <$> o .: "minimum" <*> o .: "lots" <*> o .: "ttl_ms"
    "command@1" -> fail "unauthorized_effect"
    _ -> fail "unsupported_operation"

strategy :: Object -> Parser (Either Refusal Program)
strategy o = do
  strict o ["ir","version","markets","triggers","ports","decision"]
  v <- case (KM.lookup "ir" o,KM.lookup "version" o) of
    (Just _,Just _) -> fail "duplicate_field"
    (Just x,_) -> parseJSON x
    (_,Just x) -> parseJSON x
    _ -> fail "unsupported_schema"
  rule <- case v::Natural of
    2 -> Right <$> (o .: "decision" >>= parseRule)
    3 | KM.member "ir" o -> fmap Compose <$> (o .: "decision" >>= C.body)
    _ -> fail "unsupported_schema"
  draft <- Draft <$> o .: "markets" <*> o .: "triggers" <*> o .: "ports"
  pure (rule >>= compile . draft)

triggerName :: Trigger -> Text
triggerName OnBar = "bar"
triggerName OnQuote = "quote"
triggerName OnFill = "fill"
triggerName OnTimer = "timer"

encodeRule :: Rule -> Value
encodeRule (Compose c) = C.encodeBody c
encodeRule (Goal n size) = object ["op" .= String "target@1","threshold" .= n,"lots" .= size]
encodeRule (Compare n size ttl) = object
  ["op" .= String "cross@1","minimum" .= n,"lots" .= size,
   "spread" .= String "subtractTicks@1","ttl_ms" .= ttl]
encodeRule (Make n width cap size ttl support) = object $
  ["op" .= String "quotes@1","minimum" .= n,"maximum" .= width,"ceiling" .= cap,
   "lots" .= size,"spread" .= String "subtractTicks@1","width" .= String "rangeTicks@1"]
  ++ ["ttl_ms" .= t | Just t <- [ttl]]
  ++ ["filter" .= object ["name" .= name,"revision" .= rev,"ticks" .= encodeExpr expr]
     | Just (Registration name rev expr) <- [support]]

logical :: Program -> Value
logical p = object ["ir" .= (version::Int), "markets" .= marketNames p,
                    "triggers" .= map triggerName (triggers p), "ports" .= connections p,
                    "decision" .= encodeRule (parameters p)]
  where
    version = case decision p of
      Composed _ -> 3
      _ -> 2

refusal :: Refusal -> Value
refusal (Refusal code field) = object ["rejected" .= code,"port" .= field]

compileRequest :: Object -> Parser Value
compileRequest o = do
  strict o ["op","strategy"]
  result <- o .: "strategy" >>= strategy
  pure (either refusal (\p -> object ["logical" .= logical p]) result)
