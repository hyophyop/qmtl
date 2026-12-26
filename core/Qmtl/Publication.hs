{-# LANGUAGE OverloadedStrings #-}
-- | A write must be a prefix extension of the same immutable source, under
-- the active producer generation. Every offered batch is decided atomically.
module Qmtl.Publication
  ( Generation, generation, serial, transfer, Append(..), decideAppend
  ) where

import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Stream

newtype Generation = Generation Natural deriving (Eq, Show)

serial :: Generation -> Natural
serial (Generation n) = n

generation :: Natural -> Either Text Generation
generation n
  | n >= 1 && n <= 9223372036854775807 = Right (Generation n)
  | otherwise = Left "invalid_generation"

transfer :: Generation -> Generation -> Either Text Generation
transfer active offered
  | active /= offered = Left "ownership_lost"
  | otherwise = generation (serial active + 1)

data Append = Duplicate | Extend !Quote ![Quote] deriving (Eq, Show)

decideAppend :: Generation -> Generation -> Source -> [Quote] -> [Quote] -> Either Text Append
decideAppend active offered src recorded batch
  | active /= offered = Left "ownership_lost"
  | null batch = Left "invalid_quote"
  | otherwise = do
      (committed, _, duplicates) <- advance (begin src 0) recorded
      if not (null duplicates) || history committed /= recorded
        then Left "invalid_checkpoint"
        else do
          (_, added, _) <- advance committed batch
          case added of
            [] -> Right Duplicate
            new:rest -> Right (Extend new rest)
  where
    advance c rows = case replay c rows of
      Right result -> Right result
      Left (Conflict _) -> Left "conflict"
      Left (BufferLimit _) -> Left "gap"
      Left WrongSession -> Left "wrong_session"
      Left _ -> Left "invalid_checkpoint"
