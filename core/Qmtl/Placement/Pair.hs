{-# LANGUAGE OverloadedStrings #-}
-- | An isolated comparison within one recording. One compiled program and
-- one immutable input feed fix the executable and observation identity.
module Qmtl.Placement.Pair
  ( Pair, Snapshot(..), launchPair, paired, traces, counts, private
  , Delivery, Second, deliver, stepA, stepB
  ) where

import Control.Monad (unless)
import Data.Foldable (foldlM)
import Data.Text (Text)
import Qmtl.Placement.Choice
import Qmtl.Strategy.Definition
import Qmtl.Strategy.Features (Counts,Values)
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

-- The supply and the two applications share one immutable input. The
-- continuation binds both to that cut even under instrumentation.
data Delivery = Delivery !Pair !Datum !Values
data Second = Second !Pair !Datum !Values

deliver :: Pair -> Datum -> Either Text Delivery
deliver (Pair price bars a b common) input = do
  (outputs,amount) <- supply price bars input (view a)
  pure (Delivery (Pair price bars a b (common<>amount)) input outputs)

stepA :: Delivery -> Either Text (Second,[Frame])
stepA (Delivery (Pair price bars a b common) input outputs) = do
  (next,rows) <- applyWith outputs a input
  pure (Second (Pair price bars next b common) input outputs,rows)

stepB :: Second -> Either Text (Pair,[Frame])
stepB (Second (Pair price bars a b common) input outputs) = do
  (next,rows) <- applyWith outputs b input
  pure (Pair price bars a next common,rows)

paired :: Pair -> Datum -> Either Text (Pair,Snapshot)
paired pair input = do
  (other,a) <- deliver pair input >>= stepA
  (after,b) <- stepB other
  pure (after,Snapshot a b)

traces :: Pair -> [Datum] -> Either Text (Pair,[Frame],[Frame])
traces pair inputs = do
  (final,first,second) <- foldlM advance (pair,[],[]) inputs
  pure (final,reverse first,reverse second)
  where
    advance (before,left,right) e = do
      (after,Snapshot a b) <- paired before e
      pure (after,reverse a++left,reverse b++right)
