{-# LANGUAGE OverloadedStrings #-}
-- | D5. This module has no clock, credential store or transport. The final
-- check reads one explicit cut in the executor's ordered event stream.
module Qmtl.Execution.Authority
  ( Scope, scope, coordinates, Activity(..), Coverage(..), Guard(..)
  , Evidence(..), Permit(..), Effect(..), authorize, revocation
  ) where

import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Strategy.Definition (validName)

data Scope = Scope !Text !Text !Text !Text deriving (Eq,Ord,Show)

scope :: Text -> Text -> Text -> Text -> Either Text Scope
scope world strategy account market
  | all validName [world,strategy,account,market] = Right (Scope world strategy account market)
  | otherwise = Left "invalid_scope"

coordinates :: Scope -> (Text,Text,Text,Text)
coordinates (Scope w s a m) = (w,s,a,m)

data Activity = Exposure | Reduction !Text | Inquiry | Reconciliation deriving (Eq,Ord,Show)
data Coverage = Process | Host deriving (Eq,Ord,Show)
data Guard = Unproven | Bounded !Natural !Natural deriving (Eq,Show)
-- Bounded maximum tolerated gap, worst-case clock error, in the same unit
-- as this permit. The second is subtracted from usable validity at dispatch.
data Permit = Permit
  { holder :: !Scope, purpose :: !Activity, epoch :: !Natural, expires :: !Integer
  , propagation :: !Guard, revokedAt :: !(Maybe Integer), installedAt :: !(Maybe Integer)
  } deriving (Eq,Show)
data Evidence = Evidence
  { checkAt :: !Integer, deadline :: !Integer, currentEpoch :: !Natural
  , continuous :: !Bool, quoteFresh :: !Bool, channelReady :: !Bool
  , recordReady :: !(Maybe Coverage), requiredRecovery :: !Coverage
  , priorApplied :: !Bool
  } deriving (Eq,Show)
data Effect = Pass | Block !Text | Hold !Text deriving (Eq,Show)

revocation :: Guard -> Maybe Integer -> Maybe Integer -> Integer -> Integer -> Effect
revocation guard committed seen expiry now
  | Just t <- seen, t <= now = Block "revoked"
  | now >= expiry = Block "expired"
  | Just t <- seen, Just c <- committed, t<c = Hold "invalid_clock"
  | otherwise = case guard of
      Unproven -> Hold "unbounded_revocation"
      Bounded tolerance skew
        | now + toInteger skew >= expiry -> Block "expired"
        | Just c <- committed, c<=now,
          min expiry (maybe expiry id seen) + toInteger skew - c > toInteger tolerance
          -> Hold "unbounded_revocation"
        | maybe True (>now) committed,
          expiry + toInteger skew - now > toInteger tolerance -> Hold "unbounded_revocation"
        | otherwise -> Pass

authorize :: Scope -> Activity -> Permit -> Evidence -> Effect
authorize owner action grant check
  | owner /= holder grant || purpose grant /= action = Block "wrong_scope"
  | epoch grant == 0 || epoch grant /= currentEpoch check = Block "ownership_lost"
  | not (priorApplied check) = Hold "pending_input"
  | checkAt check > deadline check = Block "deadline_exceeded"
  | not (channelReady check) = Hold "channel_unavailable"
  | otherwise = case action of
      Exposure
        | not (continuous check) -> Hold "gap"
        | not (quoteFresh check) -> Block "stale_quote"
        | otherwise -> writeGuard
      Reduction _ -> writeGuard
      Inquiry -> gate
      Reconciliation -> gate
  where
    gate = revocation (propagation grant) (revokedAt grant) (installedAt grant)
                       (expires grant) (checkAt check)
    writeGuard
      | recordReady check < Just (requiredRecovery check) = Hold "recovery_required"
      | otherwise = gate
