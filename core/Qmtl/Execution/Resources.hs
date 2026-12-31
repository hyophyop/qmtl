{-# LANGUAGE OverloadedStrings #-}
-- | Spot control. All amounts are integral. A reservation or transfer
-- updates cash and at most one market in the account owner's transition.
module Qmtl.Execution.Resources
  ( Direction(..), Wallet, empty, funded, move, match, settle, holdings
  , Charge(..), Payment
  ) where

import Control.Monad (unless,when)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Strategy.Definition (bounded,validName)

data Direction = Purchase | Sale deriving (Eq,Show)
data Charge = Charge !Integer !Natural deriving (Eq,Show)
data Bucket = Bucket !Natural !Natural !Natural !Natural deriving (Eq,Show)
data Wallet = QuantityOnly | Funded !Natural !Bucket !(M.Map Text Bucket) deriving (Eq,Show)
data Flow = Flow !Natural !Natural deriving (Eq,Show)
data Payment = Payment !Text !Flow !Flow deriving (Eq,Show)

type Balance = (Natural,Natural,Natural,Natural,Natural)

empty :: Wallet
empty = QuantityOnly

initial :: Natural -> Bucket
initial amount = Bucket amount 0 0 0

funded :: Natural -> [(Text,Natural)] -> Natural -> Either Text Wallet
funded cash inventory fee = do
  let stock = M.fromList inventory
  unless (length inventory==M.size stock && all (validName . fst) inventory) (Left "invalid_resources")
  pure (Funded fee (initial cash) (M.map initial stock))

holdings :: Wallet -> Maybe (Balance,M.Map Text Balance)
holdings QuantityOnly = Nothing
holdings (Funded _ money units) = Just (showBalance money,M.map showBalance units)
  where showBalance (Bucket n held due credit) = (n,held,due,credit,n-held-due)

adjust :: Text -> (Bucket -> Either Text Bucket) -> (Bucket -> Either Text Bucket)
       -> Wallet -> Either Text Wallet
adjust _ _ _ QuantityOnly = Left "invalid_resources"
adjust market cash stock (Funded fee money assets) = do
  next <- cash money
  units <- stock (M.findWithDefault (initial 0) market assets)
  pure (Funded fee next (M.insert market units assets))

-- Replace, rather than add, the remaining obligation. This is also used
-- while both the old price and a proposed replacement may still be effective.
move :: Direction -> Text -> (Integer,Natural) -> (Integer,Natural) -> Wallet -> Either Text Wallet
move Purchase _ _ _ QuantityOnly = Right QuantityOnly
move Sale _ _ _ QuantityOnly = Left "invalid_resources"
move _ _ old new wallet | old==new = Right wallet
move direction market old new wallet@(Funded fee _ _) = do
  let amount (p,size) = case direction of
        Purchase -> ((fromInteger p+fee)*size,0)
        Sale -> (fee*size,size)
      limit (p,size) = size==0 || p>0
      (pastCash,pastUnits) = amount old
      (nextCash,nextUnits) = amount new
      hold why before after (Bucket n held due credit) = do
        unless (before<=held) (Left "invalid_reservation")
        let changed = held-before+after
        when (changed+due>n) (Left why)
        pure (Bucket n changed due credit)
  unless (limit old && limit new) (Left "invalid_price")
  adjust market (hold "insufficient_cash" pastCash nextCash)
                (hold "insufficient_inventory" pastUnits nextUnits) wallet

-- Only the ledger can construct a payment. Price improvement and unused
-- fee allowance are free immediately. Incoming funds await settlement.
match :: Direction -> Text -> Integer -> Natural -> Maybe Charge -> Wallet
      -> Either Text (Wallet,Maybe Payment)
match Purchase _ _ _ Nothing QuantityOnly = Right (QuantityOnly,Nothing)
match direction market active size (Just (Charge price fee)) wallet@(Funded cap _ _) = do
  _ <- bounded price
  unless (price>0 && fee<=cap*size && case direction of
            Purchase -> price<=active
            Sale -> price>=active) (Left "recovery_required")
  let amount = fromInteger price*size
      (money,stock) = case direction of
        Purchase -> (Flow (amount+fee) 0,Flow 0 size)
        Sale -> (Flow fee amount,Flow size 0)
      book (Flow debit gain) (Bucket n held due credit) = do
        unless (held+due+debit<=n) (Left "recovery_required")
        pure (Bucket n held (due+debit) (credit+gain))
  updated <- adjust market (book money) (book stock) wallet
  pure (updated,Just (Payment market money stock))
match _ _ _ _ _ _ = Left "invalid_fill"

settle :: Payment -> Wallet -> Either Text Wallet
settle (Payment market money stock) = adjust market (apply money) (apply stock)
  where
    apply (Flow debit gain) (Bucket n held due credit) = do
      unless (debit<=due && gain<=credit) (Left "recovery_required")
      pure (Bucket (n-debit+gain) held (due-debit) (credit-gain))
