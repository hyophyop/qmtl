{-# LANGUAGE OverloadedStrings #-}
-- | CAP-LABELING and CAP-INFERENCE. A released outcome can grade a prior
-- prediction. It cannot enter a feature through a cast or stored expression.
module Qmtl.Forecast.Training
  ( Expr(..), Feature, feature, describe, Port(..), FeatureIssue(..), checkFeature
  , Series, series, Quote, quote, horizon, maxInput, limit
  , Model, fit, labels, buckets, lastAvailable, completed, definition
  , Observation, observe, cut, Prediction, predict, origin, target, rate, measured
  , Released, release, Grade(..), grade
  ) where

import Control.Monad (unless, when)
import Data.Char (isAsciiLower, isAsciiUpper, isDigit)
import Data.List.NonEmpty (NonEmpty(..))
import qualified Data.List.NonEmpty as NE
import qualified Data.Map.Strict as M
import Data.Ratio ((%))
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)

maxInput, horizon :: Natural
maxInput = 9223372036854775807
horizon = 50

limit :: Int
limit = 256

data Series = Series !Text !Text !Natural deriving (Eq, Show)

series :: Text -> Text -> Natural -> Either Text Series
series market name version
  | valid market && valid name && version > 0 && version <= maxInput = Right (Series market name version)
  | otherwise = Left "invalid_source"
  where
    alpha c = isAsciiLower c || isAsciiUpper c || isDigit c
    valid t = case T.uncons t of
      Just (h,rest) -> alpha h && T.length rest < 80 && T.all (\c -> alpha c || c == '_' || c == '-') rest
      Nothing -> False

data Quote = Quote
  { source :: !Series, position :: !Natural, event :: !Natural
  , received :: !Natural, applied :: !Natural, bid :: !Natural, ask :: !Natural
  } deriving (Eq, Show)

quote :: Series -> Natural -> Natural -> Natural -> Natural -> Natural -> Natural -> Either Text Quote
quote key n e r a b s
  | n > 0 && e <= r && r <= a && b > 0 && b < s && all (<=maxInput) [n,a,s] =
      Right (Quote key n e r a b s)
  | otherwise = Left "invalid_quote"

after :: Quote -> Quote -> Bool
after x y = source x == source y && position x < position y
  && event y == event x + (position y - position x) * horizon
  && received x <= received y && applied x <= applied y

-- The public syntax can represent a rejected dependency. Only a checked
-- feature is executable. Store and cast do not change the dependency.
data Expr = Spread | Ticks !Natural | Maximum !Expr !Expr
          | IntegerView !Expr | Stored !Expr | BidRise deriving (Eq, Show)

data Feature = Width | Constant !Natural | Higher !Feature !Feature
             | Cast !Feature | Persisted !Feature deriving (Eq, Show)

data Port = Input | OnLeft | OnRight deriving (Eq, Show)
data FeatureIssue = InvalidFeature | Delayed [Port] deriving (Eq, Show)

feature :: Expr -> Either Text Feature
feature = either (Left . code) Right . checkFeature
  where
    code InvalidFeature = "invalid_feature"
    code (Delayed _) = "noncausal_input"

-- Construct a path only on refusal. The left operand is checked first.
checkFeature :: Expr -> Either FeatureIssue Feature
checkFeature = go (8 :: Int)
  where
    child p n x = case go (n-1) x of
      Left (Delayed path) -> Left (Delayed (p:path))
      other -> other
    go 0 _ = Left InvalidFeature
    go _ BidRise = Left (Delayed [])
    go _ Spread = Right Width
    go _ (Ticks n) | n <= maxInput = Right (Constant n)
                   | otherwise = Left InvalidFeature
    go n (Maximum x y) = Higher <$> child OnLeft n x <*> child OnRight n y
    go n (IntegerView x) = Cast <$> child Input n x
    go n (Stored x) = Persisted <$> child Input n x

describe :: Feature -> Expr
describe Width = Spread
describe (Constant n) = Ticks n
describe (Higher a b) = Maximum (describe a) (describe b)
describe (Cast a) = IntegerView (describe a)
describe (Persisted a) = Stored (describe a)

