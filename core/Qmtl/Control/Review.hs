{-# LANGUAGE OverloadedStrings #-}
-- | The D4 institutional gate, shared by diagnostics and lifecycle review.
-- Passing the gate neither writes a decision nor authorizes an order.
module Qmtl.Control.Review
  ( Record(..), Approval, approval, institutional, approvedBy, accounts ) where

import qualified Data.Set as S
import Data.Text (Text)
import Qmtl.Strategy.Definition (validName)
import Qmtl.Execution.Authority (Effect(..))

data Record = EvaluationFailed | SimulationMissing | BothPassed
  deriving (Eq,Show)

data Approval = Approval !Text !(S.Set Text) deriving (Eq,Show)

approval :: Text -> [Text] -> Either Text Approval
approval actor allowed
  | not (validName actor) || null allowed || not (all validName allowed)
    || S.size approved /= length allowed = Left "invalid_scope"
  | otherwise = Right (Approval actor approved)
  where approved = S.fromList allowed

approvedBy :: Approval -> Text
approvedBy (Approval name _) = name

accounts :: Approval -> S.Set Text
accounts (Approval _ xs) = xs

institutional :: Record -> Text -> Text -> Maybe Approval -> Effect
institutional record author requested review
  | not (validName author && validName requested) = Block "invalid_scope"
  | record==EvaluationFailed = Block "evaluation_failed"
  | record==SimulationMissing = Block "simulation_required"
  | Just evidence <- review =
      if approvedBy evidence==author then Block "self_approval"
      else if S.notMember requested (accounts evidence) then Block "outside_approval"
      else Pass
  | otherwise = Block "missing_approval"
