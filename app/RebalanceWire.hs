{-# LANGUAGE OverloadedStrings #-}
module RebalanceWire (errors, preview) where

import Control.Monad (foldM,unless,when)
import Data.Aeson
import Data.Aeson.Types (Parser)
import qualified Data.Aeson.KeyMap as KM
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Portfolio.Policy as P
import qualified Qmtl.Portfolio.Limit as L
import StrategyWire (strict,reason)
import BookWire (schema)

errors :: [Text]
errors = ["missing_input","stale_input","future_input","outside_approval","invalid_input",
          "version_conflict","missing_plan","pending_order"]

require :: Object -> [Key] -> Parser ()
require o fields=unless (all (\k -> maybe False (/=Null) (KM.lookup k o)) fields) (fail "missing_input")

request :: Object -> Parser P.Request
request o = do
  let keys=["owner","factor","target","performance","volatility","holding","reserved"]
  strict o keys
  require o keys
  P.Request <$> o .: "owner" <*> o .: "factor" <*> o .: "target" <*> o .: "performance"
            <*> o .: "volatility" <*> o .: "holding" <*> o .: "reserved"

preview :: Object -> Parser Value
preview o = do
  let required=["schema","cut","window","observed","ttl","source_revision","policy","desk",
                "outside_pending","liquid","unit_cost","cost_per_change","risk_budget","factor_limit",
                "correlation_bps","high_correlation_bps","owners"]
  strict o (["op","plan","actions","current","approval"]++required)
  require o required
  place <- o .: "schema" >>= schema
  observation <- P.Observation <$> o .: "cut" <*> o .: "window" <*> o .: "observed"
                               <*> o .: "ttl" <*> o .: "source_revision" <*> o .: "policy"
  limits <- P.Limits <$> o .: "desk" <*> o .: "outside_pending" <*> o .: "liquid" <*> o .: "unit_cost"
                     <*> o .: "cost_per_change" <*> o .: "risk_budget" <*> o .: "factor_limit"
                     <*> o .: "correlation_bps" <*> o .: "high_correlation_bps"
  owners <- o .: "owners" >>= mapM request
  proposal <- reason (P.targets observation limits owners)
  let basis=L.Binding place (map P.name owners) (P.cut observation) (P.revision observation) (P.policy observation)
      result=["limits" .= P.requested proposal,"cost" .= P.cost proposal,"priority" .= P.priority proposal,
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
