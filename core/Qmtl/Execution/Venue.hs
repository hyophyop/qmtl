{-# LANGUAGE OverloadedStrings #-}
-- | Revisions of a recording adapter. Times and delay budgets are integral
-- microseconds. Unknown products/revisions cannot be used for execution.
module Qmtl.Execution.Venue
  ( Rules, rules, venue, revision, Style(..), Acceptance, accepted
  , activeAt, cancellableAt, effectiveWhilePending, amendment
  , Budget(..), internalBudget
  ) where

import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Strategy.Definition (validName)

data Quantity = Total | Leaves deriving (Eq,Show)
data Rules = RecordingSpot !Text !Quantity deriving (Eq,Show)
data Style = Ordinary | PostOnly deriving (Eq,Show)
data Acceptance = Receipt !Rules !Integer !Style deriving (Eq,Show)

rules :: Text -> Text -> Text -> Natural -> Either Text Rules
rules name productName api rev
  | validName name && productName == "spot" && api == "recording" =
      case rev of
        1 -> Right (RecordingSpot name Total)
        2 -> Right (RecordingSpot name Leaves)
        _ -> Left "unsupported_rule"
  | otherwise = Left "unsupported_rule"

venue :: Rules -> Text
venue (RecordingSpot name _) = name

revision :: Rules -> Natural
revision (RecordingSpot _ Total) = 1
revision (RecordingSpot _ Leaves) = 2

accepted :: Rules -> Integer -> Style -> Either Text Acceptance
accepted r now style
  | now < 0 = Left "invalid_time"
  | otherwise = Right (Receipt r now style)

activeAt :: Acceptance -> Integer -> Bool
activeAt (Receipt _ start style) now = now >= start + delay
  where delay = case style of Ordinary -> 20; PostOnly -> 0

cancellableAt :: Acceptance -> Integer -> Bool
cancellableAt (Receipt _ start _) now = now >= start+10

effectiveWhilePending :: Acceptance -> Integer -> Bool
effectiveWhilePending = activeAt

-- A price-only amendment never releases quantity. The venue-specific value
-- must be rebuilt at the last consistent fill cut.
amendment :: Rules -> Natural -> Natural -> Either Text Natural
amendment (RecordingSpot _ convention) executed remaining
  | remaining == 0 = Left "pending_order"
  | otherwise = Right $ case convention of
      Total -> executed + remaining
      Leaves -> remaining

data Budget = Unmeasured | Infeasible | Internal !Natural deriving (Eq,Show)

internalBudget :: Natural -> Natural -> Maybe Natural -> Budget
internalBudget _ _ Nothing = Unmeasured
internalBudget remaining margin (Just external)
  | external + margin >= remaining = Infeasible
  | otherwise = Internal (remaining - external - margin)
