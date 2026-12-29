{-# LANGUAGE OverloadedStrings #-}
-- | Physical placement is deliberately absent from execution identity.
-- Build digests and resolved source versions come from the deployment owner.
module Qmtl.Placement.Identity
  ( Context, context, Work(..), SourceVersion, sourceVersion, validateInputs, Lineage, pin, extend, Snapshot, snapshot
  , Rights(..), Access(..), Eligibility, reuse, recompute, deliver, subscribers
  , Accounted(..), compareSubscription
  ) where

import Control.Monad (foldM,unless)
import qualified Data.Map.Strict as M
import qualified Data.Set as S
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Strategy.Definition (validName)

data Context = Context !Text !Text !Text !Text !Integer !Text !Natural
  deriving (Eq,Ord,Show)

context :: Text -> Text -> Text -> Text -> Integer -> Text -> Natural -> Either Text Context
context graph artifact world domain asOf partition schema
  | not (all validName [graph,artifact,world,domain,partition]) || schema==0 = Left "invalid_identity"
  | otherwise = Right (Context graph artifact world domain asOf partition schema)

data Work = Immutable | PrivateState deriving (Eq,Show)
data SourceVersion = Input !Text !Natural !Natural !Text deriving (Eq,Ord,Show)

sourceVersion :: Text -> Natural -> Natural -> Text -> Either Text SourceVersion
sourceVersion name version position digest
  | not (validName name && validName digest) || version==0 || position==0 = Left "invalid_lineage"
  | otherwise = Right (Input name version position digest)

validateInputs :: [SourceVersion] -> Either Text ()
validateInputs inputs =
  let keys = [(name,position) | Input name _ position _ <- inputs]
  in unless (not (null keys) && length keys==S.size (S.fromList keys)) (Left "invalid_lineage")

-- Positions are immutable within a source revision. A rolling window
-- may leave and later revisit a position. Retain the original fingerprint.
newtype Lineage = Lineage (M.Map (Text,Natural,Natural) Text)
pin :: [[SourceVersion]] -> Either Text Lineage
pin = remember (Lineage M.empty) . concat

extend :: [SourceVersion] -> [SourceVersion] -> Lineage -> Either Text Lineage
extend before after ledger = do
  let keys xs = S.fromList [(name,version) | Input name version _ _ <- xs]
  unless (keys before==keys after) (Left "review_required")
  remember ledger after

remember :: Lineage -> [SourceVersion] -> Either Text Lineage
remember = foldM check
  where
    check original@(Lineage known) (Input name version position digest) =
      let key = (name,version,position)
      in case M.lookup key known of
        Nothing -> Right (Lineage (M.insert key digest known))
        Just prior | prior==digest -> Right original
                   | otherwise -> Left "lineage_conflict"

data Snapshot = Snapshot !Context ![SourceVersion] !Integer !Natural !Work deriving (Eq,Show)

snapshot :: Context -> [SourceVersion] -> Integer -> Natural -> Work -> Either Text Snapshot
snapshot c@(Context _ _ _ _ asOf _ _) inputs observed order work = do
  validateInputs inputs
  unless (observed<=asOf && order>0) (Left "invalid_lineage")
  -- The order within the resolved observation vector is significant.
  pure (Snapshot c inputs observed order work)

-- Reading a published value, reading a raw source and permission to run
-- the executable are independent. No missing capability can be inferred.
data Rights = NoAccess | PublicationOnly | SourceOnly | ComputeOnly
            | PublicationAndSource | PublicationAndCompute | SourceAndCompute | Both
  deriving (Eq,Show)
data Access = Access !Text !Rights !Snapshot deriving (Eq,Show)
data Eligibility = Eligible !Snapshot ![Text] deriving (Eq,Show)

subscribers :: Eligibility -> [Text]
subscribers (Eligible _ readers) = readers

recompute :: Access -> Either Text ()
recompute (Access _ _ (Snapshot _ _ _ _ PrivateState)) = Left "private_state"
recompute (Access _ rights _)
  | rights==Both || rights==SourceAndCompute = Right ()
  | otherwise = Left "recompute_forbidden"

reuse :: Access -> [Access] -> Either Text Eligibility
reuse producer@(Access _ _ snap) readers = do
  recompute producer
  let ids = [name | Access name _ _ <- readers]
  unless (not (null ids) && length ids==S.size (S.fromList ids) && all validName ids)
    (Left "invalid_identity")
  let result = Eligible snap ids
  mapM_ (deliver result) readers
  pure result

deliver :: Eligibility -> Access -> Either Text ()
deliver (Eligible original members) (Access name rights resolved)
  | name `notElem` members || rights `notElem` [PublicationOnly,PublicationAndSource,PublicationAndCompute,Both] = Left "read_revoked"
  | resolved/=original = Left "different_lineage"
  | otherwise = Right ()

-- The producer exists independently of this decision. Include its cost in
-- both alternatives and keep the one-reader marginal spend visible.
data Accounted = Accounted !Natural !Natural deriving (Eq,Show)

compareSubscription :: Eligibility -> Access -> Natural -> Natural -> Natural -> Natural
         -> (Either Text Accounted, Either Text Accounted)
compareSubscription group reader producerCost delivery storage local =
  (cost (delivery+storage) <$ deliver group reader, cost local <$ recompute reader)
  where cost incremental = Accounted incremental (producerCost+incremental)
