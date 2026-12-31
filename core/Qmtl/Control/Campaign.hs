{-# LANGUAGE OverloadedStrings #-}
-- | Exercise the institutional gate over an immutable evidence bundle.
-- The effective right to append to a recording is checked at each cut.
-- This state machine has no transition that grants trading rights.
module Qmtl.Control.Campaign
  ( Proposal(..), Environment(..), Event(..), Action(..), Observation(..), Decision
  , review, proposal, environment, revision, reason, allowed, phase, goal, epoch, approvedUntil
  , approvedLimit, pending, initiator, revisionOfGoal, stoppedBy, historyLimit
  ) where

import Control.Monad (unless,when)
import Data.Foldable (foldlM)
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Control.Review as R
import Qmtl.Execution.Authority (Effect(..))
import Qmtl.Strategy.Definition (validName)

data Proposal = Proposal
  { author :: !Text, account :: !Text, demand :: !Natural, maxApproved :: !Natural
  , eligibility :: !(Maybe Text), fingerprint :: !Text
  } deriving (Eq,Show)
data Environment = Environment
  { now :: !Integer, sameOwner :: !Bool, sameBuild :: !Bool, sameRead :: !Bool
  , generation :: !Text, reviewSupported :: !Bool
  } deriving (Eq,Show)
-- Only the owner can supply the proposal and observation. A reduction is
-- valid even without an active grant, including after an authority transfer.
data Action = Approve !Text !Text !Natural !Integer
            | Activate !Text | Recheck !Text | Stop !Text !Text
            | Tick !Observation | Apply | Reconcile deriving (Eq,Show)
data Event = Event !Natural !Text !Environment !Action deriving (Eq,Show)

-- The authenticated World writer compares the complete observed bundle
-- against its own immutable evidence. An observation can only restrict it.
data Observation = Observation
  { cut :: !Natural, sameScope :: !Bool, continuous :: !Bool
  , pathReady :: !Bool, ledgerReady :: !Bool, authorized :: !Bool
  } deriving (Eq,Show)
data Repair = Verify | Renew deriving (Eq,Ord,Show)
data Restriction = Clear | Held !Text !Repair | Awaiting !Repair deriving (Eq,Show)
data Grant = Grant !R.Approval !Natural !Integer deriving (Eq,Show)
data Target = Record !Grant | Withdraw !Text !Text !(Maybe Grant) deriving (Eq,Show)
data Delivery = Committed | Propagated | Reconciled deriving (Eq,Show)
data State = Proposed | Reviewed !Grant | Sent !Target !Delivery !Text !Natural deriving (Eq,Show)
data Decision = Decision
  { proposal :: !Proposal, environment :: !Environment, revision :: !Natural
  , stage :: !State, lastCut :: !Natural, restriction :: !Restriction
  } deriving (Eq,Show)

grant :: State -> Maybe Grant
grant Proposed=Nothing
grant (Reviewed g)=Just g
grant (Sent (Record g) _ _ _)=Just g
grant (Sent (Withdraw _ _ g) _ _ _)=g

revisionOfGoal :: Decision -> Maybe Natural
revisionOfGoal d=case stage d of
  Sent _ _ _ n -> Just n
  _ -> Nothing

phase :: Decision -> Text
phase d=case stage d of
  Proposed -> maybe "candidate" (const "held") (eligibility (proposal d))
  Reviewed _ -> "approved"
  Sent _ Committed _ _ -> "committed"
  Sent _ Propagated _ _ -> "propagated"
  Sent _ Reconciled _ _ -> "reconciled"

goal :: Decision -> Maybe Text
goal d=case stage d of
  Sent (Record _) _ _ _ -> Just "record"
  Sent Withdraw{} _ _ _ -> Just "stop"
  _ -> Nothing

stoppedBy :: Decision -> Maybe Text
stoppedBy d=case stage d of
  Sent (Withdraw _ scope _) _ _ _ -> Just scope
  _ -> Nothing

epoch :: Decision -> Maybe Text
epoch d=case stage d of
  Sent _ _ runtime _ -> Just runtime
  _ -> Nothing

pending :: Decision -> Bool
pending d=case stage d of
  Sent _ delivery _ _ -> delivery/=Reconciled
  _ -> False

approvedUntil :: Decision -> Maybe Integer
approvedUntil d=do Grant _ _ end<-grant (stage d); pure end

approvedLimit :: Decision -> Maybe Natural
approvedLimit d=do Grant _ n _<-grant (stage d); pure n

initiator :: Decision -> Maybe Text
initiator d=do Grant a _ _<-grant (stage d); pure (R.approvedBy a)

base :: Proposal -> Environment -> Either Text ()
base p e=do
  unless (sameOwner e) (Left "authority_changed")
  unless (sameBuild e) (Left "artifact_mismatch")
  unless (sameRead e) (Left "read_revoked")
  unless (reviewSupported e) (Left "unsupported_capability")
  maybe (pure ()) Left (eligibility p)

validate :: Proposal -> Environment -> Grant -> Either Text ()
validate p e (Grant approval amount untilAt)=do
  base p e
  case R.institutional R.BothPassed (author p) (account p) (Just approval) of
    Pass -> pure ()
    Hold why -> Left why
    Block why -> Left why
  when (amount<demand p || amount>maxApproved p) (Left "outside_approval")
  when (now e>=untilAt) (Left "expired")

restrictionCheck :: Restriction -> Either Text ()
restrictionCheck Clear = Right ()
restrictionCheck (Held why _) = Left why
restrictionCheck (Awaiting Verify) = Left "recheck_required"
restrictionCheck (Awaiting Renew) = Left "reapproval_required"

-- Restoration never reduces the required repair. In particular an
-- intervening gap must not turn a scope rollback into a mere recheck.
observe :: Decision -> Observation -> Either Text Restriction
observe d o = do
  when (cut o<=lastCut d) (Left "stale_evidence")
  when (goal d==Just "stop") (Left "withdrawn")
  let prior = case restriction d of
        Held _ required -> required
        Awaiting required -> required
        Clear -> Verify
      expired = maybe False (now (environment d)>=) (approvedUntil d)
      needed
        | not (sameScope o && authorized o) || expired = Renew
        | otherwise = prior
      fault
        | not (sameScope o) = Just "scope_changed"
        | not (authorized o) = Just "revoked"
        | not (continuous o) = Just "gap"
        | not (pathReady o) = Just "unqualified"
        | not (ledgerReady o) = Just "unreconciled"
        | otherwise = Nothing
  pure $ case fault of
    Just why -> Held why needed
    Nothing
      | grant (stage d)==Nothing -> Clear
      | needed==Renew -> Awaiting Renew
      | restriction d/=Clear && goal d==Just "record" -> Awaiting Verify
      | otherwise -> Clear

-- Revision one has no events. A full journal must be able to accept
-- withdrawal even when it can no longer record new adverse evidence.
ordinary :: Natural
ordinary = 1024

historyLimit :: Int
historyLimit = fromIntegral ordinary+3

full :: Decision -> Bool
full d = revision d>ordinary

drain :: Decision -> Action -> Bool
drain _ Stop{} = True
drain d Apply = goal d==Just "stop"
drain d Reconcile = goal d==Just "stop"
drain _ _ = False

reason :: Decision -> Maybe Text
reason d
  | goal d==Just "stop" = Just "withdrawn"
  | full d = Just "buffer_limit"
  | otherwise = either Just (const Nothing) $ do
      base p e
      restrictionCheck (restriction d)
      case stage d of
        Proposed -> Left "missing_approval"
        Reviewed g -> validate p e g
        Sent Withdraw{} _ _ _ -> Left "withdrawn"
        Sent (Record g) _ runtime _ -> do
          validate p e g
          unless (runtime==generation e) (Left "recheck_required")
  where p=proposal d; e=environment d

allowed :: Decision -> Bool
allowed d=case stage d of
  Sent (Record _) Reconciled _ _ -> reason d==Nothing
  _ -> False

advance :: Decision -> Event -> Either Text Decision
advance old (Event previous proof e action)=do
  unless (proof==fingerprint p) (Left "different_lineage")
  unless (previous==revision old) (Left "version_conflict")
  unless (now e>=now (environment old) && validName (generation e)) (Left "invalid_clock")
  when (full old && not (drain old action)) (Left "buffer_limit")
  case action of
    Tick o -> do
      barrier <- observe next o
      pure next {lastCut=cut o,restriction=barrier}
    Stop actor scope -> do
      unless (validName actor && scope `elem` ["strategy","account","world"]) (Left "invalid_scope")
      when (goal old==Just "stop") (Left "withdrawn")
      pure (sent (Withdraw actor scope (grant s)))
    Approve actor name amount end -> do
      case (s, restriction old) of
        (Proposed, Clear) -> pure ()
        (Sent (Record _) _ _ _, Awaiting Renew) -> sameLimit amount
        (Reviewed _, Awaiting Renew) -> sameLimit amount
        (_, Held why _) -> Left why
        _ -> Left "request_conflict"
      evidence <- R.approval actor [name]
      let g=Grant evidence amount end
      validate p e g
      pure next {stage=Reviewed g,restriction=Clear}
    Activate actor -> case s of
      Reviewed g -> restrictionCheck (restriction old) >> activate actor g
      Proposed -> base p e >> Left "missing_approval"
      _ -> Left "request_conflict"
    Recheck actor -> case s of
      Sent (Record g) _ _ _ -> do
        case restriction old of
          Awaiting Verify -> pure ()
          other -> restrictionCheck other
        activate actor g
      Sent Withdraw{} _ _ _ -> Left "withdrawn"
      _ -> Left "missing_approval"
    Apply -> deliver Committed Propagated
    Reconcile -> deliver Propagated Reconciled
  where
    p=proposal old
    s=stage old
    next=old {environment=e,revision=previous+1}
    sent target=next {stage=Sent target Committed (generation e) (previous+1),restriction=Clear}
    sameLimit amount=unless (Just amount==approvedLimit old) (Left "outside_approval")
    activate actor g@(Grant evidence _ _)=do
      unless (actor==R.approvedBy evidence) (Left "forbidden")
      validate p e g
      pure (sent (Record g))
    deliver from to=case s of
      Sent target delivery runtime version | delivery==from -> do
        owner <- case target of
          Withdraw {} -> pure (generation e)
          Record g -> do
            restrictionCheck (restriction old)
            validate p e g
            unless (runtime==generation e) (Left "recheck_required")
            pure runtime
        pure next {stage=Sent target to owner version}
      _ -> Left "pending_input"

-- Rebuild every decision using its original cut, then evaluate the current
-- authority independently. A changed build must not suppress older evidence.
review :: Proposal -> [Event] -> Environment -> Either Text Decision
review p history current=do
  unless (all validName [author p,account p,fingerprint p,generation current]
          && demand p<=maxApproved p) (Left "invalid_scope")
  let initial=Decision p (current {now=0}) 1 Proposed 0 Clear
  d <- foldlM advance initial history
  when (now current<now (environment d)) (Left "invalid_clock")
  pure d {environment=current}
