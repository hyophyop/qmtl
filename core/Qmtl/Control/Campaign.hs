{-# LANGUAGE OverloadedStrings #-}
-- | Exercise the institutional gate over an immutable evidence bundle.
-- The effective right to append to a recording is checked at each cut.
-- This state machine has no transition that grants trading rights.
module Qmtl.Control.Campaign
  ( Proposal(..), Environment(..), Event(..), Action(..), Decision
  , review, revision, reason, allowed, phase, goal, epoch, approvedUntil
  , approvedLimit, pending, initiator, revisionOfGoal, stoppedBy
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
            | Apply | Reconcile deriving (Eq,Show)
data Event = Event !Natural !Text !Environment !Action deriving (Eq,Show)

data Grant = Grant !R.Approval !Natural !Integer deriving (Eq,Show)
data Target = Record !Grant | Withdraw !Text !Text !(Maybe Grant) deriving (Eq,Show)
data Delivery = Committed | Propagated | Reconciled deriving (Eq,Show)
data State = Proposed | Reviewed !Grant | Sent !Target !Delivery !Text !Natural deriving (Eq,Show)
data Decision = Decision !Proposal !Environment !Natural !State deriving (Eq,Show)

grant :: State -> Maybe Grant
grant Proposed=Nothing
grant (Reviewed g)=Just g
grant (Sent (Record g) _ _ _)=Just g
grant (Sent (Withdraw _ _ g) _ _ _)=g

revision :: Decision -> Natural
revision (Decision _ _ n _)=n

revisionOfGoal :: Decision -> Maybe Natural
revisionOfGoal (Decision _ _ _ (Sent _ _ _ n))=Just n
revisionOfGoal _=Nothing

phase :: Decision -> Text
phase (Decision p _ _ s)=case s of
  Proposed -> maybe "candidate" (const "held") (eligibility p)
  Reviewed _ -> "approved"
  Sent _ Committed _ _ -> "committed"
  Sent _ Propagated _ _ -> "propagated"
  Sent _ Reconciled _ _ -> "reconciled"

goal :: Decision -> Maybe Text
goal (Decision _ _ _ (Sent target _ _ _))=Just (case target of Record _ -> "record"; Withdraw {} -> "stop")
goal _=Nothing

stoppedBy :: Decision -> Maybe Text
stoppedBy (Decision _ _ _ (Sent (Withdraw _ scope _) _ _ _))=Just scope
stoppedBy _=Nothing

epoch :: Decision -> Maybe Text
epoch (Decision _ _ _ (Sent _ _ runtime _))=Just runtime
epoch _=Nothing

pending :: Decision -> Bool
pending (Decision _ _ _ (Sent _ d _ _))=d/=Reconciled
pending _=False

approvedUntil :: Decision -> Maybe Integer
approvedUntil (Decision _ _ _ s)=do Grant _ _ end<-grant s; pure end

approvedLimit :: Decision -> Maybe Natural
approvedLimit (Decision _ _ _ s)=do Grant _ n _<-grant s; pure n

initiator :: Decision -> Maybe Text
initiator (Decision _ _ _ s)=do Grant a _ _<-grant s; pure (R.approvedBy a)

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

reason :: Decision -> Maybe Text
reason (Decision p e _ s)=either Just (const Nothing) $ case s of
  Proposed -> base p e >> Left "missing_approval"
  Reviewed g -> validate p e g
  Sent (Withdraw {}) _ _ _ -> Left "withdrawn"
  Sent (Record g) _ runtime _ -> do
    validate p e g
    unless (runtime==generation e) (Left "recheck_required")

allowed :: Decision -> Bool
allowed d@(Decision _ _ _ (Sent (Record _) Reconciled _ _)) = reason d==Nothing
allowed _=False

advance :: Decision -> Event -> Either Text Decision
advance (Decision p old n s) (Event previous proof e action)=do
  unless (proof==fingerprint p) (Left "different_lineage")
  unless (previous==n) (Left "version_conflict")
  unless (now e>=now old && validName (generation e)) (Left "invalid_clock")
  next <- case action of
    Stop actor scope -> do
      unless (validName actor && scope `elem` ["strategy","account","world"]) (Left "invalid_scope")
      case s of
        Sent (Withdraw {}) _ _ _ -> Left "withdrawn"
        _ -> pure (sent (Withdraw actor scope (grant s)))
    Approve actor name amount end -> case s of
      Proposed -> do
        evidence <- R.approval actor [name]
        let g=Grant evidence amount end
        validate p e g
        pure (Reviewed g)
      _ -> Left "request_conflict"
    Activate actor -> case s of
      Reviewed g -> activate actor g
      Proposed -> base p e >> Left "missing_approval"
      _ -> Left "request_conflict"
    Recheck actor -> case s of
      Sent (Record g) _ _ _ -> activate actor g
      Sent (Withdraw {}) _ _ _ -> Left "withdrawn"
      _ -> Left "missing_approval"
    Apply -> case s of
      Sent target Committed runtime version -> deliver target runtime version Propagated
      _ -> Left "pending_input"
    Reconcile -> case s of
      Sent target Propagated runtime version -> deliver target runtime version Reconciled
      _ -> Left "pending_input"
  pure (Decision p e (n+1) next)
  where
    sent target=Sent target Committed (generation e) (n+1)
    activate actor g@(Grant evidence _ _)=do
      unless (actor==R.approvedBy evidence) (Left "forbidden")
      validate p e g
      pure (sent (Record g))
    deliver target runtime version stage=case target of
      Withdraw {} -> pure (Sent target stage (generation e) version)
      Record g -> do
        validate p e g
        unless (runtime==generation e) (Left "recheck_required")
        pure (Sent target stage runtime version)

-- Rebuild every decision using its original cut, then evaluate the current
-- authority independently. A changed build must not suppress older evidence.
review :: Proposal -> [Event] -> Environment -> Either Text Decision
review p history current=do
  unless (all validName [author p,account p,fingerprint p,generation current]
          && demand p<=maxApproved p) (Left "invalid_scope")
  let initial=Decision p (current {now=0}) 1 Proposed
  Decision _ lastCut n stage <- foldlM advance initial history
  when (now current<now lastCut) (Left "invalid_clock")
  pure (Decision p current n stage)
