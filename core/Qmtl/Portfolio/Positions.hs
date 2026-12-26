{-# LANGUAGE OverloadedStrings #-}
-- | Accrual postings in minor currency units. Cash settlement never changes
-- attribution. Every open slice retains its own execution price for FIFO.
module Qmtl.Portfolio.Positions
  ( Side(..), Position, flat, owned, opening, post, expense
  , Figures(..), figures, grossFlow, values, nominal, total
  ) where

import Data.Sequence (Seq, ViewL(..), (|>), (<|))
import qualified Data.Sequence as Q
import Data.Text (Text)
import Numeric.Natural (Natural)

data Side = Buy | Sell deriving (Eq,Show)
data Slice = Slice !Integer !Integer deriving (Eq,Show)
-- An unidentified external short also has to be carried until reconciled.
-- All slices in a position have the same sign.
data Position = Position !(Seq Slice) !Integer !Integer !Integer !Integer !Integer
  deriving (Eq,Show)
data Figures = Figures
  { lots :: !Integer, flow :: !Integer, realized :: !Integer
  , unrealized :: !Integer, fees :: !Integer, net :: !Integer
  } deriving (Eq,Show)

grossFlow :: Side -> Natural -> Integer -> Integer
grossFlow side q p = (case side of Buy -> -1; Sell -> 1)*toInteger q*p

flat :: Position
flat = Position Q.empty 0 0 0 0 0

owned :: Position -> Integer
owned (Position _ q _ _ _ _) = q

-- Signed historical cost of all open slices.
nominal :: Position -> Integer
nominal (Position _ _ cost _ _ _) = cost

opening :: Natural -> Integer -> Either Text Position
opening q p
  | p <= 0 = Left "invalid_price"
  | q == 0 = Right flat
  | otherwise = Right (Position (Q.singleton (Slice n p)) n (n*p) 0 0 0)
  where n=toInteger q

-- Opposite trades first close outstanding slices. A cross through zero
-- starts a new slice only for the remainder, at this trade's price.
match :: Integer -> Integer -> Seq Slice -> (Seq Slice,Integer)
match delta price slices
  | delta==0 = (slices,0)
  | Slice n p :< rest <- Q.viewl slices, signum delta /= signum n =
      let remove=signum n * min (abs n) (abs delta)
          kept=if remove==n then rest else Slice (n-remove) p <| rest
          (next,gain)=match (delta+remove) price kept
      in (next,gain+remove*(price-p))
  | otherwise = (slices |> Slice delta price,0)

post :: Side -> Natural -> Integer -> Natural -> Position -> Either Text Position
post side q p cost (Position slices n value change gain paid)
  | p<=0 = Left "invalid_price"
  | q==0 && cost/=0 = Left "invalid_size"
  | otherwise =
      let delta=negate (grossFlow side q 1)
          (kept,profit)=match delta p slices
          fee=toInteger cost
      in Right (Position kept (n+delta) (value+delta*p+profit)
                (change-delta*p-fee) (gain+profit) (paid+fee))

expense :: Natural -> Position -> Position
expense amount (Position s n v f g paid) =
  let c=toInteger amount in Position s n v (f-c) g (paid+c)

figures :: Integer -> Position -> Figures
figures mark (Position _ n v f profit cost) =
  let change = n*mark-v in Figures n f profit change cost (profit+change-cost)

values :: Figures -> [Integer]
values (Figures q f g u c p) = [q,f,g,u,c,p]

total :: [Figures] -> Figures
total = foldl' add (Figures 0 0 0 0 0 0)
  where
    add (Figures a b c d e f) (Figures u v w x y z) =
      Figures (a+u) (b+v) (c+w) (d+x) (e+y) (f+z)
