{-# LANGUAGE BangPatterns, OverloadedStrings #-}
-- | A transported pure result is tied to the exact inputs used to produce
-- it. Only this module can construct the result. No inventory enters a key.
module Qmtl.Strategy.Features
  ( Values, local, provide, spreadFor, widthFor, Counts(..), emptyCounts
  ) where

import Control.Monad (unless)
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Plan (Ports,difference)
import Qmtl.Strategy.Definition (bounded)
import Qmtl.Strategy.Input (Window,widthAt)
import Qmtl.Stream (Quote)

data Values = Values !(Maybe FrozenSpread) !(Maybe FrozenWidth) deriving (Eq,Show)
data FrozenSpread = Spread !Ports !Quote !Integer deriving (Eq,Show)
data FrozenWidth = Width !Integer !Window !(Either Integer Integer) deriving (Eq,Show)

data Counts = Counts { spreads :: !Natural, ranges :: !Natural } deriving (Eq,Show)

instance Semigroup Counts where
  Counts a b <> Counts x y = Counts (a+x) (b+y)

emptyCounts :: Counts
emptyCounts = Counts 0 0

instance Monoid Counts where
  mempty = emptyCounts

local :: Values
local = Values Nothing Nothing

-- Called exactly once per matched pair by the supplier. A cached range is
-- already in both private states. A cache miss never borrows another cut.
provide :: Maybe (Ports,Quote) -> Maybe (Integer,Window) -> Either Text (Values,Counts)
provide q window = do
  price <- traverse (\(ports,x) -> Spread ports x <$> bounded (difference ports x)) q
  let width = case window of
        Nothing -> Nothing
        Just (t,bars) -> let !value = widthAt t bars in Just (Width t bars value)
      count a = maybe 0 (const 1) a
  pure (Values price width,Counts (count price) (count width))

spreadFor :: Values -> Ports -> Quote -> Either Text (Integer,Counts)
spreadFor (Values source _) ports q = case source of
  Nothing -> do
    n <- bounded (difference ports q)
    pure (n,Counts 1 0)
  Just (Spread key value n) -> do
    unless (ports==key && q==value) (Left "different_lineage")
    pure (n,mempty)

widthFor :: Values -> Integer -> Window -> Either Text (Either Integer Integer,Counts)
widthFor (Values _ result) at bars = case result of
  Nothing -> let !value = widthAt at bars in Right (value,Counts 0 1)
  Just (Width t inputs value) -> do
    unless (at==t && bars==inputs) (Left "different_lineage")
    pure (value,mempty)
