{-# LANGUAGE OverloadedStrings #-}
-- | Evaluate whole plans. Keep feasibility independent of cost scoring.
module Qmtl.Placement.Choice
  ( Site(..), Layout, layout, locations, alternatives, neighborhood, code
  , Sample(..), estimate, Policy, policy, Measurement, measurement
  , Choice(..), choose, enumerate, Report(..)
  ) where

import Control.Monad (unless)
import Data.List (minimumBy,sort,sortOn)
import qualified Data.Map.Strict as M
import Data.Ord (comparing)
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)

data Site = Independent | InProcess | Remote deriving (Eq,Ord,Show,Bounded,Enum)
newtype Layout = Layout [Site] deriving (Eq,Ord,Show)

layout :: [Site] -> Either Text Layout
layout [] = Left "empty_plan"
layout xs = Right (Layout xs)

locations :: Layout -> [Site]
locations (Layout xs) = xs

code :: Layout -> Text
code = T.pack . map symbol . locations
  where
    symbol Independent = 'L'
    symbol InProcess = 'I'
    symbol Remote = 'R'

alternatives :: Layout -> [Layout]
alternatives (Layout original) = map Layout (mapM (const [minBound..maxBound]) original)

-- Construct only single replacements. Do not materialize the full product
-- as an intermediate step when the caller requested a bounded comparison.
neighborhood :: Layout -> [Layout]
neighborhood base@(Layout xs) = base:
  [Layout (take i xs ++ (site:drop (i+1) xs)) |
   (i,current) <- zip [0..] xs, site <- [minBound..maxBound], site/=current]

data Sample = Worst | Lower !Natural !Natural deriving (Eq,Show)
estimate :: Sample -> [Integer] -> Either Text Integer
estimate _ [] = Left "insufficient_evidence"
estimate Worst xs = Right (minimum xs)
estimate (Lower p q) xs
  | p==0 || p>q = Left "invalid_quantile"
  | otherwise = case drop rank (sort xs) of
      n:_ -> Right n
      [] -> Left "insufficient_evidence"
  where rank=fromInteger ((toInteger (length xs)*toInteger p-1) `div` toInteger q)

data Policy = Policy !Int !(Maybe Natural) !Sample !Natural !Natural deriving (Eq,Show)
policy :: Int -> Maybe Natural -> Sample -> Natural -> Natural -> Either Text Policy
policy k h method margin residence = do
  _ <- estimate method [0]
  unless (k>0 && h/=Just 0) (Left "invalid_policy")
  pure (Policy k h method margin residence)

-- A refusal or a missing window is explicit. A cost of zero remains a valid
-- sample. Charge initialization only once and never charge the safety margin.
data Measurement = Trial !Layout !(Either Text [Natural]) !Natural !Natural deriving (Eq,Show)
measurement :: Layout -> Either Text [Natural] -> Natural -> Natural -> Measurement
measurement = Trial

data Choice = Keep !Layout | Prepare !Layout !(Maybe Integer) | Hold !Text deriving (Eq,Show)
data Report = Report
  { inspected :: ![Layout], refused :: ![(Layout,Text)], qualified :: ![Layout]
  , selected :: !Choice
  } deriving (Eq,Show)

enumerate :: [Layout] -> (Layout -> Measurement) -> [Measurement]
enumerate = flip map

choose :: Policy -> Maybe (Layout,Natural) -> [Layout] -> [Measurement] -> Either Text Report
choose (Policy k horizon method margin minimumStay) prior fallback rows = do
  unless (M.size byName==length rows) (Left "duplicate_plan")
  case names of
    [] -> pure ()
    x:xs -> unless (all ((==length (locations x)) . length . locations) xs) (Left "invalid_plan")
  outcome <- case prior of
    Just (current,age) | Just (prices,_,_) <- M.lookup current valid ->
      case horizon of
        Just h | age>=minimumStay && length prices>=k -> switch current prices h
        _ -> pure (Keep current)
    _ -> pure initial
  pure (Report names failures (M.keys valid) outcome)
  where
    names=[l | Trial l _ _ _ <- rows]
    failures=[(l,why) | Trial l (Left why) _ _ <- rows]
    byName=M.fromList [(l,()) | l <- names]
    valid=M.fromList [(l,(xs,setup,edges)) | Trial l (Right xs) setup edges <- rows]
    lastK xs=drop (length xs-k) xs
    initial = case horizon of
      Just h | not (M.null valid) && all (\(xs,_,_) -> length xs>=k) (M.elems valid) ->
        let score (l,(xs,setup,edges)) = (h * maximum (lastK xs) + setup,edges,code l)
        in Prepare (fst (minimumBy (comparing score) (M.toList valid))) Nothing
      _ -> case filter (all (==Independent) . locations) (M.keys valid)
                 ++ filter (`M.member` valid) fallback of
             x:_ -> Prepare x Nothing
             [] -> Hold "unqualified"
    switch current prices h = do
      let peers=[(l,xs,cost,edges) | (l,(xs,cost,edges))<-M.toList valid,
                  l/=current,length xs>=k]
          score (l,xs,cost,edges) = do
            value <- estimate method (zipWith (\a b -> toInteger a-toInteger b)
                                       (lastK prices) (lastK xs))
            let gain=toInteger h*value-toInteger cost-toInteger margin
            pure ((negate gain,edges,code l),l,gain)
      changes <- mapM score peers
      pure $ case sortOn (\(rank,_,_) -> rank) changes of
        (_,l,gain):_ | gain>0 -> Prepare l (Just gain)
        _ -> Keep current
