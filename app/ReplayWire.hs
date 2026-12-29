{-# LANGUAGE OverloadedStrings #-}
module ReplayWire (replayRequest, checkInputs, recording, frame, command, config, eventRow, parseEvent) where

import Control.Monad (unless,when)
import Data.Aeson
import Data.Aeson.Types (Parser,Pair)
import Data.Text (Text)
import Data.Map.Strict (Map)
import Qmtl.Strategy.Composition (Cell)
import Numeric.Natural (Natural)
import qualified Qmtl.Execution.Account as A
import Qmtl.Execution.Authority (coordinates)
import Qmtl.Execution.Planner
import Qmtl.Strategy.Input
import qualified Qmtl.Strategy.BarWindow as W
import Qmtl.Strategy.State
import Qmtl.Strategy.Replay
import qualified Qmtl.Stream as Q
import StrategyWire
import CompositionWire (encodeCell,invocation)

readStamp :: Object -> Parser Stamp
readStamp o = do
  (x,y,z) <- o .: "at"
  reason (stamp x y z)

times :: Stamp -> (Integer,Integer,Integer)
times t = (occurred t,received t,applied t)

readCandle :: Stamp -> Object -> Parser Candle
readCandle t o = do
  rev <- o .: "revision"
  final <- o .: "final"
  (hi,lo,c) <- o .: "hlc"
  reason (candle t rev final hi lo c)

parseEvent :: Object -> Parser Datum
parseEvent o = do
  t <- readStamp o
  kind <- o .: "type" :: Parser Text
  let require more = strict o ("at":"type":more)
      make msg = reason (datum t msg)
  case kind of
    "quote" -> do
      require ["market","session","seq","bid","ask","sizes"]
      m <- o .: "market"
      session <- o .: "session"
      seqNo <- o .: "seq"
      bid <- o .: "bid"
      ask <- o .: "ask"
      sizes <- o .:? "sizes"
      reason (ticks m session seqNo t bid ask sizes)
    "bar" -> do
      require ["market","revision","final","hlc"]
      Bar <$> o .: "market" <*> readCandle t o >>= make
    "standing" -> do
      require ["market","order","price","lots"]
      Standing <$> o .: "market" <*> o .: "order" <*> o .: "price" <*> o .: "lots" >>= make
    "fill" -> do
      require ["market","order","id","lots","conditional"]
      Trade <$> o .: "market" <*> o .: "order" <*> o .: "id" <*> o .: "lots"
            <*> o .: "conditional" >>= make
    "cancel_final" -> do
      require ["id","cumulative"]
      CancelledAt <$> o .: "id" <*> o .: "cumulative" >>= make
    "timer" -> require ["id"] >> o .: "id" >>= make . Alarm
    "advance" -> require [] >> make Advance
    "restore" -> require [] >> make Restore
    "signal" -> do
      require ["version","ticks","expires"]
      SignalValue <$> o .: "version" <*> o .: "ticks" <*> o .: "expires" >>= make
    _ -> fail "unsupported_trigger"

eventRow :: Datum -> Value
eventRow e = object ("at" .= times (time e) : content)
  where
    kind x = "type" .= String x
    content = case message e of
      Price m q ->
        let (_,_,_,session)=Q.sourceKey (Q.origin q)
        in [kind "quote","market" .= m,"session" .= session,"seq" .= Q.number q,
            "bid" .= Q.bid q,"ask" .= Q.ask q]
            ++ ["sizes" .= (b,a) | Just b <- [Q.bidSize q],Just a <- [Q.askSize q]]
      Bar m b -> [kind "bar","market" .= m,"revision" .= revision b,"final" .= confirmed b,
                  "hlc" .= (high b,low b,closePrice b)]
      Standing m k p n -> [kind "standing","market" .= m,"order" .= k,"price" .= p,"lots" .= n]
      Trade m k ident size conditional -> [kind "fill","market" .= m,"order" .= k,"id" .= ident,
                                           "lots" .= size,"conditional" .= conditional]
      CancelledAt ident n -> [kind "cancel_final","id" .= ident,"cumulative" .= n]
      Alarm ident -> [kind "timer","id" .= ident]
      SignalValue v x end -> [kind "signal","version" .= v,"ticks" .= x,"expires" .= end]
      Advance -> [kind "advance"]
      Restore -> [kind "restore"]

config :: Object -> Parser Config
config o = do
  strict o ["cut","inventory","capacity","first_order","max_age","policy_end"]
  Config <$> o .: "cut" <*> o .: "inventory" <*> o .: "capacity" <*> o .: "first_order"
         <*> o .: "max_age" <*> o .: "policy_end"

recording :: Object -> Parser (Config,[Candle],[Datum])
recording o = do
  strict o ["config","history","events","schema"]
  v <- o .: "schema"
  unless (v==(1::Natural)) (fail "unsupported_state_version")
  c <- o .: "config" >>= config
  history <- o .: "history" :: Parser [Object]
  events <- o .: "events" :: Parser [Object]
  when (length history>512 || length events>1024) (fail "buffer_limit")
  let warm bar = do
        strict bar ["at","revision","final","hlc"]
        t <- readStamp bar
        readCandle t bar
  (,,) c <$> mapM warm history <*> mapM parseEvent events

intentFields :: Step -> [Pair]
intentFields (Skipped why) = ["intent" .= why,"judged" .= False]
intentFields (Judged proposal edge width) =
  ["judged" .= True,"edge" .= edge,"width" .= width] ++ case proposal of
    Desired m n -> ["intent" .= String "target","market" .= m,"target" .= n]
    Bid extent m p n -> ["intent" .= String "bid","market" .= m,"bid" .= p,"lots" .= n,
                         "partial" .= (extent==Partial)]
    Empty m -> ["intent" .= String "empty","market" .= m]
    Withdraw m -> ["intent" .= String "withdraw","market" .= m]
    Unchanged -> ["intent" .= String "unchanged"]
    Unavailable why end -> ["intent" .= String "unavailable","missing" .= end,"reason" .= why]

proposalValue :: Plan -> Value
proposalValue p = case p of
  Keep -> String "keep"
  Reconcile _ -> String "reconcile"
  Create _ _ -> String "new"
  Stop _ -> String "cancel"
  Amend _ _ -> String "amend"

command :: A.Command -> Value
command cmd = case cmd of
  A.Open request -> let (_,_,_,m) = coordinates (A.scopeOf request)
                    in toJSON (A.orderId request, String "new",m,A.price request,A.quantity request)
  A.Cancel ident k -> toJSON (ident,String "cancel",k)
  A.Reprice ident k p -> toJSON (ident,String "amend",k,p)

receipt :: Report -> [Pair]
receipt Idle = ["command" .= Null]
receipt (Declined why) = ["command" .= Null,"blocked" .= why]
receipt (Recorded issue) = ["command" .= command (A.instruction issue),"consumed" .= A.issuedVersion issue]

privateFields :: Maybe (Natural,Map Text Cell) -> [Pair]
privateFields Nothing = []
privateFields (Just (revision',slots)) =
  ["private" .= object ["version" .= revision', "values" .= fmap encodeCell slots]]

barWindow :: (W.Query,W.Report) -> Value
barWindow (spec,report'@(W.Report required finding)) = object
  [ "count" .= W.count spec, "max_age_ms" .= W.maxAgeMs spec, "required_ms" .= required
  , "status" .= String status, "end_ms" .= end, "revision" .= rev, "age_ms" .= age
  , "width" .= either (const Nothing) Just value
  , "missing_ms" .= either Just (const Nothing) value ]
  where
    value = W.outcome report'
    located label (W.Anchor t r a) = (label, Just t, Just r, Just a)
    (status,end,rev,age) = case finding of
      W.NoClose -> ("no_close",Nothing,Nothing,Nothing)
      W.Expired anchor -> located "expired" anchor
      W.Gap anchor _ -> located "gap" anchor
      W.Ready anchor _ -> located "ready" anchor

observed :: Either (Text,Maybe Integer) Cell -> Value
observed (Right x) = toJSON [String "emit",encodeCell x]
observed (Left (why,end)) = toJSON [String "unavailable",String why,toJSON end]

frame :: Frame -> Value
frame r = object $
  ["event" .= eventRow (event r),"automatic" .= automatic r,
   "plan" .= proposalValue (proposed r),"inventory" .= held r,"positions" .= watermark r,
   "timer" .= alarm r,"ledger" .= ledgerVersion r,"used" .= using r,
   "reserved" .= locked r,"available" .= free r,"working" .= openOrder r,"signal" .= signalAt r]
  ++ privateFields (privateState r)
  ++ ["outputs" .= fmap observed (observations r) | not (null (observations r))]
  ++ ["calls" .= map invocation (operationCalls r) | not (null (operationCalls r))]
  ++ ["bar_windows" .= map barWindow (selectedWindows r) | not (null (selectedWindows r))]
  ++ intentFields (result r) ++ receipt (report r)
  ++ ["markets_state" .= marketsState r | not (null (marketsState r))]

-- Validate the same shapes and initial cut as a replay. Planning must not
-- step a strategy, create a reservation or supply missing observations.
checkInputs :: Object -> Parser Value
checkInputs o = do
  strict o ["op","strategy","recording"]
  program <- o .: "strategy" >>= strategy
  case program of
    Left denial -> pure (refusal denial)
    Right p -> do
      (c,history,events) <- o .: "recording" >>= recording
      _ <- reason (launch Reference p c history)
      let bounds = case events of
            [] -> Nothing
            first:rest -> Just (received (time first),foldl (\_ e -> received (time e))
                                                  (received (time first)) rest)
      pure (object ["logical" .= logical p,
                    "inputs" .= object ["interval_ms" .= bounds,"rows" .= length events,
                                        "history" .= length history]])

replayRequest :: Object -> Parser Value
replayRequest o = do
  strict o ["op","strategy","recording","evaluation"]
  program <- o .: "strategy" >>= strategy
  evaluation <- o .: "evaluation" :: Parser Text
  which <- case evaluation of
    "reference" -> pure Reference
    "incremental" -> pure Incremental
    _ -> fail "unsupported_operation"
  case program of
    Left denial -> pure (refusal denial)
    Right p -> do
      (c,history,events) <- o .: "recording" >>= recording
      initial <- reason (launch which p c history)
      (final,rows) <- reason (run initial events)
      let s = view final
          book = A.version (ledger final)
          quotes = [(m,times t,Q.number q,Q.bid q,Q.ask q,Q.bidSize q,Q.askSize q)
                   | (m,t,q) <- activeQuotes s]
      pure (object ["logical" .= logical p,"rows" .= map frame rows,
          "state" .= object (["schema" .= (1::Natural),"clock" .= clock s,
          "timer" .= expiry s,"positions" .= positions s,"bars" .= barVersions s,
          "quotes" .= quotes,"inventory" .= inventory final,"ledger" .= book,
          "applied" .= length events,"signal" .= signalPosition s]
          ++ privateFields (privateView s)
          ++ ["markets_state" .= marketViews final | not (null (marketViews final))])])
