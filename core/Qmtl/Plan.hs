{-# LANGUAGE OverloadedStrings #-}
-- | The closed, typed data-DAG subset of SDK-STRATEGY-IR. Query resolution,
-- service addresses and publication effects never enter the logical plan.
module Qmtl.Plan
  ( Tags, tags, tagList, Field (..), Ports, ports, bindings, difference
  , DataPlan (..), Action (..), required, Observation (..), compute
  , Dependency (..), Status (..), readiness, authorize, sample
  ) where

import qualified Data.Set as Set
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)
import Qmtl.Stream

newtype Tags = Tags (Set.Set Text) deriving (Eq, Ord, Show)

tags :: [Text] -> Either Text Tags
tags xs
  | null xs || any invalid xs = Left "invalid_tags"
  | otherwise = Right (Tags (Set.fromList xs))
  where
    invalid x = T.null x || T.length x > 80 || T.strip x /= x

tagList :: Tags -> [Text]
tagList (Tags xs) = Set.toAscList xs

data Field = Ask | Bid deriving (Eq, Ord, Show)
data Ports = Ports !Field !Field deriving (Eq, Ord, Show)

ports :: [(Text, Text)] -> Either Text Ports
ports pairs
  | Set.size names < length pairs = Left "duplicate_port"
  | not (names `Set.isSubsetOf` Set.fromList ["lhs","rhs"]) = Left "unknown_port"
  | otherwise = Ports <$> parse "lhs" <*> parse "rhs"
  where
    names = Set.fromList (map fst pairs)
    parse key = case lookup key pairs of
      Just "ask" -> Right Ask
      Just "bid" -> Right Bid
      Just _ -> Left "invalid_source_port"
      Nothing -> Left "missing_port"

bindings :: Ports -> [(Text, Text)]
bindings (Ports l r) = [("lhs", name l), ("rhs", name r)]
  where name Ask = "ask"
        name Bid = "bid"

difference :: Ports -> Quote -> Integer
difference (Ports l r) q = value l - value r
  where value Ask = ask q
        value Bid = bid q

-- Each constructor fixes the source, unit, time and operation versions checked
-- at the wire boundary. No address, authentication value or active membership.
data DataPlan = PublishDemo !Tags | ObserveThree !Tags !Ports deriving (Eq, Ord, Show)
data Action = Append | Analyze | Lookup | Promote | Order | Evaluate | Simulate
            | Withdraw | Campaign | Fit | Forecast | Grade | Receive deriving (Eq, Ord, Show)

required :: DataPlan -> Action
required (PublishDemo _) = Append
required (ObserveThree _ _) = Analyze

data Observation = Observation
  { sequenceId :: !Natural
  , differenceTicks :: !Integer
  , sumOfThree :: !(Maybe Integer)
  } deriving (Eq, Show)

-- The cursor contains only a verified, contiguous prefix. Retain two values
-- across steps. The numerator is unrounded and the denominator is always 3.
compute :: Ports -> Cursor -> [Observation]
compute p = go Nothing Nothing . history
  where
    go _ _ [] = []
    go prev2 prev (q:rest) =
      let x = difference p q
          total = (\a b -> a + b + x) <$> prev2 <*> prev
      in Observation (number q) x total : go prev (Just x) rest

data Dependency = ServicesUnavailable | EventsUnavailable | StorageUnavailable
                | Progress !Natural !Natural deriving (Eq, Show)
data Status = Ready | Waiting !Text | Blocked !Text deriving (Eq, Show)

readiness :: Dependency -> Action -> Status
readiness _ Order = Blocked "forbidden"
readiness _ Promote = Blocked "forbidden"
readiness ServicesUnavailable _ = Blocked "services_unavailable"
readiness _ Lookup = Ready
readiness _ Evaluate = Ready
readiness _ Simulate = Ready
readiness _ Withdraw = Ready
readiness _ Campaign = Ready
readiness _ Fit = Ready
readiness _ Forecast = Ready
readiness _ Grade = Ready
readiness _ Receive = Ready
readiness EventsUnavailable _ = Blocked "events_unavailable"
readiness StorageUnavailable _ = Blocked "storage_unavailable"
readiness (Progress pub h) action
  | h > pub = Blocked "reconcile_position"
  | action == Analyze && pub > h = Waiting "waiting_history"
  | otherwise = Ready

-- A deployment mode never grants permissions.
authorize :: Text -> Bool -> Action -> Either Text ()
authorize world hasRead action
  | world /= "research" && world /= "paper" = Left "unknown_world"
  | not hasRead = Left "read_revoked"
  | otherwise = case action of
      Order -> Left "forbidden"
      Promote -> Left "forbidden"
      Lookup -> Right ()
      Evaluate -> needs "paper"
      Simulate -> needs "paper"
      Withdraw -> needs "paper"
      Campaign -> needs "paper"
      Append -> needs "research"
      Analyze -> needs "research"
      Fit -> needs "research"
      Forecast -> needs "research"
      Grade -> needs "research"
      Receive -> needs "research"
  where
    needs name | world==name = Right ()
               | otherwise = Left "forbidden"

-- Independent from the contract fixtures. This feed is versioned by market@1.
sample :: Source -> Either Fault [Quote]
sample src = mapM row [1..20]
  where row n = let i = toInteger n - 1
                in quote src n (1700000000000000 + 50000*i) 100 (101 + i `mod` 5) Nothing
