{-# LANGUAGE OverloadedStrings #-}
-- | Recording-only World limits. The executor keeps its own final veto.
module Qmtl.Control.Risk
  ( Exposure, exposure, Attempt(..), Executor(..), Finding(..), check
  ) where

import Control.Monad (unless,when)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Control.Campaign as C
import qualified Qmtl.Execution.Authority as A
import Qmtl.Strategy.Definition (validName)

data Order = Open !Natural | Cancelling deriving (Eq,Show)
-- A pending cancellation still consumes the entire remaining quantity.
data Exposure = Exposure !Natural !Natural !(M.Map Text Order) deriving (Eq,Show)

exposure :: Natural -> Natural -> [(Text,Natural,Bool)] -> Either Text Exposure
exposure charged owned orders = do
  let used=owned+sum [n | (_,n,_) <- orders]
      targets=M.fromList [(k,if closing then Cancelling else Open n) | (k,n,closing)<-orders]
  unless (all (\(k,n,_) -> validName k && n>0) orders && M.size targets==length orders)
    (Left "invalid_order")
  when (used>charged) (Left "outside_approval")
  pure (Exposure charged (charged-used) targets)

data Attempt = Increase !Natural | Reduce !Text !Natural | Inquiry | Reconcile
             | RecordBatch deriving (Eq,Show)
data Executor = Executor { channel :: !Bool, prior :: !Bool, recoverable :: !Bool }
  deriving (Eq,Show)
data Finding = Finding
  { remaining :: !Natural, deadline :: !Integer, admitted :: !A.Effect, final :: !A.Effect
  } deriving (Eq,Show)

purpose :: Attempt -> (A.Activity,Integer)
purpose attempt = case attempt of
  Increase _ -> (A.Exposure,1)
  RecordBatch -> (A.Exposure,1)
  Reduce target _ -> (A.Reduction target,2)
  Inquiry -> (A.Inquiry,3)
  Reconcile -> (A.Reconciliation,4)

admit :: C.Decision -> Exposure -> Attempt -> A.Effect
admit d (Exposure charged free orders) attempt = case attempt of
  Increase n -> expose (n>0 && n<=free)
  -- The reviewed peak already includes the opening position and earlier
  -- orders. Adding it to current use would charge the prefix twice.
  RecordBatch -> expose (C.demand (C.proposal d)<=charged)
  Reduce k n -> case M.lookup k orders of
    Nothing -> A.Block "invalid_order"
    Just Cancelling -> A.Hold "cancel_pending"
    Just (Open left) -> size (n>0 && n<=left)
  Inquiry -> A.Pass
  Reconcile -> A.Pass
  where
    size ok = if ok then A.Pass else A.Block "outside_approval"
    expose ok
      | Just why <- C.reason d = A.Hold why
      | not (C.allowed d) = A.Hold "pending_input"
      | otherwise = size (C.approvedLimit d==Just charged && ok)

check :: C.Decision -> Text -> Exposure -> Integer -> Attempt -> Executor -> Either Text Finding
check d run book@(Exposure _ free _) start attempt executor = do
  owner <- A.scope "paper" run (C.account (C.proposal d)) "X"
  let at=C.now (C.environment d)
  when (start<0 || start>at) (Left "invalid_clock")
  let (action,seconds)=purpose attempt
      budget=seconds*1000000000
      end=start+budget
      stop=case (action,C.approvedUntil d) of
        (A.Exposure,Just expiry) -> min end (expiry-1)
        _ -> end
      world=admit d book attempt
      -- World and final check share the same recording owner and clock.
      -- This local bound is never exported to a live adapter.
      policy=A.Bounded (fromInteger budget+1) 0
      permission=A.Permit owner action (C.revision d) (stop+1) policy Nothing Nothing
      recovery=if recoverable executor then Just A.Process else Nothing
      evidence=A.Evidence at stop (C.revision d) True True (channel executor)
                 recovery A.Process (prior executor)
      outcome=case world of
        A.Pass -> A.authorize owner action permission evidence
        denied -> denied
  pure (Finding free stop world outcome)
