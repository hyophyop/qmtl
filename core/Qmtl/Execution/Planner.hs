{-# LANGUAGE OverloadedStrings #-}
module Qmtl.Execution.Planner
  ( Snapshot, snapshot, Plan(..), plan, targetChange, quoteChange
  ) where

import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Execution.Account
import Qmtl.Execution.Arithmetic
import Qmtl.Strategy.State

-- The views can be persisted separately. Neither half is a usable cut
-- until the two agree on the last applied fill position.
data Snapshot = Snapshot !Natural !(Maybe Order) deriving (Eq,Show)

snapshot :: (Natural,Natural) -> (Natural,Maybe Order) -> Either Text Snapshot
snapshot (inventoryAt,inventory) (ordersAt,o)
  | inventoryAt/=ordersAt = Left "mixed_fill"
  | otherwise = Right (Snapshot inventory o)

data Plan = Keep | Reconcile !Text | Create !Integer !Natural
          | Stop !Text | Amend !Text !Integer
          deriving (Eq,Show)

targetChange :: Natural -> Natural -> Natural -> Natural
targetChange target owned rest =
  fromInteger (deficit (toInteger target) (toInteger owned) (toInteger rest))

quoteChange :: Maybe (Integer,Natural) -> Maybe Order -> Plan
quoteChange Nothing Nothing = Keep
quoteChange (Just (_,0)) _ = Reconcile "invalid_size"
quoteChange (Just (p,size)) Nothing = Create p size
quoteChange wanted (Just current) = case status current of
  Closed _ -> quoteChange wanted Nothing
  Cancelling _ _ -> Reconcile "cancel_pending"
  Amending _ _ -> Reconcile "amend_pending"
  Reserved _ _ -> Reconcile "reservation_pending"
  Uncertain | Just _ <- wanted -> Reconcile "recovery_required"
  _ -> case wanted of
    Nothing -> Stop ident
    Just target@(price',lots)
      | working current==target -> Keep
      | leaves current==lots -> Amend ident price'
      -- Cancel first. Re-evaluate the desired size with a fresh cut after
      -- confirmation, never assume the old order is already gone.
      | otherwise -> Stop ident
  where ident = orderId (offer current)

plan :: Snapshot -> Maybe Integer -> Step -> Plan
plan (Snapshot owned prior) bidPrice result = case result of
  Skipped _ -> Keep
  Judged intent _ _ -> case intent of
    Unavailable why _ -> Reconcile why
    Unchanged -> Keep
    Bid _ _ p n -> quoteChange (Just (p,n)) prior
    Empty _ -> quoteChange Nothing prior
    Withdraw _ -> quoteChange Nothing prior
    Desired _ target ->
      let pending = maybe 0 leaves prior
          needed = targetChange target owned pending
      in case status <$> prior of
        Just state | state/=Live && pending>0 -> Reconcile "pending_order"
        _ | pending>0 && owned+pending>target -> quoteChange Nothing prior
          | owned>target -> Reconcile "unsupported_side"
          | needed==0 -> Keep
          | pending>0 -> Reconcile "supplement_required"
          | otherwise -> maybe (Reconcile "quote") (\p -> Create p needed) bidPrice
