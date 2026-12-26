{-# LANGUAGE OverloadedStrings #-}
module Allocation (tests) where

import Control.Monad (forM,forM_,replicateM,unless)
import Data.List (sort)
import qualified Data.Map.Strict as M
import Data.Ratio ((%))
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)
import Qmtl.Portfolio.Allocation
import Support

-- Straight enumeration with exact rationals. This test deliberately has no
-- integer-grid search, and does not use the production prefix evaluator.
sequenceOf :: [(Text,Natural)] -> [Text]
sequenceOf requests =
  [s | (_,_,s)<-sort [((2*j-1) % (2*q),tie,name)
                    | (tie,(name,q))<-zip [1::Int ..] requests,j<-[1..q]]]

counts :: [(Text,Natural)] -> [Text] -> M.Map Text Natural
counts requests assigned = M.fromListWith (+) ([(s,0) | (s,n)<-requests,n>0]++[(s,1) | s<-assigned])

full :: [(Text,Natural)] -> IO (Int,Int)
full requests = do
  first <- must (allocate 1 requests)
  let reference=sequenceOf requests
      n=length reference
      direct i=counts requests (take i reference)
      go cursor i = do
        nested <- forM [i+1..n] $ \j -> do
          (next,_) <- must (advance (fromIntegral (j-i)) cursor)
          unless (attribution next==direct j && consumed next==fromIntegral j)
            (fail ("split mismatch at "++show (requests,i,j)))
          (1+) <$> go next j
        pure (sum nested)
  sizes <- forM [0..n-1] $ \i -> do
    prior <- if i==0 then pure first else fst <$> must (advance (fromIntegral i) first)
    forM_ [i+1..n] $ \j -> do
      let lots=fromIntegral (j-i)
      (next,delta) <- must (advance lots prior)
      expect "independent rank order" (direct j) (attribution next)
      expect "notice conservation" lots (sum delta)
      expect "monotone prefix" (direct j) (M.unionWith (+) (direct i) delta)
      expect "cap" (M.fromList requests) (M.unionWith (+) (attribution next) (reservations next))
    pure (n-i)
  splits <- go first 0
  pure (sum sizes,splits)

tests :: IO ()
tests = do
  (input,expected) <- fixture "joint_order"
  forM_ [("orders","slots"),("counterexample","counterexample_slots")] $ \(key,target) -> do
    orders <- field input key
    field expected target >>= expect "independent slot order" (T.concat (sequenceOf orders))
    _ <- full orders
    pure ()
  let vectors=[zip ["A","B","C","D"] qs | k<-[1..4],qs<-replicateM k [1..4]]
  totals <- mapM full vectors
  expect "enumerated bounds" (340,17160,837590)
    (length totals,sum (map fst totals),sum (map snd totals))
  -- No conversion to floating point, or expansion of 2^61 individual lots.
  let m=2^(60::Int)
  huge <- must (allocate 1 [("Z",m),("A",m),("zero",0)])
  (near,_) <- must (advance (2*m-1) huge)
  expect "exact tie" (M.fromList [("Z",m),("A",m-1)]) (attribution near)
  expect "overflow preserved" (Left "unallocated") (advance 2 near)
  initial <- must (allocate 1 [("Z",7),("A",4),("K",2)])
  (prefix,_) <- must (advance 4 initial)
  trimmed <- must (release ["A"] prefix)
  let remain=filter (/="A") (drop 4 (sequenceOf [("Z",7),("A",4),("K",2)]))
  forM_ [1..length remain] $ \i -> do
    (_,assigned) <- must (advance (fromIntegral i) trimmed)
    expect "revoke only suffix" (counts [("A",4),("Z",7),("K",2)] (take i remain)) assigned
  expect "duplicate owner" (Left "invalid_scope") (allocate 1 [("A",1),("A",1)])
  expect "wrong policy" (Left "unsupported_rule") (allocate 2 [("A",1)])
