{-# LANGUAGE OverloadedStrings #-}
-- | Internal offline protocol. No address, credential or live adapter is
-- accepted. The caller supplies an ordered history and gets inert receipts.
module DispatchWire (dispatchRequest, continueJournal) where

import Control.Monad (when)
import Data.Aeson
import qualified Data.Aeson.KeyMap as KM
import Data.Aeson.Types (Parser,Pair)
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)
import Qmtl.Execution.Account
import Qmtl.Execution.Authority hiding (Effect)
import Qmtl.Execution.Context
import Qmtl.Execution.Dispatch
import Qmtl.Execution.Venue
import StrategyWire (strict,reason)

coverage :: Text -> Parser Coverage
coverage "process" = pure Process
coverage "host" = pure Host
coverage _ = fail "unsupported_rule"

settings :: Object -> Parser State
settings o = do
  strict o ["account","limit","required","rules"]
  key <- o .: "account"
  a <- o .: "limit" >>= reason . account key
  required <- o .: "required" >>= coverage
  markets <- o .: "rules" >>= mapM (\(m,p,api,rev) -> reason (rules m p api rev))
  start a <$> reason (initial required markets)

owner :: Object -> Parser Scope
owner o = o .: "scope" >>= \(w,s,a,m) -> reason (scope w s a m)

activity :: Object -> Parser Activity
activity o = do
  (op,k) <- o .: "purpose" :: Parser (Text,Maybe Text)
  case (op,k) of
    ("exposure",Nothing) -> pure Exposure
    ("cancel",Just ident) -> pure (Reduction ident)
    ("query",Nothing) -> pure Inquiry
    ("reconcile",Nothing) -> pure Reconciliation
    _ -> fail "invalid_action"

readGuard :: Object -> Parser Guard
readGuard o = do
  value <- o .: "bound"
  pure (maybe Unproven (uncurry Bounded) value)

cut :: Object -> Parser Cut
cut o = do
  strict o ["epoch","deadline","quote","channel","recorded","caught_up"]
  medium <- o .: "recorded" >>= mapM coverage
  Cut <$> o .: "epoch" <*> o .: "deadline" <*> o .: "quote" <*> o .: "channel"
      <*> pure medium <*> o .: "caught_up"

submission :: Object -> Parser Submission
submission o = do
  strict o ["id","scope","price","quantity"]
  s <- owner o
  k <- o .: "id"
  p <- o .: "price"
  o .: "quantity" >>= reason . buy k s p

command :: Object -> Parser Command
command o = do
  name <- o .: "action" :: Parser Text
  case name of
    "new" -> strict o ["action","request"] >> Open <$> (o .: "request" >>= submission)
    "cancel" -> do
      strict o ["action","id","order"]
      Cancel <$> o .: "id" <*> o .: "order"
    "amend" -> do
      strict o ["action","id","order","price"]
      Reprice <$> o .: "id" <*> o .: "order" <*> o .: "price"
    _ -> fail "invalid_action"

event :: Object -> Parser (Integer,Fact)
event o = do
  now <- o .: "at"
  when (now<0) (fail "invalid_time")
  name <- o .: "type" :: Parser Text
  let fields keys = strict o ("type":"at":keys)
      via keys f = fields keys >> f
      epochNo = o .: "epoch"
      ident = o .: "id"
      target = o .: "order"
      market = o .: "market"
      policy = o .: "revision"
      required = o .: "cut" >>= cut
      side = o .: "side" >>= \s -> case (s::Text) of
        "inventory" -> pure Inventory
        "orders" -> pure Outstanding
        _ -> fail "invalid_fill"
      book constructor = via ["market","session","n","expires"] $
        Change <$> (constructor <$> market <*> o .: "session" <*> o .: "n" <*> o .: "expires")
      notice keys parser = via keys (Response <$> parser)
  fact <- case name of
    "grant" -> via ["scope","purpose","epoch","expires","bound","committed","revision"] $ do
      grant <- Permit <$> owner o <*> activity o <*> epochNo <*> o .: "expires"
                      <*> readGuard o <*> o .: "committed" <*> pure Nothing
      Change . (`Install` grant) <$> policy
    "revoke" -> via ["scope","purpose","revision","committed"] $
      Change <$> (Revoke <$> owner o <*> activity o <*> policy <*> o .: "committed")
    "quote" -> book Quote
    "resync" -> book Resync
    "gap" -> via ["market"] (Change . Disconnect <$> market)
    "reserve" -> via ["version","cut","request"] $
      Reserve <$> o .: "version" <*> required <*> (o .: "request" >>= submission)
    "send" -> via ["version","cut","command"] $
      Send <$> o .: "version" <*> required <*> (o .: "command" >>= command)
    "check" -> via ["cut","scope","purpose"] $
      Check <$> owner o <*> activity o <*> required
    "transfer" -> via ["epoch"] (Transfer <$> epochNo)
    "limit" -> via ["size"] (Limit <$> o .: "size")
    "release" -> via ["epoch","order"] (Release <$> epochNo <*> target)
    "accepted" -> via ["order","post_only"] $
      Accepted <$> target <*> (o .: "post_only" >>= \post -> pure (if post then PostOnly else Ordinary))
    "ack" -> notice ["id"] (Acknowledged <$> ident)
    "deny" -> notice ["id"] (Denied <$> ident)
    "trade" -> notice ["id","order","size"] (Trade <$> target <*> ident <*> o .: "size")
    "cancel_final" -> notice ["id","cumulative"] (CancelFinal <$> ident <*> o .: "cumulative")
    "amend_final" -> notice ["id"] (AmendFinal <$> ident)
    "stage" -> via ["side","order","id","size"] $
      Stage <$> side <*> target <*> ident <*> o .: "size"
    "finish" -> via ["order","id"] (Finish <$> target <*> ident)
    "target" -> via ["order","goal"] (Target <$> target <*> o .: "goal")
    "inspect" -> via [] (pure Inspect)
    _ -> fail "invalid_action"
  pure (now,fact)

