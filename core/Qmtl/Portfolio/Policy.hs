{-# LANGUAGE OverloadedStrings #-}
-- | A two-strategy example policy. It produces targets, never a reservation.
-- Comparing ratios by cross multiplication also fixes the tie rule.
module Qmtl.Portfolio.Policy
  ( Observation(..), Limits(..), Request(..), Proposal(..), targets
  ) where

import Control.Monad (unless,when)
import Data.List (sortBy)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Strategy.Definition (validName)

data Observation = Observation
  { cut :: !Natural, window :: !(Natural,Natural), observed :: !Natural, ttl :: !Natural
  , revision :: !Natural, policy :: !Natural
  } deriving (Eq,Show)
data Limits = Limits
  { desk :: !Natural, outside :: !Natural, liquid :: !Natural, unitCost :: !Natural
  , costPerChange :: !Natural, risk :: !Natural, factorCap :: !Natural
  , correlation :: !Integer, threshold :: !Natural
  } deriving (Eq,Show)
data Request = Request
  { name :: !Text, factor :: !Text, desired :: !Integer, performance :: !Integer
  , volatility :: !Natural, holding :: !Natural, reserved :: !Natural
  } deriving (Eq,Show)
data Proposal = Proposal
  { requested :: !(M.Map Text Integer), priority :: ![Text], excess :: !(M.Map Text Natural)
  , reduce :: ![Text], cost :: !Natural, headroom :: !Natural
  } deriving (Eq,Show)

priorityOrder :: Request -> Request -> Ordering
priorityOrder x y =
  compare (performance y*toInteger (volatility x)) (performance x*toInteger (volatility y))
    <> compare (name x) (name y)

monus :: Natural -> Natural -> Natural
monus x y = x-min x y

targets :: Observation -> Limits -> [Request] -> Either Text Proposal
targets sample limits requests = do
  let (start,end)=window sample
      valid r=validName (name r) && validName (factor r) && name r `notElem` ["unassigned","common"]
      ceilingFor r
        | performance r<=0 = 0
        | otherwise = fromInteger (abs (desired r)) `min` (risk limits `div` volatility r)
      used r=holding r+reserved r
      spendable=monus (desk limits) (outside limits)
  unless (revision sample>0 && policy sample==1 && threshold limits==7500)
    (Left "incompatible_schema")
  unless (all valid requests) (Left "invalid_scope")
  when (start>=end || abs (correlation limits)>10000 || unitCost limits==0 ||
        any ((==0) . volatility) requests) (Left "invalid_input")
  when (observed sample>cut sample || end>observed sample) (Left "future_input")
  when (cut sample-observed sample>ttl sample) (Left "stale_input")
  shared <- case requests of
    [a,b] | name a/=name b ->
      pure (factor a==factor b && signum (desired a)==signum (desired b)
            && correlation limits>=toInteger (threshold limits))
    _ -> Left "invalid_scope"
  let ordered=sortBy priorityOrder requests
      available=if shared then min spendable (factorCap limits) else spendable
      choose (remaining,cash,amounts) r =
        let buying=desired r>=0
            resources=if buying then cash `div` unitCost limits else monus (holding r) (reserved r)
            q=minimum [remaining,resources,ceilingFor r]
            nextCash=if buying then cash-q*unitCost limits else cash
        in (remaining-q,nextCash,M.insert (name r) (signum (desired r)*toInteger q) amounts)
      (_,_,assigned)=foldl' choose (available,liquid limits,M.empty) ordered
      goal r=M.findWithDefault 0 (name r) assigned
      over r=monus (used r) (fromInteger (max 0 (goal r)))
      fee r=costPerChange limits*fromInteger (abs (goal r-toInteger (used r)))
      overBy=M.fromList [(name r,over r) | r<-requests]
      reductions=[name r | r<-reverse ordered,over r>0]
      -- Lowering a target does not free outstanding risk. Reductions are
      -- applied before the returned headroom can be reconsidered.
      free=monus available (sum (map used requests))
  pure (Proposal assigned (map name ordered) overBy reductions (sum (map fee requests)) free)
