{-# LANGUAGE OverloadedStrings #-}
-- | A delayed feature is an external observation. Availability and local
-- application are distinct even for the same timestamp.
module Qmtl.Placement.Feature
  ( Update, update, Availability(..), readAt, revision
  ) where

import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Strategy.Definition (validName,bounded)

data Update = Update !Text !Natural !Integer !Integer !(Integer,Natural) !Integer !Integer
  deriving (Eq,Show)

update :: Text -> Natural -> Integer -> Integer -> (Integer,Natural) -> Integer -> Integer
       -> Either Text Update
update name v reference known applied expiry value
  | not (validName name) || v==0 || snd applied==0 = Left "invalid_lineage"
  | reference>known || known>fst applied || expiry<=reference = Left "invalid_time"
  | otherwise = Update name v reference known applied expiry <$> bounded value

revision :: Update -> Natural
revision (Update _ n _ _ _ _ _) = n

data Availability = Observed !Natural !Integer | Fallback !Integer | Missing
  deriving (Eq,Show)

-- A late higher revision is ineligible until applied. Once it is visible,
-- expiry must not silently revive an older version.
readAt :: Text -> (Integer,Natural) -> Maybe Integer -> [Update] -> Either Text Availability
readAt name cut replacement events = do
  newest <- foldl' step (Right Nothing) events
  case newest of
    Just (Update _ n _ _ _ expiry value) | fst cut<expiry -> pure (Observed n value)
    _ -> maybe (pure Missing) (fmap Fallback . bounded) replacement
  where
    step previous item@(Update source _ _ _ at _ _)
      | source/=name || at>cut = previous
      | otherwise = do
          lastKnown <- previous
          case lastKnown of
            Just prior
              | revision item<revision prior -> previous
              | revision item==revision prior && item/=prior -> Left "conflict"
            _ -> pure (Just item)
