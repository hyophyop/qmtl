{-# LANGUAGE OverloadedStrings #-}
-- | An isolated comparison within one recording. One compiled program and
-- one immutable input feed fix the executable and observation identity.
module Qmtl.Placement.Pair
  ( Pair, Snapshot(..), launchPair, paired, traces, counts, private
  ) where

import Control.Monad (unless)
import Data.Foldable (foldlM)
import Data.Text (Text)
import Qmtl.Placement.Choice
import Qmtl.Strategy.Definition
import Qmtl.Strategy.Features (Counts)
import Qmtl.Strategy.Input
import Qmtl.Strategy.Replay
import Qmtl.Strategy.State (Evaluation(..),produced,supply)

data Pair = Pair !Bool !Bool !Replay !Replay !Counts deriving (Eq,Show)
data Snapshot = Snapshot ![Frame] ![Frame] deriving (Eq,Show)

launchPair :: Layout -> Evaluation -> Program -> (Config,Config) -> [Candle] -> Either Text Pair
launchPair placement mode p (a,b) bars = do
  unless (cut a==cut b) (Left "different_lineage")
  case decision p of
    Quotes {} -> pure ()
    _ -> Left "unsupported_alignment"
  (prices,history) <- case locations placement of
    [x,y] | Remote `notElem` [x,y] -> pure (x==InProcess,y==InProcess)
    _ -> Left "unqualified"
  left <- launchFor "A" mode p a bars
  right <- launchFor "B" mode p b bars
  pure (Pair prices history left right mempty)

private :: Pair -> (Replay,Replay)
private (Pair _ _ a b _) = (a,b)

counts :: Pair -> (Counts,Counts,Counts)
counts (Pair _ _ a b common) = (produced (view a),produced (view b),common)

paired :: Pair -> Datum -> Either Text (Pair,Snapshot)
paired (Pair price bars a b common) input = do
  (outputs,amount) <- supply price bars input (view a)
  (a',first) <- applyWith outputs a input
  (b',second) <- applyWith outputs b input
  pure (Pair price bars a' b' (common<>amount),Snapshot first second)

traces :: Pair -> [Datum] -> Either Text (Pair,[Frame],[Frame])
traces pair inputs = do
  (final,first,second) <- foldlM advance (pair,[],[]) inputs
  pure (final,reverse first,reverse second)
  where
    advance (before,left,right) e = do
      (after,Snapshot a b) <- paired before e
      pure (after,reverse a++left,reverse b++right)
