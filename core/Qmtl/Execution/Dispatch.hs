{-# LANGUAGE OverloadedStrings #-}
-- | A deterministic recording executor. The only output that may cause a
-- write is a freshly committed Dispatch. Replaying old frames has no effects.
module Qmtl.Execution.Dispatch
  ( State, start, current, mixed, projected, nextAt
  , Fact(..), Side(..), Effect(..), Step(..), transition, replay
  ) where

import Control.Monad (unless,when)
import Data.List (mapAccumL)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Execution.Account
import Qmtl.Execution.Authority hiding (Effect)
import Qmtl.Execution.Context
import Qmtl.Execution.Planner (targetChange)
import Qmtl.Execution.Venue

data Side = Inventory | Outstanding deriving (Eq,Show)

data Partial = Pending !Side !Text !Text !Account deriving (Eq,Show)
data State = State
  { current :: !Account
  , context :: !Environment
  , receipts :: !(M.Map Text Acceptance)
  , partial :: !(Maybe Partial)
  , nextAt :: !Integer
  } deriving (Eq,Show)

data Fact = Change !Change
          | Reserve !Natural !Cut !Submission
          | Send !Natural !Cut !Command
          | Check !Scope !Activity !Cut
          | Resolve !Text !Text !Claim !Cut
          | Transfer !Natural
          | Limit !Natural
          | Release !Natural !Text
          | Response !Notice
          | Accepted !Text !Style
          | Stage !Side !Text !Text !Natural !(Maybe Charge)
          | Finish !Text !Text
          | Target !Text !Natural
          | Inspect deriving (Eq,Show)

data Effect = Stored | NoChange | Blocked !Text | Dispatch !Issued !(Maybe Natural)
            | FillDecision !Text !Text | Proposed !Natural | Awaiting !Side
            deriving (Eq,Show)
data Step = Step !State !Effect deriving (Eq,Show)

start :: Account -> Environment -> State
start a env = State a env M.empty Nothing 0

mixed :: State -> Bool
mixed s = case partial s of Nothing -> False; Just _ -> True

-- Only for diagnostics. Even an inventory-first interruption keeps the full
-- confirmed reservation until both sides of the match have been applied.
projected :: State -> (Natural,Natural)
projected s = case partial s of
  Just (Pending Inventory _ _ staged) -> (used staged,reserved (current s))
  Just (Pending Outstanding _ _ staged) -> (used (current s),reserved staged)
  Nothing -> (used (current s),reserved (current s))

transition :: State -> (Integer,Fact) -> Step
transition s (now,event)
  | now < nextAt s = Step s (Blocked "invalid_time")
  | otherwise = either deny id (apply now advanced event)
  where
    advanced = s {nextAt=now}
    deny reason = Step retained (Blocked reason)
      where
        retained = case event of
          Response (Trade k ident n) -> flag (k,ident) n Nothing
          Response (PricedTrade k ident n terms) -> flag (k,ident) n (Just terms)
          Stage _ k ident n terms -> flag (k,ident) n terms
          _ -> advanced
        -- Finish publishes the staged account. Keep a new dispute across
        -- that transition without booking another fill or firing a trigger.
        flag key n terms = case partial s of
          Nothing -> flagged
          Just (Pending side k ident staged)
            | matchesFill key n terms staged -> advanced
            | otherwise -> flagged {partial=Just (Pending side k ident (dispute key staged))}
          where flagged = advanced {current=dispute key (current s)}

replay :: State -> [(Integer,Fact)] -> [Step]
replay state = snd . mapAccumL step state
  where step s event = let result@(Step next _) = transition s event in (next,result)

apply :: Integer -> State -> Fact -> Either Text Step
apply now s event = case event of
  Inspect -> pure (Step s NoChange)
  Change input -> do
    (updated,result) <- change now input env
    pure (Step s {context=updated} $ case result of
      Recorded -> Stored
      Repeated -> NoChange
      Withheld why -> Blocked why)
  Finish k ident -> case partial s of
    Just (Pending _ original matched staged) | k==original && ident==matched ->
      pure (Step s {current=staged,partial=Nothing} (FillDecision k ident))
    _ -> Left "recovery_required"
  _ | mixed s -> Left "mixed_fill"
  Transfer old -> store (handover old a)
  Limit n -> store (Right (resize n a))
  Release epochNo k -> store (discardUnsent epochNo k a)
  Reserve expected cut request -> do
    preview env now (generation a) (scopeOf request) Exposure cut
    store (reserve expected (expectedEpoch cut) request a)
  Resolve k ident claim cut -> do
    o <- locate k
    preview env now (generation a) (scopeOf (offer o)) Reconciliation cut
    case claim of
      Absent -> pure ()
      Confirm _ _ -> requireActive k
    applyMatch k ident (reconcile (k,ident) claim a)
  Check owner action cut -> case action of
    Inquiry -> inspectGrant owner action cut
    Reconciliation -> inspectGrant owner action cut
    _ -> Left "invalid_action"
  Send expected cut command -> issue expected cut command
  Accepted k style -> case M.lookup k (receipts s) of
    Just prior
      | receiptStyle prior == style -> pure (Step s NoChange)
      | otherwise -> Left "conflict"
    Nothing -> do
      details <- locate k
      when (status details == Closed Rejected) (Left "conflict")
      let storeReceipt receipt state = state {receipts=M.insert k receipt (receipts state)}
      if filled details > 0
        then pure (Step (storeReceipt (afterFill style) s) NoChange)
        else do
          rule <- forOrder details
          receipt <- accepted rule now style
          (updated,result) <- applyNotice (Acknowledged k) a
          pure (Step (storeReceipt receipt s {current=updated}) (applied result))
  Stage side k ident size terms -> do
    (staged,result) <- trade k ident size terms
    case result of
      AppliedFill _ _ -> pure (Step s {partial=Just (Pending side k ident staged)} (Awaiting side))
      Duplicate -> pure (Step s NoChange)
      Changed -> Left "invalid_fill"
  Response (Trade k ident size) -> confirm k ident size Nothing
  Response (PricedTrade k ident size priceFee) -> confirm k ident size (Just priceFee)
  Response notice -> do
    (updated,result) <- applyNotice notice a
    pure (Step s {current=updated} (applied result))
  Target k goal -> do
    o <- locate k
    let owner = scopeOf (offer o)
        owned = purchases owner a
        members = filter ((==owner) . scopeOf . offer) (orderList a)
    when (any unresolved members) (Left "pending_order")
    -- This legacy long-only target has no allocation of opening stock.
    when (any ((==Sale) . direction . offer) members) (Left "missing_attribution")
    pure (Step s (Proposed (targetChange goal owned (sum (map leaves members)))))
  where
    env = context s
    a = current s
    locate k = maybe (Left "recovery_required") Right (order k a)
    forOrder o = let (_,_,_,m) = coordinates (scopeOf (offer o)) in ruleFor env m
    unresolved o = case status o of
      Closed _ -> False
      Live -> False
      _ -> True
    applied Duplicate = NoChange
    applied _ = Stored
    store result = do
      updated <- result
      pure (Step s {current=updated} (if version a==version updated then NoChange else Stored))
    inspectGrant owner action cut = do
      preview env now (generation a) owner action cut
      pure (Step s Stored)
    requireActive k = case M.lookup k (receipts s) of
      Just receipt -> unless (effectiveWhilePending receipt now) (Left "not_active")
      Nothing -> pure ()
    trade k ident size terms = do
      requireActive k
      applyNotice (maybe (Trade k ident size) (PricedTrade k ident size) terms) a
    confirm k ident size terms = applyMatch k ident (trade k ident size terms)
    applyMatch k ident report = do
      (updated,result) <- report
      let effect = case result of
            AppliedFill _ _ -> FillDecision k ident
            _ -> applied result
      pure (Step s {current=updated} effect)
    issue expected cut command = do
      let k = commandOrder command
      o <- locate k
      let owner = scopeOf (offer o)
      (action,wireSize) <- case command of
        Open q -> pure (Exposure,Just (quantity q))
        Cancel _ _ -> do
          case M.lookup k (receipts s) of
            Just receipt -> unless (cancellableAt receipt now) (Left "cancel_restricted")
            Nothing -> pure ()
          pure (Reduction k,Nothing)
        Reprice _ _ _ -> do
          requireActive k
          rules' <- forOrder o
          size <- amendment rules' (filled o) (leaves o)
          pure (Exposure,Just size)
      (grant,proof) <- validate env now (generation a) owner action cut
      (updated,consumption) <- consume grant proof expected command a
      pure (Step s {current=updated} (Dispatch consumption wireSize))
