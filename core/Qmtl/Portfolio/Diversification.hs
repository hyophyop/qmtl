{-# LANGUAGE OverloadedStrings #-}
-- | Read-only selection, estimation and capital targets. No grant, order
-- or realized return can be constructed by this module.
module Qmtl.Portfolio.Diversification
  ( Period(..), History(..), Constraints(..), Evidence(..), Sample, sample
  , evidence, boundary, previous, budget, evaluate, Outcome(..), Target(..)
  , Metrics(..), validOpening, scaled
  ) where

import Control.Monad (unless,when)
import Data.List (nub,sortOn)
import Data.Ord (Down(..))
import Data.Ratio ((%))
import qualified Data.Set as Set
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Portfolio.Limit as L
import Qmtl.Portfolio.Quadratic
import Qmtl.Strategy.Definition (validName)

-- Start, end, first available time, gross cents and costs in cents.
data Period = Period !Natural !Natural !Natural !Integer !Natural deriving (Eq,Show)
data History = History !Text !Text !Text !Natural ![Period] deriving (Eq,Show)
data Constraints = Constraints
  { caps :: ![Natural], groups :: ![([Text],Natural)]
  , allowedTurnover :: !Natural, riskBps :: !Natural
  } deriving (Eq,Show)
data Evidence = Evidence
  { window :: !(Natural,Natural), ttl :: !Natural
  , constraints :: !Constraints, series :: ![History]
  } deriving (Eq,Show)
data Sample = Sample
  { boundary :: !L.Binding, previous :: ![Natural], evidence :: !Evidence
  } deriving (Eq,Show)

budget :: Sample -> Natural
budget = sum . previous

validOpening :: L.Binding -> [Natural] -> Natural -> Bool
validOpening binding initial amount =
  L.policy binding==2 && L.source binding>0 && n>=2 && n<=16
    && all (\k -> validName k && k `notElem` ["unassigned","common"]) names
    && nub names==names && length initial==n && amount>0 && sum initial==amount
  where
    names = L.members binding
    n = length names

-- Bind strategy order to the limits before doing any vector arithmetic.
sample :: L.Binding -> [Natural] -> Evidence -> Either Text Sample
sample binding initial inputs = do
  let rules = constraints inputs
      names = L.members binding
      validGroup (keys,_) = not (null keys) && length keys<=length names && nub keys==keys && all (`elem` names) keys
  unless (validOpening binding initial (sum initial)) (Left "incompatible_schema")
  when (length (groups rules)>64 || length (series inputs)>16
        || any (\(History _ _ _ _ rows) -> length rows>256) (series inputs)) (Left "buffer_limit")
  unless (length (caps rules)==length names && all validGroup (groups rules)) (Left "invalid_scope")
  pure (Sample binding initial inputs)

-- Selection precedes estimation. A held selection cannot shrink its
-- universe, extend the clock or manufacture a zero observation.
select :: Sample -> Either Text [Vector]
select input = do
  let spec = evidence input
      (start,end) = window spec
      cut = L.asOf (boundary input)
      members = L.members (boundary input)
      tapes = series spec
      ids = [who | History who _ _ _ _ <- tapes]
  unless (length tapes==length members) (Left "missing_input")
  unless (ids==members) (Left "invalid_scope")
  when (end>cut) (Left "future_input")
  when (cut-end>ttl spec) (Left "stale_input")
  (base,n) <- case tapes of
    History _ _ _ amount rows:_ -> pure (amount,length rows)
    [] -> Left "missing_input"
  when (n<=length members) (Left "insufficient_history")
  unless (base>0) (Left "incompatible_schema")
  unless (start<end && (end-start) `mod` fromIntegral n==0) (Left "unaligned_period")
  let step = (end-start) `div` fromIntegral n
      period offset (Period lo hi observed gross fee) = do
        when (observed>cut || hi>cut) (Left "future_input")
        unless (lo==offset && hi==lo+step && observed>=hi) (Left "unaligned_period")
        pure ((gross-toInteger fee)*10000 % toInteger base)
      returns (History _ source unit amount rows) = do
        unless (source=="recording") (Left "wrong_domain")
        unless (amount==base && unit=="USD") (Left "incompatible_schema")
        unless (length rows==n) (Left "missing_input")
        values <- sequence (zipWith period [start,start+step..] rows)
        unless (sum values>0) (Left "ineligible")
        pure values
  mapM returns tapes

-- sample@1. Every column has the same nonempty window by construction.
estimate :: [Vector] -> Either Text (Matrix,Vector)
estimate [] = Left "missing_input"
estimate columns@(first:_) = do
  let n = fromIntegral (length first)
      centered xs = map (subtract (sum xs/n)) xs
      residuals = map centered columns
      cov a b = dot a b / (n-1)
      sigma = [root (cov col col) | col<-residuals]
  when (any (<=0) sigma) (Left "zero_volatility")
  pure ([[cov a b | b<-residuals] | a<-residuals],sigma)

data Metrics = Metrics
  { ratio :: !Rational, variance :: !Rational, risk :: !Rational
  , concentration :: !Rational
  } deriving (Eq,Show)
data Target = Target
  { continuous :: !Vector, optimum :: !Metrics
  , limits :: ![Natural], weights :: !Vector, installedEstimate :: !Metrics
  , turnover :: !Natural
  } deriving (Eq,Show)
data Outcome = Hold !Text | Proposed !Target deriving (Eq,Show)

measure :: Matrix -> Vector -> Vector -> Either Text Metrics
measure cov sigma w = do
  let squared = dot w (productWith cov w)
      volatility = root squared
      numerator = dot sigma w
  unless (volatility>0) (Left "unstable_covariance")
  pure (Metrics (root (numerator*numerator/squared)) squared volatility (dot w w))

-- All planes are homogeneous in y. For example, a group cap of b units
-- becomes (1_group - b/budget).y <= 0 after normalization.
planes :: Sample -> Matrix
planes input =
  let owners = L.members (boundary input)
      rules = constraints (evidence input)
      limit keys cap =
        [ (if k `elem` keys then 1 else 0) - toInteger cap % toInteger (budget input) | k<-owners ]
  in zipWith (\k -> limit [k]) owners (caps rules) ++ map (uncurry limit) (groups rules)

apportion :: Sample -> Vector -> [Natural]
apportion input w = zipWith extra names whole
  where
    names = L.members (boundary input)
    quotas = map (*fromIntegral (budget input)) w
    whole = map floor quotas
    order = sortOn (\(k,r) -> (Down r,k)) (zip names (zipWith (\x n -> x-fromIntegral n) quotas whole))
    raised = Set.fromList (map fst (take (fromIntegral (budget input-sum whole)) order))
    extra k n = if Set.member k raised then n+1 else n

-- mdp@1 only consumes risk and constraints. Net means cannot influence it.
optimize :: Sample -> (Matrix,Vector) -> Either Text Target
optimize input (cov,sigma) = do
  let rules = constraints (evidence input)
      constraints' = planes input
      portions = map (\n -> toInteger n % toInteger (budget input))
      prior = portions (previous input)
      allowance = toInteger (allowedTurnover rules) % toInteger (budget input)
      ceilingRisk = fromIntegral (riskBps rules)^(2::Int)
  w <- maximize cov sigma constraints' allowance prior
  initial <- measure cov sigma w
  let assigned = apportion input w
      rounded = portions assigned
      moved = sum (zipWith (\a b -> a-min a b) assigned (previous input))
  unless (sum assigned==budget input && feasible constraints' allowance prior rounded)
    (Left "rounding_violation")
  final <- measure cov sigma rounded
  when (max (variance initial) (variance final)>ceilingRisk) (Left "risk_budget")
  pure (Target w initial assigned rounded final moved)

evaluate :: Sample -> Outcome
evaluate input = either Hold Proposed (select input >>= estimate >>= optimize input)