orderRow :: Order -> Value
orderRow item = object
  ["id" .= orderId request, "scope" .= coordinates (scopeOf request),
   "price" .= fst (working item),"quantity" .= quantity request,"filled" .= filled item,
   "reserved" .= leaves item,"status" .= label,"pending" .= pending]
  where
    request = offer item
    (label,pending) = case status item of
      Reserved _ _ -> (String "reserved",Nothing)
      Uncertain -> (String "uncertain",Just (orderId request))
      Live -> (String "live",Nothing)
      Cancelling k _ -> (String "cancelling",Just k)
      Amending k _ -> (String "amending",Just k)
      Closed ending -> (String (T.toLower (T.pack (show ending))),Nothing)

receipt :: Issued -> Maybe Natural -> Value
receipt issued size = object
  ["id" .= commandId cmd,"order" .= commandOrder cmd,"version" .= issuedVersion issued,
   "action" .= action,"quantity" .= size,"price" .= p]
  where
    cmd = instruction issued
    (action,p) = case cmd of
      Open r -> (String "new",Just (price r))
      Cancel _ _ -> (String "cancel",Nothing)
      Reprice _ _ ticks -> (String "amend",Just ticks)

result :: Effect -> [Pair]
result effect = case effect of
  Stored -> [label "stored"]
  NoChange -> [label "unchanged"]
  Blocked why -> [label "blocked","reason" .= why]
  Dispatch issued size -> [label "consumed","command" .= receipt issued size]
  FillDecision k ident -> [label "fill","trigger" .= (k,ident)]
  Proposed n -> [label "candidate","quantity" .= n]
  Awaiting side -> [label "incomplete","applied" .= case side of
    Inventory -> String "inventory"
    Outstanding -> String "orders"]
  where label name = "result" .= String name

frame :: Step -> Value
frame (Step state effect) = object $ result effect ++
  ["version" .= version a,"epoch" .= generation a,"at" .= nextAt state,
   "used" .= used a,"reserved" .= reserved a,"available" .= available a,
   "mixed" .= mixed state,"projection" .= projected state,"orders" .= map orderRow (orderList a)]
  where a = current state

history :: Object -> Parser (State,[Step])
history o = do
  strict o ["op","config","events"]
  initialState <- o .: "config" >>= settings
  inputs <- o .: "events" >>= mapM event
  pure (initialState, replay initialState inputs)

dispatchRequest :: Object -> Parser Value
dispatchRequest o = toJSON . map frame . snd <$> history o

-- A private pipe may calculate a short, ordered prefix. No additional
-- step can consume a grant after a send attempt, even if it was refused.
data Cursor = Cursor !Natural !State

ready :: [(Integer,Fact)] -> Bool
ready inputs = case map snd inputs of
  [Change Quote{},Reserve{}] -> True
  [Change Quote{},Send{}] -> True
  [Reserve{},Send{}] -> True
  [Change Quote{},Reserve{},Send{}] -> True
  _ -> False

continueJournal :: Maybe Cursor -> Object -> Parser (Cursor,Value)
continueJournal prior o = do
  op <- o .: "op" :: Parser Text
  when (op /= "accountReplay") (fail "unsupported_operation")
  if KM.member "after" o then do
    let batch = KM.member "events" o
    strict o ["op","after",if batch then "events" else "event"]
    case prior of
      Nothing -> fail "invalid_checkpoint"
      Just (Cursor n state) -> do
        expected <- o .: "after"
        when (expected /= n) (fail "invalid_checkpoint")
        inputs <- if batch then readyEvents else (:[]) <$> (o .: "event" >>= event)
        pure (advance n state (replay state inputs))
  else do
    (startState,steps) <- history o
    pure (advance 0 startState steps)
  where
    readyEvents = do
      rows <- o .: "events" >>= mapM event
      when (not (ready rows)) (fail "invalid_input")
      pure rows
    advance n startState steps =
      let step (Cursor k _) (Step next _) = Cursor (k+1) next
          cursor = foldl' step (Cursor n startState) steps
      in cursor `seq` (cursor,toJSON (map frame steps))
