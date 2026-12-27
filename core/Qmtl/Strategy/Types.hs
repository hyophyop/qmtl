{-# LANGUAGE OverloadedStrings #-}
-- | Units, triggers and refusals shared by the two checked declaration formats.
module Qmtl.Strategy.Types
  ( Port, Refusal(..), Trigger(..), Lifetime(..), validName, bounded ) where

import Data.Char (isAsciiLower, isAsciiUpper, isDigit)
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)

type Port = (Text, Text, Text)
data Refusal = Refusal !Text !Text deriving (Eq, Show)

data Lifetime = UntilNextQuote | Expiring !Natural deriving (Eq, Show)
data Trigger = OnBar | OnQuote | OnFill | OnTimer deriving (Eq, Ord, Show)
validName :: Text -> Bool
validName name = not (T.null name) && T.length name <= 80 && T.all allowed name
  where
    allowed c = isAsciiLower c || isAsciiUpper c || isDigit c || c == '_' || c == '-'

bounded :: Integer -> Either Text Integer
bounded n
  | n < -9223372036854775808 || n > 9223372036854775807 = Left "overflow"
  | otherwise = Right n
