{-# LANGUAGE OverloadedStrings #-}
-- | Revisions of a recording adapter. Times and delay budgets are integral
-- microseconds. Unknown products/revisions cannot be used for execution.
module Qmtl.Execution.Venue
  ( Rules, rules, venue, revision, Style(..), Acceptance, accepted, afterFill, receiptStyle
  , activeAt, cancellableAt, effectiveWhilePending, amendment
  , Budget(..), internalBudget
  ) where

import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Strategy.Definition (validName)

data Amendment = Total | Leaves | Unsupported deriving (Eq,Show)
data Rules = RecordingSpot !Text !Amendment deriving (Eq,Show)
data Style = Ordinary | PostOnly deriving (Eq,Show)
data Acceptance = Receipt !Rules !Integer !Style | AlreadyEffective !Style deriving (Eq,Show)

-- A confirmed fill establishes effectiveness without inventing a receipt time.
afterFill :: Style -> Acceptance
afterFill = AlreadyEffective

receiptStyle :: Acceptance -> Style
receiptStyle (Receipt _ _ style) = style
receiptStyle (AlreadyEffective style) = style

rules :: Text -> Text -> Text -> Natural -> Either Text Rules
rules name productName api rev
  | validName name && productName == "spot" =
      case (api,rev) of
        ("recording",1) -> Right (RecordingSpot name Total)
        ("recording",2) -> Right (RecordingSpot name Leaves)
        ("recording_new_cancel",1) -> Right (RecordingSpot name Unsupported)
        _ -> Left "unsupported_rule"
  | otherwise = Left "unsupported_rule"

venue :: Rules -> Text
venue (RecordingSpot name _) = name

revision :: Rules -> Natural
revision (RecordingSpot _ Total) = 1
revision (RecordingSpot _ Leaves) = 2
revision (RecordingSpot _ Unsupported) = 1

accepted :: Rules -> Integer -> Style -> Either Text Acceptance
accepted r now style
  | now < 0 = Left "invalid_time"
  | otherwise = Right (Receipt r now style)

activeAt :: Acceptance -> Integer -> Bool
activeAt (AlreadyEffective _) _ = True
activeAt (Receipt _ start style) now = now >= start + delay
  where delay = case style of Ordinary -> 20; PostOnly -> 0

cancellableAt :: Acceptance -> Integer -> Bool
cancellableAt (AlreadyEffective _) _ = True
cancellableAt (Receipt _ start _) now = now >= start+10

effectiveWhilePending :: Acceptance -> Integer -> Bool
effectiveWhilePending = activeAt

-- A price-only amendment never releases quantity. The venue-specific value
-- must be rebuilt at the last consistent fill cut.
amendment :: Rules -> Natural -> Natural -> Either Text Natural
amendment (RecordingSpot _ convention) executed remaining
  | remaining == 0 = Left "pending_order"
  | otherwise = case convention of
      Total -> Right (executed + remaining)
      Leaves -> Right remaining
      Unsupported -> Left "unsupported_amendment"

data Budget = Unmeasured | Infeasible | Internal !Natural deriving (Eq,Show)

internalBudget :: Natural -> Natural -> Maybe Natural -> Budget
internalBudget _ _ Nothing = Unmeasured
internalBudget remaining margin (Just external)
  | external + margin >= remaining = Infeasible
  | otherwise = Internal (remaining - external - margin)
