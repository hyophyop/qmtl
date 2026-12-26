{-# LANGUAGE OverloadedStrings #-}
-- | Two-step installation of a limit over an existing account. This finite
-- rehearsal carries a real working order through resize, late trade and
-- cancellation. There is no order submission effect.
module Qmtl.Portfolio.Limit
  ( Binding(..), Proposal(..), Action(..), State, begin, advance
  , summary, accountVersion, stage, applied, capacity
  ) where

import Control.Monad (unless,when)
import Data.List (nub)
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Execution.Account as A
import Qmtl.Execution.Authority
import Qmtl.Strategy.Definition (validName)

-- Units and rounding have already been checked by the schema handshake.
data Binding = Binding
  { destination :: !(Text,Text,Text), members :: ![Text], asOf :: !Natural
  , source :: !Natural, policy :: !Natural
  } deriving (Eq,Show)
data Proposal = Proposal
  { ident :: !Text, target :: !Natural, binding :: !Binding
  , expectedVersion :: !Natural, expectedAccount :: !Natural
  } deriving (Eq,Show)
data Action = Plan !Proposal | Approve !Binding !Natural | Apply !Proposal
            | RequestCancel | Late !Text !Natural | Confirm !Natural
  deriving (Eq,Show)

data Decision = Empty | Planned !Proposal | Approved !Proposal !Natural
              | Applied !Proposal !Natural ![Natural] deriving (Eq,Show)
data State = State !Binding !Scope !Natural !Natural !Decision !A.Account deriving (Eq,Show)

begin :: Binding -> Natural -> Natural -> Natural -> Natural -> Either Text State
begin boundary version ledger limit locked = do
  let (world,name,market)=destination boundary
      actors=members boundary
  unless (source boundary/=0 && policy boundary==1 && not (null actors)
          && nub actors==actors && all validName actors) (Left "incompatible_schema")
  owner <- case actors of
    who:_ -> scope world who name market
    [] -> Left "invalid_scope"
  initial <- A.account name limit
  prior <- if locked==0 then pure initial
           else A.buy "old" owner 1 locked >>= (\request -> A.restoreWorking request initial)
  pure (State boundary owner version ledger Empty prior)

summary :: State -> [Natural]
summary (State _ _ v _ _ a) =
  [v,A.capacity a,A.used a,A.reserved a,positive (A.available a),positive (negate (A.available a))]
  where positive=fromInteger . max 0

accountVersion :: State -> Natural
accountVersion (State _ _ _ revision _ _)=revision

capacity :: State -> Natural
capacity (State _ _ _ _ _ a)=A.capacity a

stage :: State -> Text
stage (State _ _ _ _ status _) = case status of
  Empty -> "initial"
  Planned _ -> "planned"
  Approved _ _ -> "approved"
  Applied {} -> "applied"

applied :: State -> Maybe [Natural]
applied (State _ _ _ _ (Applied _ _ receipt) _) = Just receipt
applied _ = Nothing

advance :: State -> Action -> Either Text State
advance before@(State boundary owner version ledger decision account) action = case action of
  Plan plan -> do
    unless (validName (ident plan)) (Left "invalid_scope")
    case decision of
      Empty -> check plan >> pure (decide (Planned plan))
      Planned prior -> retry plan prior
      Approved prior _ -> retry plan prior
      Applied prior _ _ -> retry plan prior
  Approve allowed maximumRisk -> do
    unless (allowed==boundary) (Left "outside_approval")
    case decision of
      Planned plan -> do
        when (target plan>maximumRisk) (Left "outside_approval")
        check plan
        pure (decide (Approved plan maximumRisk))
      Approved _ n | n==maximumRisk -> pure before
      Applied _ n _ | n==maximumRisk -> pure before
      Empty -> Left "missing_plan"
      _ -> Left "request_conflict"
  Apply plan -> case decision of
    Applied prior _ _ -> retry plan prior
    Approved prior maximumRisk -> do
      unless (prior==plan) (Left "request_conflict")
      check plan
      let newAccount=A.resize (target plan) account
          changed=State boundary owner (version+1) (ledger+1) decision newAccount
      pure (State boundary owner (version+1) (ledger+1)
            (Applied plan maximumRisk (summary changed)) newAccount)
    _ -> Left "missing_approval"
  RequestCancel
    | A.consumed "reduce" account -> pure before
    | otherwise -> do
        let now=toInteger (asOf boundary)
            grant=Permit owner (Reduction "old") (A.generation account) (now+1) (Bounded 1 0) Nothing Nothing
            evidence=Evidence now now (A.generation account) True True True (Just Process) Process True
        (changed,_) <- A.consume grant evidence (A.version account) (A.Cancel "reduce" "old") account
        pure (update changed)
  Late receipt count -> do
    unless (validName receipt) (Left "invalid_scope")
    observe (A.Trade "old" receipt count)
  Confirm cumulative -> observe (A.CancelFinal "reduce" cumulative)
  where
    decide d = State boundary owner version ledger d account
    retry plan old=if old==plan then pure before else Left "request_conflict"
    update a=State boundary owner version (ledger+1) decision a
    observe notice=do
      (after,result)<-A.applyNotice notice account
      pure (if result==A.Duplicate then before else update after)
    check plan=do
      unless (binding plan==boundary) (Left "incompatible_schema")
      unless (version==expectedVersion plan && ledger==expectedAccount plan)
        (Left "version_conflict")
