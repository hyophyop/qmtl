{-# LANGUAGE RankNTypes, RoleAnnotations #-}
-- | SEM-CAUSAL-STREAM. Only a pure, versioned result may arrive after a cut.
-- An independent input must have been applied before the cut was taken.
module Qmtl.Observation
  ( Cut, Derived, withCut, local, shared, decision, available, Check (..)
  , Lineage (..), Frozen (..), Decision (..), sendCheck, SendGate (..)
  ) where

import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)
import Qmtl.Stream (Quote, atMicros, number, spread)

data Lineage = Lineage { build :: !Text, port :: !Text, revision :: !Natural }
  deriving (Eq, Show)
data Frozen = Frozen
  { market :: !Quote, appliedAt :: !Integer, frozenAt :: !Integer
  , lineage :: !Lineage, budget :: !Natural } deriving (Eq, Show)

type role Cut nominal
newtype Cut c = Cut Frozen
type role Derived nominal
data Derived c = Derived !Integer !Integer

data Check = InvalidCut | ImpossibleClock | RejectedLineage | InvalidResult
           | DeadlineExceeded | Unavailable deriving (Eq, Show)

data Decision = Decision
  { sourceSeq :: !Natural, spreadTicks :: !Integer, finishedAt :: !Integer }
  deriving (Eq, Show)

withCut :: Frozen -> (forall c. Cut c -> Either Check a) -> Either Check a
withCut f k
  | atMicros (market f) > appliedAt f || appliedAt f > frozenAt f = Left InvalidCut
  | any (T.null . T.strip) [build l, port l] || revision l == 0 = Left InvalidCut
  | otherwise = k (Cut f)
  where l = lineage f

available :: Cut c -> Integer -> Bool
available (Cut f) appliedTime = appliedTime <= frozenAt f

local :: Cut c -> Integer -> Either Check (Derived c)
local (Cut f) done
  | done < frozenAt f = Left ImpossibleClock
  | otherwise = Right (Derived (spread (market f)) done)

-- A full quote is the content witness here, including source, session, version,
-- sizes and timestamp. A number alone cannot authenticate an external value.
shared :: Cut c -> Quote -> Lineage -> Integer -> Integer -> Integer -> Either Check (Derived c)
shared (Cut f) input key ticks computed delivered
  | input /= market f || key /= lineage f = Left RejectedLineage
  | ticks /= spread input = Left InvalidResult
  | computed < appliedAt f || delivered < computed = Left ImpossibleClock
  -- Producers can run ahead of this consumer. A completed result does not
  -- let the consumer decide before freezing its own input.
  | otherwise = Right (Derived ticks (max (frozenAt f) delivered))

decision :: Cut c -> Derived c -> Integer -> Either Check Decision
decision (Cut f) (Derived s ready) done
  | max ready done > appliedAt f + toInteger (budget f) = Left DeadlineExceeded
  | done < ready = Left ImpossibleClock
  | otherwise = Right (Decision (number (market f)) s done)

-- This gate is necessary but insufficient for dispatch. Only the account
-- executor can consume a reservation or authorize an external effect.
data SendGate = Current | RevocationApplied | PriceInvalidated | PendingRequired
  deriving (Eq, Show)

sendCheck :: SendGate -> Either SendGate ()
sendCheck Current = Right ()
sendCheck reason = Left reason
