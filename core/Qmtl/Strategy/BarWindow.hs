{-# LANGUAGE OverloadedStrings #-}
-- | A D3 window has an explicit limit and a positive length. Evidence
-- distinguishes a rejected anchor from a hole behind a valid anchor.
module Qmtl.Strategy.BarWindow
  ( Query, query, count, maxAgeMs, Anchor(..), Finding(..), Report(..), outcome
  ) where

import Numeric.Natural (Natural)
import Qmtl.Strategy.Types (Refusal(..),bounded)

data Query = Query {count :: !Natural, maxAgeMs :: !Natural} deriving (Eq,Ord,Show)

query :: Integer -> Integer -> Either Refusal Query
query n age
  | n<1 || n>512 = Left (Refusal "invalid_size" "count")
  | age<0 || bounded age /= Right age = Left (Refusal "invalid_size" "max_age_ms")
  | otherwise = Right (Query (fromInteger n) (fromInteger age))

-- End, revision, age at the cut.
data Anchor = Anchor !Integer !Natural !Natural deriving (Eq,Show)
data Finding = NoClose | Expired !Anchor | Gap !Anchor !Integer | Ready !Anchor !Integer
  deriving (Eq,Show)
data Report = Report !Integer !Finding deriving (Eq,Show)

outcome :: Report -> Either Integer Integer
outcome (Report required finding) = case finding of
  NoClose -> Left required
  Expired _ -> Left required
  Gap _ missing -> Left missing
  Ready _ width -> Right width