measure :: Feature -> Quote -> Natural
measure Width q = ask q - bid q
measure (Constant n) _ = n
measure (Higher x y) q = max (measure x q) (measure y q)
measure (Cast x) q = measure x q
measure (Persisted x) q = measure x q

data Label = Label !Natural !Natural !Natural !Natural !Bool deriving (Eq, Show)
data Counts = Counts !Natural !Natural deriving (Eq, Show)

data Model = Model !Feature !Natural !Quote !(NonEmpty Label) !(M.Map Natural Counts) deriving (Eq, Show)

definition :: Model -> Feature
definition (Model f _ _ _ _) = f

completed, lastAvailable :: Model -> Natural
completed (Model _ t _ _ _) = t
lastAvailable (Model _ _ latest _ _) = applied latest

labels :: Model -> [(Natural,Natural,Natural,Natural,Bool)]
labels (Model _ _ _ samples _) =
  [(n,t,a,k,y) | Label n t a k y <- NE.toList samples]

buckets :: Model -> [(Natural,Natural,Natural)]
buckets (Model _ _ _ _ grouped) = [(k,up,n) | (k,Counts up n) <- M.toAscList grouped]

fit :: Feature -> Natural -> [Quote] -> Either Text Model
fit f done (first:second:rest) = do
  when (length rest > limit - 2 || done > maxInput) (Left "invalid_history")
  let later = second :| rest
      pairs = NE.zip (first :| NE.toList later) later
      latest = NE.last later
  examples <- traverse label pairs
  when (applied latest > done) (Left "future_label")
  let observations = [(k, Counts (if up then 1 else 0) 1) | Label _ _ _ k up <- NE.toList examples]
  pure (Model f done latest examples (M.fromListWith combine observations))
  where
    combine (Counts a n) (Counts b m) = Counts (a+b) (n+m)
    label (x,y) = do
      unless (after x y && position y == position x + 1) (Left "invalid_history")
      when (applied x >= event y) (Left "expired_prediction")
      pure (Label (position x) (event y) (applied y) (measure f x) (bid y > bid x))
fit _ _ _ = Left "invalid_history"

data Observation = Observation !Quote !Natural deriving (Eq, Show)
cut :: Observation -> Natural
cut (Observation _ t) = t

observe :: Quote -> Natural -> Either Text Observation
observe q now
  | event q + horizon > maxInput || now > maxInput = Left "invalid_time"
  | applied q > now = Left "future_input"
  | now >= event q + horizon = Left "expired_prediction"
  | otherwise = Right (Observation q now)

-- No constructor accepting an externally supplied probability or target.
data Prediction = Prediction !Observation !Natural !Rational deriving (Eq, Show)

predict :: Model -> Observation -> Either Text Prediction
predict (Model f ready prior _ counts) obs@(Observation q now)
  | ready > now = Left "future_model"
  | not (after prior q) = Left "different_lineage"
  | Just (Counts up n) <- M.lookup k counts = Right (Prediction obs k (toInteger up % toInteger n))
  | otherwise = Left "no_estimate"
  where k = measure f q

origin, target, measured :: Prediction -> Natural
origin (Prediction (Observation q _) _ _) = position q
target (Prediction (Observation q _) _ _) = event q + horizon
measured (Prediction _ k _) = k

rate :: Prediction -> Rational
rate (Prediction _ _ p) = p

data Released = Released !Quote deriving (Eq, Show)

release :: Quote -> Natural -> Either Text Released
release q now
  | now > maxInput = Left "invalid_time"
  | applied q > now = Left "future_label"
  | otherwise = Right (Released q)

data Grade = Grade !Natural !Natural !Natural !Bool !Rational deriving (Eq, Show)

grade :: Prediction -> Released -> Either Text Grade
grade prediction@(Prediction (Observation base _) _ score) (Released outcome)
  | position outcome /= origin prediction + 1 || event outcome /= target prediction = Left "wrong_target"
  | not (after base outcome) = Left "different_lineage"
  | otherwise = Right (Grade (origin prediction) (target prediction) (applied outcome) up (delta*delta))
  where
    up = bid outcome > bid base
    delta = score - (if up then 1 else 0)
