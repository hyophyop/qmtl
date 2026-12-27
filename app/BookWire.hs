{-# LANGUAGE OverloadedStrings #-}
module BookWire (errors, replay, chargedBook, experiment, schema, event, output, steps) where

import Control.Monad (unless,when)
import Data.Aeson
import Data.Aeson.Types (Parser)
import Data.Foldable (foldlM)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Qmtl.Portfolio.Positions
import Qmtl.Portfolio.Book
import qualified Qmtl.Portfolio.Comparison as C
import Qmtl.Strategy.Definition (validName)
import StrategyWire (strict,reason)

errors :: [Text]
errors = ["insufficient_capacity","invalid_offer","missing_approval","missing_mark","invalid_price","insufficient_cash","invalid_limit","invalid_settlement",
          "insufficient_inventory","incompatible_schema","wrong_domain","unallocated","unreconciled",
          "correction_requires_reconciliation","unknown_fill","request_conflict","invalid_account"]

-- The handshake is closed over both the unit and the version. Adding a
-- currency converter is a separate capability.
schema :: Object -> Parser (Text,Text,Text)
schema o = do
  strict o ["world","account","market","currency","scale","lot","schema","rule","round"]
  w <- o .: "world"
  a <- o .: "account"
  m <- o .: "market"
  currency <- o .: "currency"
  scale <- o .: "scale"
  lot <- o .: "lot"
  generation <- o .: "schema"
  rule <- o .: "rule"
  rounding <- o .: "round"
  unless (all validName [w,a,m]) (fail "invalid_scope")
  unless ((currency::Text)=="USD" && [scale,lot,generation,rule]==([100,1,1,1]::[Int])
          && (rounding::Text)=="per_lot") (fail "incompatible_schema")
  pure (w,a,m)

side :: Value -> Parser Side
side (String "buy")=pure Buy
side (String "sell")=pure Sell
side _=fail "invalid_order"

event :: Value -> Parser Event
event value = do
  parts <- parseJSON value
  case parts of
    [String "transfer",k,n] -> Transfer <$> parseJSON k <*> parseJSON n
    [String "reserve",k,s,requests,p,u] -> do
      sizes <- parseJSON requests
      when (length sizes>32) (fail "buffer_limit")
      Reserve <$> parseJSON k <*> side s <*> pure sizes <*> parseJSON p <*> parseJSON u
    [String "offset",k,buy,sell,p,u] ->
      Offset <$> parseJSON k <*> parseJSON buy <*> parseJSON sell <*> parseJSON p <*> parseJSON u
    [String "orphan",k,s,n,p,u] ->
      Orphan <$> parseJSON k <*> side s <*> parseJSON n <*> parseJSON p <*> parseJSON u
    [String "external",k,s,n,p] ->
      ForeignOrder <$> parseJSON k <*> side s <*> parseJSON n <*> parseJSON p
    [String label,k,order,n,p,u] | label `elem` ["fill","external_fill"] ->
      (if label=="fill" then Fill else ObservedFill) <$> parseJSON k <*> parseJSON order
        <*> parseJSON n <*> parseJSON p <*> parseJSON u
    [String "amend",k,order,p] -> Amend <$> parseJSON k <*> parseJSON order <*> parseJSON p
    [String "cancel",k,order,n] -> Cancel <$> parseJSON k <*> parseJSON order <*> parseJSON n
    [String "settle",k,f] -> Settle <$> parseJSON k <*> parseJSON f
    [String "fee",k,u] -> Common <$> parseJSON k <*> parseJSON u
    [String "mark",k,m] -> Mark <$> parseJSON k <*> parseJSON m
    [String "statement",k,s,c,q,f,r,p] ->
      Statement <$> parseJSON k <*> parseJSON s <*>
        (Snapshot <$> parseJSON c <*> parseJSON q <*> parseJSON f <*> parseJSON r <*> parseJSON p)
    [String "correct",k,f,operator,source,n,p,u] ->
      Correction <$> parseJSON k <*> parseJSON f <*> parseJSON operator <*> parseJSON source
        <*> parseJSON n <*> parseJSON p <*> parseJSON u
    _ -> fail "unsupported_operation"

steps :: Book -> [Event] -> Either Text (Book,[[Integer]])
steps b xs = do
  (book,rows) <- foldlM one (b,[]) xs
  pure (book,reverse rows)
  where
    one (before,rows) instruction = do
      after <- apply before instruction
      pure (after, view after:rows)

output :: Book -> Parser Value
output b = do
  let diff (Difference number source (Snapshot c q f r p)) =
        object ["id" .= number,"source" .= source,"delta" .= [c,q,f,r,p]]
      summary = ["book" .= view b,"audit_count" .= length (audit b),
                 "differences" .= map diff (differences b),"outstanding" .= pending b,
                 "reconciled" .= confirmed b,"can_reserve" .= canReserve b,"cash_available" .= cashAvailable b]
  case balances b of
    Left "missing_mark" -> pure (object (("valuation" .= String "missing_mark"):summary))
    Left failure -> reason (Left failure)
    Right positions -> do
      assets <- reason (netAssets b)
      pure (object (["by_owner" .= fmap values positions,"nav" .= assets,
                     "world" .= values (total (M.elems positions)),"valuation" .= valuation b] ++ summary))

replay :: Object -> Parser Value
replay = project False

chargedBook :: Object -> Parser Value
chargedBook = project True

project :: Bool -> Object -> Parser Value
project institutional o = do
  strict o (["op","domain","scope","opening","cash","capacity","events"] ++ ["assignments"|institutional])
  _ <- o .: "scope" >>= schema
  origin <- o .: "domain" >>= \name -> case (name::Text) of
    "recording" -> pure Recording
    "statement" -> pure Imported
    _ -> fail "wrong_domain"
  amount <- o .: "cash"
  limit <- o .: "capacity"
  prior <- o .: "opening"
  rows <- o .: "events"
  when (length prior>32 || length rows>2048) (fail "buffer_limit")
  parsed <- mapM event rows
  initial <- reason (start origin amount limit prior)
  (result,history) <- reason (steps initial parsed)
  statement <- output result
  scope <- o .: "scope" :: Parser Value
  capacity <- if institutional then do
    limits <- o .: "assignments"
    when (length limits>32) (fail "buffer_limit")
    let assignment (name,cap,returned) = (name,if returned then Returned cap else Committed cap)
    (bySlot,totalUsed,free) <- reason (charges result (map assignment limits))
    pure ["allocation" .= object ["by_slot" .= bySlot,"charged" .= totalUsed,"available" .= free]]
    else pure []
  pure (object (capacity++["rows" .= history,"ledger" .= statement,"scope" .= scope,"domain" .= (if origin==Recording then String "recording" else String "statement"),"trade" .= False]))

experiment :: Object -> Parser Value
experiment o = do
  strict o ["op","money","lot","cash","initial_inventory","external","start_ms","end_ms",
            "fee_per_lot_per_leg","deadline_ms","drawdown_limit","mark_ms","settle_ms","offers","late"]
  currency <- o .: "money"
  unit <- o .: "lot"
  openingLots <- o .: "initial_inventory"
  external <- o .: "external"
  unless ((currency::Text)=="cent" && [unit,openingLots,external]==([1,0,0]::[Integer]))
    (fail "incompatible_schema")
  horizon <- C.Horizon <$> o .: "cash" <*> o .: "fee_per_lot_per_leg" <*> o .: "deadline_ms"
            <*> o .: "drawdown_limit" <*> o .: "start_ms" <*> o .: "mark_ms" <*> o .: "settle_ms"
            <*> o .: "end_ms"
  let fields=["owner","arrival_ms","delay_ms","quantity","buy","exit"]
      offer a = do
        strict a (fields ++ ["quota","mark"])
        C.Offer <$> a .: "owner" <*> a .: "quota" <*> a .: "arrival_ms" <*> a .: "delay_ms"
                <*> a .: "quantity" <*> a .: "buy" <*> a .: "mark" <*> a .: "exit"
      late a = do
        strict a fields
        C.Miss <$> a .: "owner" <*> a .: "arrival_ms" <*> a .: "delay_ms"
               <*> a .: "quantity" <*> a .: "buy" <*> a .: "exit"
  offers <- o .: "offers" >>= mapM offer
  missed <- o .: "late" >>= late
  comparison <- reason (C.tape horizon offers missed >>= C.compareOffers)
  let details l=object ["filled" .= C.quantity l,"short" .= C.missed l,"fees" .= C.charged l,
                        "pnl" .= C.profit l,"at_mark" .= C.markChange l,"late" .= C.missedDeadline l,
                        "late_estimate" .= C.estimate l]
  pure (object ["owners" .= C.columns comparison,"runs" .= fmap C.profile (C.cases comparison),
                "by_owner" .= C.contributions comparison,"nav" .= fmap C.checkpoints (C.cases comparison),
                "legs" .= fmap (fmap details . C.owners) (C.cases comparison),
                "automatic_reallocation" .= False,"basis" .= String "fixed_offers","trade" .= False])
