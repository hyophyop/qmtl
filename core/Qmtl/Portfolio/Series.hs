{-# LANGUAGE OverloadedStrings #-}
-- | One recorded account, independent proposals and immutable installation
-- receipts. A receipt says what was installed, never what is currently free.
module Qmtl.Portfolio.Series
  ( State, begin, beginDiversified, Action(..), Response(..), Receipt(..)
  , Review(..), Choice(..), step, current, installedLimits
  ) where

import Control.Monad (unless,when)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Portfolio.Diversification as D
import qualified Qmtl.Portfolio.Limit as L
import qualified Qmtl.Portfolio.Policy as P

data Evidence = Score !P.Observation !P.Limits ![P.Request] | Sample !D.Sample deriving (Eq,Show)
data Choice = Priority !P.Proposal | Diversified !D.Sample !D.Target
-- A hold advances the input watermark but cannot carry an authorization.
data Review = Held !D.Sample !Text | Ready !Choice !Decision
data Receipt = Receipt !Text ![Natural] !Natural deriving (Eq,Show)
data Decision = Proposed | Approved !L.Authorization | Installed !Natural !Receipt
data Entry = Entry !L.Proposal !Evidence !Review
data State = State
  { current :: !L.State, latest :: !(Maybe Evidence), plans :: !(M.Map Text Entry)
  , installedLimits :: !(Maybe [Natural]) }
data Action = Propose !L.Proposal !P.Observation !P.Limits ![P.Request]
            | Diversify !L.Proposal !D.Sample
            | Approve !L.Proposal !Natural | Install !L.Proposal
            | Cancel | Trade !Text !Natural | Confirm !Natural
data Response = Response !Text !(Maybe (L.Proposal,Review)) !(Maybe Receipt)

begin :: L.Binding -> Natural -> Natural -> Natural -> Natural -> Either Text State
begin binding version ledger capacity reserved = do
  book <- L.begin binding version ledger capacity reserved
  unless (length (L.members binding)==2) (Left "invalid_scope")
  pure (State book Nothing M.empty Nothing)

beginDiversified :: L.Binding -> Natural -> Natural -> Natural -> Natural -> [Natural] -> Either Text State
beginDiversified binding version ledger capacity reserved opening = do
  unless (D.validOpening binding opening capacity) (Left "incompatible_schema")
  book <- L.beginDiversified binding version ledger capacity reserved
  pure (State book Nothing M.empty (Just opening))

report :: Text -> Entry -> Response
report label (Entry plan _ details) = Response label (Just (plan,details)) result
  where
    result = case details of
      Ready _ (Installed _ receipt) -> Just receipt
      _ -> Nothing

check :: State -> L.Proposal -> Evidence -> Either Text Review
check state plan (Sample input) = do
  unless (D.boundary input==L.binding plan) (Left "incompatible_schema")
  unless (installedLimits state==Just (D.previous input)) (Left "obligation_mismatch")
  unless (D.budget input==L.target plan) (Left "target_mismatch")
  pure (case D.evaluate input of
    D.Hold why -> Held input why
    D.Proposed target -> Ready (Diversified input target) Proposed)
check state plan (Score obs limits owners) = do
  let book = current state
  let basis = L.binding plan
      expected = L.Binding (L.destination basis) (map P.name owners) (P.cut obs) (P.revision obs) (P.policy obs)
  unless (basis==expected) (Left "incompatible_schema")
  unless (map (\r -> (P.holding r,P.reserved r)) owners == [L.obligations book,(0,0)])
    (Left "obligation_mismatch")
  chosen <- P.targets obs limits owners
  let gross = sum (map abs (M.elems (P.requested chosen)))
  unless (gross==toInteger (L.target plan)) (Left "target_mismatch")
  pure (Ready (Priority chosen) Proposed)

step :: State -> Action -> Either Text (State,Response)
step s action = case action of
  Propose plan obs limits owners -> propose plan (Score obs limits owners)
  Diversify plan input -> propose plan (Sample input)
  Approve plan cap -> do
    (entry,proof,chosen,decision) <- locate plan
    case decision of
      Proposed -> do
        sameCut plan
        grant <- L.review book plan cap
        pure (store s "approved" (Entry plan proof (Ready chosen (Approved grant))))
      Approved grant | L.maximumRisk grant==cap -> retry entry
      Installed n _ | n==cap -> retry entry
      _ -> Left "request_conflict"
  Install plan -> do
    (entry,proof,chosen,decision) <- locate plan
    case decision of
      Proposed -> Left "missing_approval"
      Installed _ _ -> retry entry
      Approved grant -> do
        sameCut plan
        installed <- L.install book grant
        let receipt = Receipt (L.ident plan) (L.summary installed) (L.accountVersion installed)
            allocations = case chosen of
              Priority _ -> Nothing
              Diversified _ target -> Just (D.limits target)
            updated = s {current=installed,installedLimits=allocations}
            reviewed = Ready chosen (Installed (L.maximumRisk grant) receipt)
        pure (store updated "applied" (Entry plan proof reviewed))
  Cancel -> record "cancel" L.RequestCancel
  Trade ident n -> record "trade" (L.Late ident n)
  Confirm n -> record "confirm" (L.Confirm n)
  where
    book = current s
    propose plan evidence = case M.lookup (L.ident plan) (plans s) of
      Just entry@(Entry prior old _)
        | prior==plan && old==evidence -> retry entry
        | otherwise -> Left "request_conflict"
      Nothing -> do
        let boundary = L.binding plan
        initial <- L.refresh boundary book
        draft <- L.advance initial (L.Plan plan)
        when (L.source boundary==L.source (L.basis book) && maybe False (/=evidence) (latest s))
          (Left "request_conflict")
        let state = s {latest=Just evidence,current=draft}
        review <- check state plan evidence
        let label = case review of Held{} -> "held"; Ready{} -> "planned"
        pure (store state label (Entry plan evidence review))
    retry entry = Right (s,report "retry" entry)
    locate plan = case M.lookup (L.ident plan) (plans s) of
      Nothing -> Left "missing_plan"
      Just entry@(Entry original proof review)
        | L.binding original/=L.binding plan -> Left "outside_approval"
        | original/=plan -> Left "request_conflict"
        | otherwise -> case review of
            Held{} -> Left "outside_approval"
            Ready chosen decision -> pure (entry,proof,chosen,decision)
    sameCut plan = unless (L.binding plan==L.basis book) (Left "stale_input")
    store state label entry@(Entry plan _ _) =
      (state {plans=M.insert (L.ident plan) entry (plans state)},report label entry)
    record label event = do
      updated <- L.advance book event
      let result = if L.accountVersion updated==L.accountVersion book then "duplicate" else label
      pure (s {current=updated},Response result Nothing Nothing)
