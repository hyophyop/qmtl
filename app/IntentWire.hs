{-# LANGUAGE OverloadedStrings #-}
module IntentWire (orderPlan, errors) where

import Control.Monad (unless)
import Data.Aeson
import Data.Aeson.Types (Parser)
import Data.Text (Text)

import Qmtl.Execution.Authority (scope)
import Qmtl.Execution.Intent
import Qmtl.Execution.Venue (Style(..))
import Qmtl.Forecast.Decision (Side(..))
import StrategyWire (reason, strict)

errors :: [Text]
errors = ["duplicate_order","duplicate_slot","unsupported_order"]

orderPlan :: Object -> Parser Value
orderPlan o = do
  strict o ["op","snapshot","intent"]
  cut <- o .: "snapshot" >>= parseSnapshot
  intent <- o .: "intent" >>= parseIntent
  (converted,proposal) <- result <$> reason (preview cut intent)
  pure (object ["target" .= converted, "plan" .= planValue proposal])

parseSnapshot :: Object -> Parser Snapshot
parseSnapshot o = do
  strict o ["scope","decision","versions","at","held","position_fill","orders_fill","slots","supplement","open"]
  (w,s,a,m) <- o .: "scope"
  owner <- reason (scope w s a m)
  orders <- o .: "open" >>= mapM parseOpen
  reason =<< (snapshot owner <$> o .: "decision" <*> o .: "versions" <*> o .: "at" <*> o .: "held"
              <*> o .: "position_fill" <*> o .: "orders_fill" <*> o .: "slots" <*> o .: "supplement" <*> pure orders)

parseOpen :: Object -> Parser Open
parseOpen o = do
  strict o ["id","slot","state","terms","lots"]
  state <- o .: "state" :: Parser Text
  status <- case state of
    "live" -> pure Live
    "cancel_pending" -> pure Cancelling
    "unknown" -> pure Uncertain
    _ -> fail "invalid_order"
  leaves <- parseDesired o
  reason =<< (outstanding <$> o .: "id" <*> o .: "slot" <*> pure status <*> pure leaves)

parseDesired :: Object -> Parser Desired
parseDesired o = readOrder =<< ((,) <$> o .: "terms" <*> o .: "lots")

readOrder :: ((Text,Integer,Integer,Text),Integer) -> Parser Desired
readOrder ((side,ticks,expiry,style),lots) = do
  s <- case side of
    "buy" -> pure Buy
    "sell" -> pure Sell
    _ -> fail "invalid_order"
  kind <- case style of
    "ordinary" -> pure Ordinary
    "post_only" -> pure PostOnly
    _ -> fail "unsupported_order"
  reason (terms s ticks expiry kind >>= flip desired lots)

parseEntry :: [Value] -> Parser (Text,Maybe Desired)
parseEntry [slot] = (,) <$> parseJSON slot <*> pure Nothing
parseEntry [slot,price,lots] = do
  d <- readOrder =<< ((,) <$> parseJSON price <*> parseJSON lots)
  (,) <$> parseJSON slot <*> pure (Just d)
parseEntry _ = fail "invalid_order"

parseIntent :: Object -> Parser Intent
parseIntent o = do
  kind <- o .: "kind" :: Parser Text
  case kind of
    "target" -> do
      strict o ["kind","lots"]
      o .: "lots" >>= reason . target
    "weight" -> do
      strict o ["kind","bps","capital","ticks","cash_per_tick_lot","rounding"]
      rounding <- o .: "rounding" :: Parser Text
      unless (rounding == "toward_zero") (fail "unsupported_order")
      reason =<< (weight <$> o .: "bps" <*> o .: "capital" <*> o .: "ticks" <*> o .: "cash_per_tick_lot")
    "limit" -> do
      strict o ["kind","terms","lots","filled"]
      order <- parseDesired o
      o .: "filled" >>= reason . limit order
    "quotes" -> do
      strict o ["kind","mode","entries"]
      mode <- o .: "mode" :: Parser Text
      choice <- case mode of
        "full" -> pure Full
        "partial" -> pure Partial
        _ -> fail "unsupported_order"
      o .: "entries" >>= mapM parseEntry >>= reason . quotes choice
    _ -> fail "unsupported_order"

planValue :: Plan -> Value
planValue Keep = object ["kind" .= String "keep"]
planValue (Reconcile why) = object ["kind" .= String "reconcile","reason" .= why]
planValue (Delta side n) = object ["kind" .= String "delta","side" .= String (case side of Buy -> "buy"; Sell -> "sell"),"lots" .= n]
planValue (Change changes) = object ["kind" .= String "quotes","changes" .= fmap proposal changes]
  where
    proposal (Add slot lots) = object ["kind" .= String "open","slot" .= slot,"lots" .= lots]
    proposal (Supplement slot lots) = object ["kind" .= String "supplement","slot" .= slot,"lots" .= lots]
    proposal (Cancel slot ids) = object ["kind" .= String "cancel","slot" .= slot,"orders" .= ids]
