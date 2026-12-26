-- | TIME-OBSERVATION. Calendar construction, symbol and revision selection
-- precede this boundary. A row describes evidence *at* the cut, never a global
-- "final" flag taken from the end of a replay.
module Qmtl.Bar
  ( Policy (..), Calendar, schedule, continuous, Evidence (..), Failure (..)
  , Selection (..), select, failureName
  ) where

import qualified Data.Map.Strict as Map
import qualified Data.Set as Set
import Numeric.Natural (Natural)
import Qmtl.Bar.Eligibility (eligible, latest)

data Policy = RequiredClose | AllowPrevious !Natural deriving (Eq, Show)

-- A trading calendar may omit entire periods. There is no nearest-bucket
-- substitution across a closure.
newtype Calendar = Calendar (Set.Set Integer) deriving (Eq, Show)

schedule :: [Integer] -> Calendar
schedule = Calendar . Set.fromList

-- Calendar for a continuous market with epoch-aligned bars. Only materialize
-- candidate closes plus the required one, including when it has not arrived.
continuous :: Integer -> Integer -> [Integer] -> Either String Calendar
continuous period now ends
  | period <= 0 = Left "invalid_period"
  | otherwise = Right (schedule (floorToPeriod now : filter aligned ends))
  where
    floorToPeriod t = t - t `mod` period
    aligned t = floorToPeriod t == t

data Evidence = Evidence
  { closedAt :: !Integer
  , receivedAt :: !(Maybe Integer)
  , isApplied :: !Bool
  , isFinal :: !Bool
  } deriving (Eq, Show)

data Failure = NoClose | NotReceived | MissingReceipt | NotApplied | NotFinal
             | Expired | ConflictingVersion | InvalidReceipt
  deriving (Eq, Show)

failureName :: Failure -> String
failureName reason = case reason of
  NoClose -> "no_close"
  NotReceived -> "not_received"
  MissingReceipt -> "missing_receipt"
  NotApplied -> "not_applied"
  NotFinal -> "not_final"
  Expired -> "expired"
  ConflictingVersion -> "conflicting_version"
  InvalidReceipt -> "invalid_receipt"

data Selection = Selection
  { requiredClose :: !(Maybe Integer)
  , inspected :: ![Integer]
  , outcome :: !(Either Failure Integer)
  } deriving (Eq, Show)

-- Restrict the evidence before deduplication. A later delivery, even one
-- contradicting a known row, must never alter an earlier decision or reason.
select :: Policy -> Integer -> Calendar -> [Evidence] -> Selection
select policy now (Calendar calendar) rows = Selection required (Map.keys observed) result
  where
    required = Set.lookupLE now calendar
    observed = Map.fromListWith merge
      [(closedAt row, Right row) | row <- rows, closedAt row <= now,
         Set.member (closedAt row) calendar, maybe True (<= now) (receivedAt row)]
    merge a b = if a == b then a else Left ConflictingVersion
    (exact, age) = case policy of
      RequiredClose -> (True, 0)
      AllowPrevious limit -> (False, toInteger limit)
    result = do
      target <- maybe (Left NoClose) Right required
      candidates <- sequence (if exact then Map.restrictKeys observed (Set.singleton target) else observed)
      let statuses = Map.map (evaluate target) candidates
          valid = [end | (end, Right ()) <- Map.toList statuses]
      case valid of
        x:xs -> Right (foldl' latest x xs)
        [] | Left Expired `elem` statuses -> Left Expired
           | otherwise -> Left (case Map.lookup target statuses of
               Just (Left reason) -> reason
               _ -> NotReceived)
    evaluate target (Evidence end receipt applied final) = do
      r <- maybe (Left MissingReceipt) Right receipt
      if r < end then Left InvalidReceipt
      else if eligible now target exact age end r applied final then Right ()
      else if not applied then Left NotApplied
      else if not final then Left NotFinal
      else Left Expired
