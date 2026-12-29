{-# LANGUAGE OverloadedStrings #-}
-- | One recorded account, independent proposals and immutable installation
-- receipts. A receipt says what was installed, never what is currently free.
module Qmtl.Portfolio.Series
  ( State, begin, Action(..), Response(..), Receipt(..), step, current
  ) where

import Control.Monad (unless,when)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Portfolio.Limit as L
import qualified Qmtl.Portfolio.Policy as P

data Evidence = Evidence !P.Observation !P.Limits ![P.Request] deriving (Eq,Show)
data Receipt = Receipt !Text ![Natural] !Natural deriving (Eq,Show)
data Decision = Proposed | Approved !L.Authorization | Installed !Natural !Receipt
data Entry = Entry !L.Proposal !Evidence !P.Proposal !Decision
data State = State
  { current :: !L.State, latest :: !(Maybe Evidence), plans :: !(M.Map Text Entry) }
data Action = Propose !L.Proposal !P.Observation !P.Limits ![P.Request]
            | Approve !L.Proposal !Natural | Install !L.Proposal
            | Cancel | Trade !Text !Natural | Confirm !Natural
data Response = Response !Text !(Maybe (L.Proposal,P.Proposal)) !(Maybe Receipt)

begin :: L.Binding -> Natural -> Natural -> Natural -> Natural -> Either Text State
begin binding version ledger capacity reserved = do
  book <- L.begin binding version ledger capacity reserved
  unless (length (L.members binding)==2) (Left "invalid_scope")
  pure (State book Nothing M.empty)

report :: Text -> Entry -> Response
report label (Entry plan _ details status) = Response label (Just (plan,details)) result
  where
    result = case status of
      Installed _ receipt -> Just receipt
      _ -> Nothing

check :: L.State -> L.Proposal -> Evidence -> Either Text P.Proposal
check book plan (Evidence obs limits owners) = do
  let basis = L.binding plan
      expected = L.Binding (L.destination basis) (map P.name owners) (P.cut obs) (P.revision obs) (P.policy obs)
  unless (basis==expected) (Left "incompatible_schema")
  unless (map (\r -> (P.holding r,P.reserved r)) owners == [L.obligations book,(0,0)])
    (Left "obligation_mismatch")
  chosen <- P.targets obs limits owners
  let gross = sum (map abs (M.elems (P.requested chosen)))
  unless (gross==toInteger (L.target plan)) (Left "target_mismatch")
  pure chosen

step :: State -> Action -> Either Text (State,Response)
step s action = case action of
  Propose plan obs limits owners -> do
    let evidence = Evidence obs limits owners
    case M.lookup (L.ident plan) (plans s) of
      Just entry@(Entry prior old _ _)
        | prior==plan && old==evidence -> retry entry
        | otherwise -> Left "request_conflict"
      Nothing -> do
        let boundary = L.binding plan
        initial <- L.refresh boundary book
        draft <- L.advance initial (L.Plan plan)
        when (L.source boundary==L.source (L.basis book) && maybe False (/=evidence) (latest s))
          (Left "request_conflict")
        policy <- check draft plan evidence
        pure (store (s {latest=Just evidence,current=draft}) "planned" (Entry plan evidence policy Proposed))
  Approve plan cap -> do
    entry@(Entry _ proof chosen decision) <- locate plan
    case decision of
      Proposed -> do
        sameCut plan
        grant <- L.review book plan cap
        pure (store s "approved" (Entry plan proof chosen (Approved grant)))
      Approved grant | L.maximumRisk grant==cap -> retry entry
      Installed n _ | n==cap -> retry entry
      _ -> Left "request_conflict"
  Install plan -> do
    entry@(Entry _ proof chosen decision) <- locate plan
    case decision of
      Proposed -> Left "missing_approval"
      Installed _ _ -> retry entry
      Approved grant -> do
        sameCut plan
        installed <- L.install book grant
        let receipt = Receipt (L.ident plan) (L.summary installed) (L.accountVersion installed)
        pure (store (s {current=installed}) "applied" (Entry plan proof chosen (Installed (L.maximumRisk grant) receipt)))
  Cancel -> record "cancel" L.RequestCancel
  Trade ident n -> record "trade" (L.Late ident n)
  Confirm n -> record "confirm" (L.Confirm n)
  where
    book = current s
    retry entry = Right (s,report "retry" entry)
    locate plan = case M.lookup (L.ident plan) (plans s) of
      Nothing -> Left "missing_plan"
      Just entry@(Entry original _ _ _)
        | L.binding original/=L.binding plan -> Left "outside_approval"
        | original/=plan -> Left "request_conflict"
        | otherwise -> Right entry
    sameCut plan = unless (L.binding plan==L.basis book) (Left "stale_input")
    store state label entry@(Entry plan _ _ _) =
      (state {plans=M.insert (L.ident plan) entry (plans state)},report label entry)
    record label event = do
      updated <- L.advance book event
      let result = if L.accountVersion updated==L.accountVersion book then "duplicate" else label
      pure (s {current=updated},Response result Nothing Nothing)
