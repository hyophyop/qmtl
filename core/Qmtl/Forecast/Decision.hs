{-# LANGUAGE OverloadedStrings #-}
-- | A change in desired exposure is not an order. No execution authority or
-- identifier can be created here. The planner receives one observation cut.
module Qmtl.Forecast.Decision
  ( Direction(..), Side(..), Status(..), Order, order, terms
  , Policy, policy, Standing, outstanding, Request, request, decisionCut
  , Decision, decide, prediction, direction, plan
  ) where

import Control.Monad (unless, when)
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Forecast.Training as T

data Direction = Increase | Decrease | Hold | Flatten deriving (Eq, Show)
data Side = Buy | Sell deriving (Eq, Show)
data Status = Live | Unknown deriving (Eq, Show)

data Order = Limit !Side !Natural !Natural !Natural deriving (Eq, Show)

order :: Side -> Natural -> Natural -> Natural -> Either Text Order
order side lots ticks expiry
  | ticks == 0 || ticks > T.maxInput = Left "invalid_price"
  | lots == 0 || lots > T.maxInput || expiry > T.maxInput = Left "invalid_order"
  | otherwise = Right (Limit side lots ticks expiry)

terms :: Order -> (Side, Natural, Natural, Natural)
terms (Limit side lots price end) = (side, lots, price, end)

data Standing = Open !Status !Order deriving (Eq, Show)
outstanding :: Status -> Order -> Standing
outstanding = Open

data Policy = Policy !Natural !Natural !Natural !(Maybe (Natural,Natural)) !Natural !Natural
  deriving (Eq, Show)

policy :: Natural -> Natural -> Natural -> Maybe (Natural,Natural) -> Natural -> Natural
       -> Either Text Policy
policy floorBps lower upper sizes ticks end = do
  unless (floorBps < lower && lower < upper && upper <= 10000) (Left "invalid_policy")
  case sizes of
    Just (lo,hi) | lo > hi || hi > T.maxInput -> Left "invalid_policy"
    _ -> pure ()
  when (ticks == 0 || ticks > T.maxInput) (Left "invalid_price")
  when (end > T.maxInput) (Left "invalid_expiry")
  pure (Policy floorBps lower upper sizes ticks end)

data Account = Mixed | Aligned !Natural !(Maybe Standing) deriving (Eq, Show)
data Request = Request !T.Observation !Policy !Account deriving (Eq, Show)

request :: T.Observation -> Policy -> Natural -> Natural -> Natural -> Natural -> Maybe Standing
        -> Either Text Request
request cut p@(Policy _ _ _ _ _ end) observed held fills applied working = do
  when (end <= T.cut cut) (Left "invalid_expiry")
  when (observed > T.cut cut) (Left "future_input")
  when (any (>T.maxInput) [held,fills,applied]) (Left "invalid_input")
  pure (Request cut p (if fills == applied then Aligned held working else Mixed))

decisionCut :: Request -> Natural
decisionCut (Request obs _ _) = T.cut obs

-- An adjustment always refers to a non-zero, immutable gross intent.
data Adjustment = Needed !Order | Covered | Unresolved deriving (Eq, Show)
data Response = Incoherent | Unchanged !Text | AtTarget !Natural !Bool
              | Sized !Natural !Order !Adjustment deriving (Eq, Show)
data Decision = Decision !T.Prediction !Direction !Response deriving (Eq, Show)

prediction :: Decision -> T.Prediction
prediction (Decision v _ _) = v

direction :: Decision -> Direction
direction (Decision _ d _) = d

select :: Policy -> T.Prediction -> Direction
select (Policy low middle high _ _ _) predValue
  | score <= fromIntegral low = Flatten
  | score <= fromIntegral middle = Decrease
  | score >= fromIntegral high = Increase
  | otherwise = Hold
  where score = T.rate predValue * 10000

change :: Order -> Maybe Standing -> Adjustment
change wanted Nothing = Needed wanted
change (Limit side lots px end) (Just (Open Live (Limit pending remaining price expiry)))
  | (side,px,end) /= (pending,price,expiry) = Unresolved
  | remaining == lots = Covered
  | remaining < lots = Needed (Limit side (lots - remaining) px end)
  | otherwise = Unresolved
change _ (Just (Open Unknown _)) = Unresolved

respond :: Direction -> Policy -> Account -> Response
respond _ _ Mixed = Incoherent
respond advice (Policy _ _ _ size ticks expiry) (Aligned held standing) = case (advice,size) of
  (Hold,_) -> idle "hold"
  (Flatten,_) -> aim 0
  (Increase,Just (_,cap)) -> aim (max cap held)
  (Decrease,Just (minimumLots,_)) -> aim (min minimumLots held)
  (_,Nothing) -> idle "missing_size"
  where
    pending = case standing of Nothing -> False; Just _ -> True
    idle why = Unchanged (if pending then "reconciliation_required" else why)
    aim target
      | target == held = AtTarget held pending
      | target > held = intent target (Limit Buy (target-held) ticks expiry)
      | otherwise = intent target (Limit Sell (held-target) ticks expiry)
    intent target requested = Sized target requested (change requested standing)

decide :: T.Model -> Request -> Either Text Decision
decide fit (Request obs p account) = do
  value <- T.predict fit obs
  let advice = select p value
  pure (Decision value advice (respond advice p account))

plan :: Decision -> (Maybe Natural, Maybe Order, Maybe Order, Maybe Text)
plan (Decision _ _ result) = case result of
  Incoherent -> hold Nothing Nothing "mixed_fill"
  Unchanged reason -> hold Nothing Nothing reason
  AtTarget n pending -> hold (Just n) Nothing (if pending then "reconciliation_required" else "at_target")
  Sized n original adjustment -> case adjustment of
    Needed additional -> (Just n, Just original, Just additional, Nothing)
    Covered -> hold (Just n) (Just original) "covered"
    Unresolved -> hold (Just n) (Just original) "reconciliation_required"
  where hold n pre why = (n,pre,Nothing,Just why)
