{-# LANGUAGE OverloadedStrings #-}
-- | Exact cumulative allocation. The immutable request size is the weight.
-- A confirmed reduction removes an unfilled suffix for that owner only.
module Qmtl.Portfolio.Allocation
  ( Allocation, allocate, attribution, reservations, capacity, consumed
  , release, reopen, advance, individually, pending, scope, original
  ) where

import Control.Monad (unless,when)
import qualified Data.Map.Strict as M
import qualified Data.Set as S
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Portfolio.Quantity (post)
import Qmtl.Strategy.Definition (validName)

data Lane = Lane !Text !Natural !Natural !Bool deriving (Eq,Show)
-- The list order is the recorded tie order and survives release.
data Allocation = Fixed !Integer ![Lane] deriving (Eq,Show)

allocate :: Natural -> [(Text,Natural)] -> Either Text Allocation
allocate version requests = do
  unless (version==1) (Left "unsupported_rule")
  unless (all (validName . fst) requests && length requests==S.size (S.fromList (map fst requests)))
    (Left "invalid_scope")
  let largest = maximum (0:map (toInteger . snd) requests)
  when (largest==0) (Left "invalid_size")
  -- Distinct ranks (2j-1)/(2q) are at least 1/(4 max(q)^2) apart.
  -- Searching a finer integer grid isolates at most one rank per bucket,
  -- even for quantities beyond the precision of binary floating point.
  let denominator=4*largest*largest+1
  pure (Fixed denominator [Lane name n 0 True | (name,n)<-requests,n>0])

scope :: Allocation -> [Text]
scope (Fixed _ lanes) = [s | Lane s _ _ _ <- lanes]

original, attribution, reservations :: Allocation -> M.Map Text Natural
original (Fixed _ lanes) = M.fromList [(s,n) | Lane s n _ _ <- lanes]
attribution (Fixed _ lanes) = M.fromList [(s,n) | Lane s _ n _ <- lanes]
reservations (Fixed _ lanes) = M.fromList [(s,pendingLane x) | x@(Lane s _ _ _)<-lanes]

consumed, pending :: Allocation -> Natural
consumed (Fixed _ lanes) = sum [n | Lane _ _ n _ <- lanes]
pending (Fixed _ lanes) = sum (map pendingLane lanes)

pendingLane :: Lane -> Natural
pendingLane (Lane _ n f enabled) = if enabled then n-f else 0

capacity :: Text -> Allocation -> Either Text Natural
capacity name a = maybe (Left "wrong_scope") Right (M.lookup name (reservations a))

release :: [Text] -> Allocation -> Either Text Allocation
release owners a@(Fixed d lanes) = do
  let retiring=S.fromList owners
  unless (retiring `S.isSubsetOf` S.fromList (scope a)) (Left "wrong_scope")
  let keep lane@(Lane name n f _) | S.member name retiring = Lane name n f False
                                  | otherwise = lane
  pure (Fixed d (map keep lanes))

-- Only a new separate order for exactly the rechecked unfilled target
-- can re-reserve a previously released lane.
reopen :: Text -> Natural -> Allocation -> Either Text Allocation
reopen owner size (Fixed d lanes) = do
  case [n-f | Lane name n f False <- lanes, name==owner] of
    [left] | size>0 && size==left -> Right ()
    _ -> Left "invalid_reservation"
  pure (Fixed d [if name==owner then Lane name n f True else lane
                | lane@(Lane name n f _) <- lanes])

-- The number of outstanding ranks not above x/d. Integer cross products
-- avoid a division into floating point and preserve exact half-way ties.
through :: Integer -> Integer -> Lane -> Natural
through _ _ (Lane _ _ _ False) = 0
through d x (Lane _ q f True) =
  fromInteger (max 0 ((2*toInteger q*x+d) `div` (2*d)-toInteger f))

-- A delta is validated before constructing the next lane. The running
-- amount left in the notice proves conservation including the final zero.
book :: (Lane -> Natural) -> Natural -> Allocation
     -> Either Text (Allocation,M.Map Text Natural)
book charge count (Fixed d lanes) = do
  (next,entries) <- go count lanes
  pure (Fixed d next,M.fromList entries)
  where
    go 0 [] = pure ([],[])
    go _ [] = Left "unallocated"
    go left (lane@(Lane name cap old active):rest) = do
      let delta=charge lane
      unless (delta<=left && delta<=pendingLane lane) (Left "invalid_fill")
      let (updated,remain)=post (toInteger cap) (toInteger old) (toInteger left) (toInteger delta)
      (next,entries) <- go (fromInteger remain) rest
      pure (Lane name cap (fromInteger updated) active:next,(name,delta):entries)

advance :: Natural -> Allocation -> Either Text (Allocation,M.Map Text Natural)
advance count a@(Fixed d lanes)
  | count==0 = Left "invalid_fill"
  | count>pending a = Left "unallocated"
  | otherwise =
      let number x = sum (map (through d x) lanes)
          lower lo hi
            | hi-lo<=1 = hi
            | number mid<count = lower mid hi
            | otherwise = lower lo mid
            where mid = (lo+hi) `div` 2
          threshold = lower 0 d
          prior = through d (threshold-1)
          ties = [name | lane@(Lane name _ _ _)<-lanes,through d threshold lane>prior lane]
          winners = S.fromList (take (fromIntegral (count-number (threshold-1))) ties)
          increment lane@(Lane name _ _ _) = prior lane + if S.member name winners then 1 else 0
      in book increment count a

-- Separate external orders supply an owner with each notice. They are
-- never silently assigned according to the joint order rule.
individually :: Text -> Natural -> Allocation -> Either Text (Allocation,M.Map Text Natural)
individually name count a = do
  left <- capacity name a
  when (count==0) (Left "invalid_fill")
  when (count>left) (Left "unallocated")
  book (\(Lane s _ _ _) -> if name==s then count else 0) count a
