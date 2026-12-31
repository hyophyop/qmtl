{-# LANGUAGE OverloadedStrings #-}
-- | Exact projections onto homogeneous portfolio constraints. A plane a
-- means a.y <= 0. No tolerance is used to accept an infeasible point.
module Qmtl.Portfolio.Quadratic
  ( Vector, Matrix, dot, productWith, maximize, feasible, root, scaled
  ) where

import Control.Monad (unless)
import Data.List (sortOn,transpose)
import Data.Ord (Down(..))
import Data.Ratio (numerator,denominator,(%))
import Data.Text (Text)

type Vector = [Rational]
type Matrix = [Vector]

scale :: Integer
scale = 10^(12::Int)

scaled :: Rational -> Integer
scaled x = floor (x * fromInteger scale)

-- Inputs are nonnegative exact variances. Newton's iteration starts above
-- the root, so its first non-decreasing step identifies the integer floor.
root :: Rational -> Rational
root x
  | x <= 0 = 0
  | otherwise = descend (upper 1) % scale
  where
    n = numerator x * scale * scale `div` denominator x
    upper a | a*a > n = a
            | otherwise = upper (2*a)
    descend a
      | a == 0 = 0
      | b >= a = a
      | otherwise = descend b
      where b = (a+n `div` a) `div` 2

dot :: Vector -> Vector -> Rational
dot x y = sum (zipWith (*) x y)

productWith :: Matrix -> Vector -> Vector
productWith m v = map (dot v) m

subtractMultiple :: Vector -> Rational -> Vector -> Vector
subtractMultiple x a = zipWith (\u v -> u-a*v) x

-- Schur complements certify positive definiteness before inversion.
inverse :: Rational -> Matrix -> Either Text Matrix
inverse _ [] = pure []
inverse tolerance ((a:b):rows)
  | a > tolerance = do
      let w = map (/a) b
          rest = zipWith (\row t -> subtractMultiple (drop 1 row) t b) rows w
      inv <- inverse tolerance rest
      let v = productWith inv w
      pure (((recip a + dot w v):map negate v) : zipWith (:) (map negate v) inv)
inverse _ _ = Left "unstable_covariance"

-- x minimizes x'Qx on the current affine space. The projected inverse
-- has zero response in all the directions already fixed by equalities.
data Point = Point { position :: !Vector, metric :: !Matrix, loss :: !Rational }

pin :: Point -> (Rational,Vector) -> Maybe Point
pin p (gap,normal)
  | size <= 0 = Nothing
  | otherwise = Just (Point (subtractMultiple x ratio shift) projected (value+gap*ratio))
  where
    x = position p
    h = metric p
    value = loss p
    shift = productWith h normal
    size = dot normal shift
    ratio = gap/size
    projected = zipWith (\row t -> subtractMultiple row (t/size) shift) h shift

-- If the equality minimizer violates a constraint, at least one violated
-- face is tight at the optimum. Otherwise a short move from the optimum
-- towards that minimizer would remain feasible and strictly improve it.
-- Bound the total search including any new turnover planes. An unfinished
-- search cannot return an incumbent as an optimum.
data Search = Searching !(Maybe Point) | Solved !Point

-- A feasible projection is globally optimal when Qx + A' mu = loss*sigma
-- for nonnegative multipliers on its tight faces. Check the certificate
-- exactly. If it fails, other faces may yield a better feasible projection.
certified :: Matrix -> Vector -> [Vector] -> Point -> Bool
certified _ _ [] _ = True
certified cov sigma active p = case inverse 0 gram of
  Left _ -> False
  Right inv ->
    let prices = productWith inv (productWith active residual)
    in all (>=0) prices && productWith (transpose active) prices==residual
  where
    gram = map (productWith active) active
    residual = zipWith (-) (map (*loss p) sigma) (productWith cov (position p))

search :: ([Vector] -> Point -> Bool) -> [Vector] -> Int -> Point -> Either Text (Int,Point)
search optimal planes budget origin = do
  (left,result) <- visit budget Nothing [] origin
  case result of
    Solved p -> pure (left,p)
    Searching (Just p) -> pure (left,p)
    Searching Nothing -> Left "infeasible"
  where
    visit remaining best active p
      | remaining <= 0 = Left "solver_limit"
      | maybe False ((<=loss p) . loss) best = pure (remaining-1,Searching best)
      | otherwise = case sortOn (Down . fst) violations of
          [] -> pure (remaining-1,if optimal active p then Solved p else Searching (Just p))
          gaps -> explore (remaining-1) best active p gaps
      where
        violations = [(d,a) | a <- planes, let d=dot a (position p), d>0]
    explore left best _ _ [] = pure (left,Searching best)
    explore left best active p (face:others) = case pin p face of
      Nothing -> explore left best active p others
      Just child -> do
        result <- visit left best (snd face:active) child
        case result of
          (_,Solved _) -> pure result
          (next,Searching found) -> explore next found active p others

feasible :: [Vector] -> Rational -> Vector -> Vector -> Bool
feasible planes allowance prior w =
  sum w==1 && all (>=0) w && all ((<=0) . dot w) planes
    && sum (zipWith (\v p -> max 0 (v-p)) w prior) <= allowance

-- The turnover bound is the intersection of all subset caps. At a
-- candidate only the overweight subset can give the largest violation.
-- Generate that cut lazily rather than enumerating every subset.
maximize :: Matrix -> Vector -> [Vector] -> Rational -> Vector -> Either Text Vector
maximize covariance sigma caps allowance prior = do
  let n = length prior
      index = [1..n]
      lower = [[if j==i then -1 else 0 | j<-index] | i<-index]
  unless (n>=2 && length sigma==n && length covariance==n && all ((==n) . length) (covariance++caps)
          && all (>0) sigma && all (>=0) prior && sum prior==1 && allowance>=0)
    (Left "invalid_input")
  let diagonal = [x | (i,row) <- zip index covariance, (j,x) <- zip index row, i==j]
  inv <- inverse (maximum diagonal / fromInteger scale) covariance
  origin <- maybe (Left "unstable_covariance") pure (pin (Point (replicate n 0) inv 0) (-1,sigma))
  if allowance==0
    then if feasible caps allowance prior prior then pure prior else Left "infeasible"
    else refine origin 512 (lower++caps)
  where
    refine origin budget planes = do
      (remaining,point) <- search (certified covariance sigma) planes budget origin
      let y = position point
          total = sum y
      unless (total>0) (Left "unstable_covariance")
      let w = map (/total) y
          overweight = zipWith (\v p -> if v>p then 1 else 0) w prior
          cap = dot overweight prior + allowance
      if dot overweight w > cap
        then refine origin remaining (map (subtract cap) overweight : planes)
        else if feasible planes allowance prior w then pure w else Left "infeasible"
