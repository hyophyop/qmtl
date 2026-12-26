{-# LANGUAGE OverloadedStrings #-}
module PolicyWire (policy) where

import Control.Monad (unless,when)
import Data.Aeson
import Data.Aeson.Types (Parser)
import Data.Text (Text)
import qualified Qmtl.Bar as B
import Qmtl.Control.Review
import Qmtl.Execution.Authority
import StrategyWire (strict,reason)

-- A policy check returns a finding. It has no path to a permit constructor.
policy :: Object -> Parser Value
policy o = do
  strict o ["op","rule","sample"]
  rule <- o .: "rule"
  sample <- o .: "sample"
  finding <- case (rule::Text) of
    "D3" -> close sample
    "D4" -> effect <$> promotion sample
    "D5" -> effect <$> revoke sample
    _ -> fail "unsupported_operation"
  pure (object ["rule" .= rule,"finding" .= finding,"authority" .= False,"trading" .= False])

close :: Value -> Parser Value
close sample = do
  (now,ends,age,rows) <- parseJSON sample
  when (length (ends::[Integer])>1024 || length rows>1024) (fail "buffer_limit")
  let select = maybe B.RequiredClose B.AllowPrevious age
      evidence = [B.Evidence at arrival applied confirmed | (at,arrival,applied,confirmed) <- rows]
      result = B.select select now (B.schedule ends) evidence
  pure (object ["required" .= B.requiredClose result,"visible" .= B.inspected result,
         "outcome" .= either (toJSON . B.failureName) toJSON (B.outcome result)])

promotion :: Value -> Parser Effect
promotion = withObject "institutional" $ \o -> do
  strict o ["evaluation_passed","simulation_passed","author","approver","account","approved_accounts"]
  evaluated <- o .: "evaluation_passed"
  simulated <- o .: "simulation_passed"
  author <- o .: "author"
  requested <- o .: "account"
  approved <- o .: "approved_accounts"
  observed <- o .: "approver"
  review <- case observed of
    Just actor -> Just <$> reason (approval actor approved)
    Nothing | null approved -> pure Nothing
            | otherwise -> fail "invalid_scope"
  let record | not evaluated = EvaluationFailed
             | not simulated = SimulationMissing
             | otherwise = BothPassed
  pure (institutional record author requested review)

revoke :: Value -> Parser Effect
revoke = withObject "revocation" $ \o -> do
  strict o ["committed","applied","expires","guaranteed","max_gap","check","skew"]
  committed <- o .: "committed"
  applied <- o .: "applied"
  untilAt <- o .: "expires"
  now <- o .: "check"
  proven <- o .: "guaranteed"
  gap <- o .: "max_gap"
  skew <- o .: "skew"
  unless (maybe True (>=committed) applied) (fail "invalid_clock")
  let bound = case (proven,gap) of
        (True,Just tolerance) -> Bounded tolerance skew
        _ -> Unproven
  pure (revocation bound (Just committed) applied untilAt now)

effect :: Effect -> Value
effect result = case result of
  Pass -> status "pass" Null
  Block why -> status "block" (String why)
  Hold why -> status "hold" (String why)
  where
    status verdict why = object ["decision" .= (verdict::Text),"reason" .= why]
