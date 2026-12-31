{-# LANGUAGE OverloadedStrings #-}
module RebalanceWire (errors, preview, diversification, series) where

import Control.Monad (foldM,unless,when)
import Data.Aeson
import Data.Aeson.Types (Parser)
import qualified Data.Aeson.KeyMap as KM
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified DiversificationWire as DW
import qualified Qmtl.Portfolio.Diversification as D
import qualified Qmtl.Portfolio.Policy as P
import qualified Qmtl.Portfolio.Limit as L
import qualified Qmtl.Portfolio.Series as S
import StrategyWire (strict,reason)
import BookWire (schema)

errors :: [Text]
errors = ["missing_input","stale_input","future_input","outside_approval","invalid_input",
          "version_conflict","missing_plan","pending_order","obligation_mismatch","target_mismatch"]

require :: Object -> [Key] -> Parser ()
require o fields=unless (all (\k -> maybe False (/=Null) (KM.lookup k o)) fields) (fail "missing_input")

request :: Object -> Parser P.Request
request o = do
  let keys=["owner","factor","target","performance","volatility","holding","reserved"]
  strict o keys
  require o keys
  P.Request <$> o .: "owner" <*> o .: "factor" <*> o .: "target" <*> o .: "performance"
            <*> o .: "volatility" <*> o .: "holding" <*> o .: "reserved"

sample :: [Key] -> Object -> Parser (L.Binding,P.Observation,P.Limits,[P.Request])
sample extras o = do
  let required=["schema","cut","window","observed","ttl","source_revision","policy","desk",
                "outside_pending","liquid","unit_cost","cost_per_change","risk_budget","factor_limit",
                "correlation_bps","high_correlation_bps","owners"]
  strict o (extras++required)
  require o required
  place <- o .: "schema" >>= schema
  observation <- P.Observation <$> o .: "cut" <*> o .: "window" <*> o .: "observed"
                               <*> o .: "ttl" <*> o .: "source_revision" <*> o .: "policy"
  limits <- P.Limits <$> o .: "desk" <*> o .: "outside_pending" <*> o .: "liquid" <*> o .: "unit_cost"
                     <*> o .: "cost_per_change" <*> o .: "risk_budget" <*> o .: "factor_limit"
                     <*> o .: "correlation_bps" <*> o .: "high_correlation_bps"
  owners <- o .: "owners" >>= mapM request
  let basis=L.Binding place (map P.name owners) (P.cut observation) (P.revision observation) (P.policy observation)
  pure (basis,observation,limits,owners)

preview :: Object -> Parser Value
preview o = do
  (basis,observation,limits,owners) <- sample ["op","plan","actions","current","approval"] o
  proposal <- reason (P.targets observation limits owners)
  let result=["limits" .= P.requested proposal,"cost" .= P.cost proposal,"priority" .= P.priority proposal,
              "over" .= P.excess proposal,"reduce_first" .= P.reduce proposal,"free" .= P.headroom proposal,
              "source" .= P.revision observation,"cut" .= P.cut observation,"policy" .= P.policy observation,
              "trade" .= False]
  if KM.member "plan" o then do
    trial <- rehearsal o basis
    pure (object (("application" .= trial):result))
  else do
    when (any (`KM.member` o) ["actions","current","approval"]) (fail "missing_plan")
    pure (object result)

-- Current state and the approving scope are separate from the proposed
-- binding. This command has no access to a service's real authority.
binding :: Object -> Parser L.Binding
binding o = L.Binding <$> (o .: "schema" >>= schema) <*> o .: "owners" <*> o .: "cut"
                      <*> o .: "source_revision" <*> o .: "policy"

diversification :: Object -> Parser Value
diversification o = do
  basis <- binding o
  inputs <- DW.readSample ["op"] basis o
  pure (object (DW.report inputs (D.evaluate inputs)))

rehearsal :: Object -> L.Binding -> Parser Value
rehearsal o basis = do
  plan <- o .: "plan"
  strict plan ["id","target","approved_max","allocation_version","account_version","limit","reserved"]
  proposed <- L.Proposal <$> plan .: "id" <*> plan .: "target" <*> pure basis
                         <*> plan .: "allocation_version" <*> plan .: "account_version"
  cap <- plan .: "approved_max"
  initial <- plan .: "limit"
  prior <- plan .: "reserved"
  let keys=["schema","owners","cut","source_revision","policy"]
  (current,v,ledger) <- if KM.member "current" o then do
        now <- o .: "current"
        strict now (keys++["allocation_version","account_version"])
        (,,) <$> binding now <*> now .: "allocation_version" <*> now .: "account_version"
      else pure (basis,L.expectedVersion proposed,L.expectedAccount proposed)
  approval <- if KM.member "approval" o then do
        authority <- o .: "approval"
        strict authority keys
        binding authority
      else pure basis
  start <- reason (L.begin current v ledger initial prior)
  actions <- o .: "actions" :: Parser [Value]
  when (length actions>128) (fail "buffer_limit")
  events <- mapM (parseStep proposed approval cap) actions
  let advance (before,seen) commands = do
        after <- foldM L.advance before commands
        pure (after,after:seen)
  (result,states) <- reason (foldM advance (start,[]) events)
  let rows=reverse states
  pure (object ["rows" .= map L.summary rows,"stages" .= map L.stage rows,
                "account_versions" .= map L.accountVersion rows,"receipt" .= L.applied result,
                "id" .= L.ident proposed,"limit" .= L.capacity result])

parseStep :: L.Proposal -> L.Binding -> Natural -> Value -> Parser [L.Action]
parseStep plan allowed cap value = case value of
  String "plan" -> pure [L.Plan plan]
  String "approve" -> pure [L.Approve allowed cap]
  String "apply" -> pure [L.Apply plan]
  String "retry" -> pure [L.Apply plan]
  String "cancel" -> pure [L.RequestCancel]
  String "late_fill" -> pure [L.RequestCancel,L.Late "late" 1]
  String "confirm_cancel" -> pure [L.Confirm 1]
  _ -> do
    parts <- parseJSON value
    case parts of
      [String "fill",k,q] -> do
        fill <- L.Late <$> parseJSON k <*> parseJSON q
        pure [fill]
      [String "confirmed",n] -> (:[]) . L.Confirm <$> parseJSON n
      [String "apply",n] -> do
        target <- parseJSON n
        pure [L.Apply plan {L.target=target}]
      _ -> fail "unsupported_operation"

scopeRecord :: Object -> Parser L.Binding
scopeRecord o = do
  strict o ["schema","owners","cut","source_revision","policy"]
  binding o

series :: Object -> Parser Value
series o = do
  strict o ["op","plan","events"]
  config <- o .: "plan"
  let fields = ["operation","binding","allocation_version","account_version","limit","reserved"]
  tag <- config .: "operation"
  boundary <- config .: "binding" >>= scopeRecord
  version <- config .: "allocation_version"
  ledger <- config .: "account_version"
  capacity <- config .: "limit"
  locked <- config .: "reserved"
  start <- case tag of
    String "allocation@1" -> do
      strict config fields
      reason (S.begin boundary version ledger capacity locked)
    String "allocation@2" -> do
      strict config ("initial_limits":fields)
      opening <- config .: "initial_limits"
      reason (S.beginDiversified boundary version ledger capacity locked opening)
    _ -> fail "unsupported_schema"
  events <- o .: "events"
  when (length events>256) (fail "buffer_limit")
  let go _ [] = pure []
      go state (x:xs) = do
        action <- seriesEvent (L.policy boundary) x
        (updated,answer) <- reason (S.step state action)
        (seriesFrame updated answer :) <$> go updated xs
  frames <- go start events
  pure (object ["frames" .= frames])

seriesEvent :: Natural -> Object -> Parser S.Action
seriesEvent policy o = do
  kind <- o .: "kind" :: Parser Text
  let proposal basis = L.Proposal <$> o .: "id" <*> o .: "target" <*> pure basis
                      <*> o .: "allocation_version" <*> o .: "account_version"
      message keys = strict o (["kind","id","target","allocation_version","account_version"]++keys)
      ref = o .: "binding" >>= scopeRecord >>= proposal
  case kind of
    "plan" | policy==2 -> do
      message ["sample"]
      raw <- o .: "sample"
      basis <- binding raw
      input <- DW.readSample [] basis raw
      S.Diversify <$> proposal basis <*> pure input
    "plan" -> do
      message ["sample"]
      (basis,obs,limits,owners) <- o .: "sample" >>= sample []
      plan <- proposal basis
      pure (S.Propose plan obs limits owners)
    "approve" -> message ["binding","maximum"] >> (S.Approve <$> ref <*> o .: "maximum")
    "apply" -> message ["binding"] >> (S.Install <$> ref)
    "cancel" -> strict o ["kind"] >> pure S.Cancel
    "trade" -> strict o ["kind","id","size"] >> (S.Trade <$> o .: "id" <*> o .: "size")
    "confirm" -> strict o ["kind","cumulative"] >> (S.Confirm <$> o .: "cumulative")
    _ -> fail "unsupported_operation"

seriesFrame :: S.State -> S.Response -> Value
seriesFrame state (S.Response label dataSet receipt) =
  let current = S.current state
      proof (plan,review) = object (["id" .= L.ident plan,"target" .= L.target plan] ++ details plan review)
      details _ (S.Held input why) = DW.report input (D.Hold why)
      details _ (S.Ready (S.Diversified input target) _) = DW.report input (D.Proposed target)
      details plan (S.Ready (S.Priority chosen) _) = [
        "limits" .= P.requested chosen,"cost" .= P.cost chosen,"priority" .= P.priority chosen,
        "over" .= P.excess chosen,"reduce_first" .= P.reduce chosen,"free" .= P.headroom chosen,
        "source" .= L.source (L.binding plan),"cut" .= L.asOf (L.binding plan),
        "policy" .= L.policy (L.binding plan)]
      applied (S.Receipt key row ledger) = object ["id" .= key,"summary" .= row,"account_version" .= ledger]
      distribution = case S.installedLimits state of
        Nothing -> []
        Just values ->
          let (owned,locked) = L.obligations current
              charges = take (length values) ((owned+locked):repeat 0)
              over used cap = used-min used cap
          in ["installed_limits" .= values, "excess" .= zipWith over charges values]
  in object (distribution ++ ["result" .= label,"trade" .= False,"summary" .= L.summary current,
             "account_version" .= L.accountVersion current,"proposal" .= fmap proof dataSet,
             "receipt" .= fmap applied receipt])
