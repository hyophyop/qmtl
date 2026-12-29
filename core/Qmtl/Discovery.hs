-- | GRAPH-TAGQUERY. Bind a fixed subscription only once. Authorization is
-- current even for a pinned stream. Replaying old metadata never grants read.
module Qmtl.Discovery
  ( Match (..), Membership (..), Cardinality (..), Query (..), Member (..)
  , Binding, Discovery (..), discover, discoverWith, members, version, Resolution (..), update
  ) where

import qualified Data.Map.Strict as M
import qualified Data.Set as S
import Data.Maybe (mapMaybe)
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Plan (Tags, tagList)

data Match = All | Any deriving (Eq, Show)
data Membership = Fixed | Following deriving (Eq, Show)
data Cardinality = One | Many deriving (Eq, Show)
data Query = Query !Tags !Match !Membership !Cardinality deriving (Eq, Show)
data Member = Member !Text !Natural deriving (Eq, Ord, Show)
data Binding = Binding !Query !Natural ![Member] deriving (Eq, Show)

members :: Binding -> [Member]
members (Binding _ _ streams) = streams
version :: Binding -> Natural
version (Binding _ v _) = v

data Discovery = Bound !Binding | WaitingForInput | Ambiguous | Stopped | Refresh | Unavailable !Text
  deriving (Eq, Show)

discover :: Query -> Natural -> M.Map Member Tags -> S.Set Member -> Maybe Binding -> Discovery
discover = discoverWith (const Nothing)

-- Check only authorized tag matches. An incompatible input must not silently
-- reduce a many-input query or make a formerly ambiguous query appear unique.
discoverWith :: (Member -> Maybe Text) -> Query -> Natural -> M.Map Member Tags -> S.Set Member
        -> Maybe Binding -> Discovery
discoverWith mismatch query@(Query wanted how membership count) generation catalog allowed previous
  | generation == 0 = Refresh
  | Just (Binding old v _) <- previous, old /= query || generation < v = Refresh
  | Just pin <- previous, membership == Fixed =
      if all (`S.member` allowed) (members pin) then Bound pin else Stopped
  | null matches = WaitingForInput
  | reason:_ <- mapMaybe mismatch matches = Unavailable reason
  | count == One && length matches > 1 = Ambiguous
  | otherwise = Bound (Binding query generation matches)
  where
    requested = S.fromList (tagList wanted)
    accepts present = case how of
      All -> S.isSubsetOf requested present
      Any -> not (S.disjoint requested present)
    matches = [s | (s, ts) <- M.toAscList catalog, S.member s allowed,
                   accepts (S.fromList (tagList ts))]

data Resolution = Same | Replace !Binding | NeedRefresh | Unrelated deriving (Eq, Show)

update :: Binding -> Binding -> Resolution
update current@(Binding q generation _) next@(Binding q' incoming _)
  | q /= q' = Unrelated
  | incoming < generation || current == next = Same
  | incoming /= generation + 1 = NeedRefresh
  | Query _ _ Fixed _ <- q = Same
  | otherwise = Replace next
