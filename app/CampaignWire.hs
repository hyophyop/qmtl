{-# LANGUAGE OverloadedStrings #-}
module CampaignWire (errors, Stage(..), evaluateCut, gate, share, comparisons) where

import Control.Monad (unless,when)
import Data.Aeson
import qualified Data.Aeson.KeyMap as KM
import Data.Aeson.Types (Parser)
import Data.Text (Text)
import qualified Qmtl.Control.Assessment as A
import qualified Qmtl.Control.Campaign as C
import qualified Qmtl.Placement.Identity as I
import Qmtl.Strategy.Definition (marketNames,validName)
import Qmtl.Strategy.Replay (cut)
import ReplayWire (recording,frame)
import qualified RiskWire
import StrategyWire (strict,reason,strategy,logical)

errors :: [Text]
errors = ["stale_evidence","scope_changed","revoked","reapproval_required","unsupported_capability","missing_history","evaluation_failed","different_result",
          "different_lineage","missing_approval","expired","self_approval","recheck_required",
          "withdrawn","authority_changed","artifact_mismatch","invalid_identity","invalid_lineage",
          "private_state","recompute_forbidden","invalid_clock","replay_only"]

data Stage = Prepare | FirstJudgment | Assess

evaluateCut :: Stage -> Object -> Parser Value
evaluateCut stage o = do
  strict o ["op","strategy","recording","backfill"]
  program <- o .: "strategy" >>= strategy >>= either (const (fail "invalid_type")) pure
  body <- o .: "recording"
  (config,original,events) <- recording body
  backfill <- o .: "backfill"
  (_,extra,_) <- recording (KM.insert "events" (toJSON ([]::[Value])) (KM.insert "history" backfill body))
  let evidence history=["logical" .= logical program,"history" .= A.bars history,"cut" .= cut config,
                        "supplemented" .= A.supplemented history,"missing" .= A.gaps history]
  case stage of
    Prepare -> object . evidence <$> reason (A.prepare program config original extra events)
    FirstJudgment -> do
      rows <- reason (A.firstJudgment program config original extra events)
      pure (object ["rows" .= map frame rows])
    Assess -> do
      (history,result) <- reason (A.assessWithHistory program config original extra events)
      let (outcome,divergence,simulation)=case result of
            A.Ineligible why at report -> (why,at,report)
            A.Candidate report -> ("candidate",Nothing,Just report)
      pure (object (["outcome" .= outcome,"first_difference" .= divergence,
                     "simulation" .= fmap (simulated program) simulation]++evidence history))
  where
    posting (i,action) = case action of
      A.PriceAt px -> toJSON (i,String "mark",px)
      A.Create k p n -> toJSON (i,String "new",k,p,n)
      A.Repriced k target px -> toJSON (i,String "amend",k,target,px)
      A.Reduce k target -> toJSON (i,String "cancel",k,target)
      A.Matched k order n -> toJSON (i,String "fill",k,order,n)
      A.Released k n -> toJSON (i,String "released",k,n)
    simulated program s=object $ ["rows" .= map frame (A.frames s),"postings" .= map posting (A.postings s),
                        "first" .= A.first s,"quotes" .= A.count s,"peak" .= A.peak s,
                        "fill_judgments" .= A.fillDecisions s,"applied" .= A.appliedEvents s,
                        "inventory" .= A.ending s]
                        ++["preparation" .= A.preparation s | length (marketNames program)>1]

environment :: Object -> Parser C.Environment
environment o=do
  strict o ["now","owner","build","read","generation","review"]
  C.Environment <$> o .: "now" <*> o .: "owner" <*> o .: "build" <*> o .: "read" <*> o .: "generation"
                <*> (if KM.member "review" o then o .: "review" else pure True)

entry :: Object -> Parser C.Event
entry o=do
  strict o ["revision","proof","env","action"]
  parts <- o .: "action"
  action <- case parts of
    [String "approve",name,acct,amount,expiry] ->
      C.Approve <$> parseJSON name <*> parseJSON acct <*> parseJSON amount <*> parseJSON expiry
    [String "activate",name] -> C.Activate <$> parseJSON name
    [String "recheck",name] -> C.Recheck <$> parseJSON name
    [String "stop",name,scope] -> C.Stop <$> parseJSON name <*> parseJSON scope
    [String "tick",String "operator",number,String seal,changed,inputs,path,ledger,permission] -> do
      differences <- parseJSON changed :: Parser [Text]
      unless (validName seal && length differences<=22 && all validName differences) (fail "invalid_scope")
      C.Tick <$> (C.Observation <$> parseJSON number <*> pure (null differences)
                 <*> parseJSON inputs <*> parseJSON path <*> parseJSON ledger <*> parseJSON permission)
    [String "apply"] -> pure C.Apply
    [String "reconcile"] -> pure C.Reconcile
    _ -> fail "unsupported_operation"
  C.Event <$> o .: "revision" <*> o .: "proof" <*> (o .: "env" >>= environment) <*> pure action

gate :: Object -> Parser Value
gate o = do
  strict o ["op","proposal","history","env","risk"]
  p <- o .: "proposal"
  strict p ["author","account","demand","ceiling","hold","proof"]
  proposal <- C.Proposal <$> p .: "author" <*> p .: "account" <*> p .: "demand"
                         <*> p .: "ceiling" <*> p .: "hold" <*> p .: "proof"
  history <- o .: "history" >>= mapM entry
  when (length history>C.historyLimit) (fail "buffer_limit")
  current <- o .: "env" >>= environment
  d <- reason (C.review proposal history current)
  limits <- if KM.member "risk" o
    then do
      result <- o .: "risk" >>= RiskWire.check d
      pure ["limits" .= result]
    else pure []
  pure (object (limits++["revision" .= C.revision d,"epoch" .= C.epoch d,"goal" .= C.goal d,
                "target_version" .= C.revisionOfGoal d,"phase" .= C.phase d,"reason" .= C.reason d,
                "active" .= C.allowed d,"unacknowledged" .= C.pending d,"reviewer" .= C.initiator d,
                "expires" .= C.approvedUntil d,"maximum" .= C.approvedLimit d,
                "scope" .= C.stoppedBy d,"trade" .= False]))

-- Readers are compared at the same immutable feature cut. Private strategy
-- state cannot be exported even between identical executions.
reader :: I.Work -> Object -> Parser I.Access
reader work o = do
  strict o ["slot","graph","artifact","world","domain","as_of","feed","market","position",
            "input","read","revision","order"]
  slot <- o .: "slot"
  graph <- o .: "graph"
  build <- o .: "artifact"
  world <- o .: "world"
  domain <- o .: "domain"
  cutAt <- o .: "as_of"
  market <- o .: "market"
  source <- o .: "feed"
  version <- o .: "revision"
  pos <- o .: "position"
  digest <- o .: "input"
  order <- o .: "order"
  permitted <- o .: "read"
  ctx <- reason (I.context graph build world domain cutAt market 1)
  point <- reason (I.sourceVersion source version pos digest)
  picture <- reason (I.snapshot ctx [point] cutAt order work)
  pure (I.Access slot (if permitted then I.Both else I.NoAccess) picture)

share :: Object -> Parser Value
share o = do
  strict o ["op","producer","reader","private"]
  private <- o .: "private"
  let work=if private then I.PrivateState else I.Immutable
  comparison <$> (o .: "producer" >>= reader work) <*> (o .: "reader" >>= reader work)

-- Use the same per-reader checks for both types of work in one bounded exchange.
comparisons :: Object -> Parser Value
comparisons o = do
  strict o ["op","producer","readers"]
  origin <- o .: "producer"
  targets <- o .: "readers"
  when (length targets>32) (fail "buffer_limit")
  public <- reader I.Immutable origin
  private <- reader I.PrivateState origin
  let check target = do
        shared <- reader I.Immutable target
        local <- reader I.PrivateState target
        pure (object ["calculation" .= comparison public shared,
                      "strategy_state" .= comparison private local])
  toJSON <$> mapM check (targets :: [Object])

comparison :: I.Access -> I.Access -> Value
comparison source@(I.Access _ _ x) consumer@(I.Access _ _ y) =
  let outcome=I.reuse source [consumer]
  in object ["identical" .= (x==y),"eligible" .= either (const False) (const True) outcome,
             "reason" .= either Just (const Nothing) outcome]
