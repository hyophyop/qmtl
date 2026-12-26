{-# LANGUAGE OverloadedStrings #-}
-- | A unit-risk recording ledger for the same-side, same-price mandate.
-- Separate orders are the control. A joint venue must prove the additional
-- capabilities at admission. No constructor here can issue a live order.
module Qmtl.Execution.Joint
  ( Route(..), Admission(..), Ledger, begin, Transition(..), Result(..), Instruction(..), Adjustment(..)
  , step, allocation, available, revision, version, priorityLost, gap, state, blocked
  , ownerFor, boundary
  ) where

import Control.Monad (unless,when)
import qualified Data.Map.Strict as M
import qualified Data.Set as S
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Execution.Authority
import qualified Qmtl.Portfolio.Allocation as A
import Qmtl.Strategy.Definition (validName)

data Route = Separate | Reduce | CancelAll deriving (Eq,Show)
data Admission = Admission
  { confirmedBoundary :: !Bool, conditionalLeaves :: !Bool
  , preservesPriority :: !Bool, acceptsLoss :: !Bool, canReduce :: !Bool }
  deriving (Eq,Show)

data Adjustment = CancelOne !Text | CancelEverything
                | Shrink !Natural !Natural !Natural deriving (Eq,Show)
data Instruction = Adjust !Adjustment | Reopen !Text !Natural
  deriving (Eq,Show)
data Request = Pending !Text !Adjustment !Text deriving (Eq,Show)
data Phase = Standing | Awaiting !Request | Uncertain !Request
           | Withdrawn | Proposed !Text !Natural
  deriving (Eq,Show)
data Result = NoSend | Duplicate | Reconcile | Attributed !(M.Map Text Natural)
            | Dispatch !Text !Instruction deriving (Eq,Show)
data Transition
  = Fill !Text !Text !Natural
  | Revoke !Text
  | RequestReduction !Text !Text !Permit !Evidence
  | LoseReply !Text
  | Resolve !Text !Natural !Bool
  | Repropose !Text !Natural
  | Submit !Text !Permit !Evidence deriving (Eq,Show)

-- An original order ID names a separate owner or the shared pool. A new
-- order after full cancellation has a distinct, permanently recorded ID.
data Source = Initial !Route | Reissued !Text !Text !Natural deriving (Eq,Show)
data Ledger = Ledger
  { source :: !Source, pool :: !Scope, limit :: !Natural, allocation :: !A.Allocation
  , phase :: !Phase, blocked :: !(S.Set Text), moment :: !Integer
  , revision :: !Natural, version :: !Natural
  , trades :: !(M.Map (Text,Text) Natural), commands :: !(S.Set Text)
  , resolved :: !(M.Map Text (Natural,Bool)), loss :: !(Maybe (Integer,Maybe Integer))
  } deriving (Eq,Show)

begin :: Admission -> Route -> Scope -> Natural -> Natural -> [(Text,Natural)] -> Either Text Ledger
begin caps selection shared total rule orders = do
  unless (canReduce caps) (Left "forbidden")
  unless (selection==Separate || confirmedBoundary caps) (Left "unqualified")
  case selection of
    Reduce -> unless (conditionalLeaves caps && preservesPriority caps) (Left "unqualified")
    CancelAll -> unless (acceptsLoss caps) (Left "unqualified")
    Separate -> pure ()
  slots <- A.allocate rule orders
  let (_,ident,_,_) = coordinates shared
  when (ident `elem` A.scope slots) (Left "invalid_scope")
  when (A.pending slots>total) (Left "insufficient_limit")
  pure (Ledger (Initial selection) shared total slots Standing S.empty 0 1 0 M.empty
        (S.fromList (ident:A.scope slots)) M.empty Nothing)

available :: Ledger -> Natural
available b = limit b-A.consumed (allocation b)-A.pending (allocation b)

priorityLost :: Ledger -> Bool
priorityLost = maybe False (const True) . loss

gap :: Ledger -> Maybe Integer
gap b = case loss b of
  Nothing -> Just 0
  Just (_,Nothing) -> Nothing
  Just (start,Just end) -> Just (end-start)

state :: Ledger -> Text
state b = case phase b of
  Standing -> case source b of
    Initial _ -> "standing"
    Reissued {} -> "reopened"
  Awaiting _ -> "pending"
  Uncertain _ -> "reconcile"
  Withdrawn -> "cancelled"
  Proposed _ _ -> "proposed"


route :: Ledger -> Route
route b = case source b of
  Initial agreed -> agreed
  Reissued {} -> Separate

poolId :: Ledger -> Text
poolId b = let (_,ident,_,_) = coordinates (pool b) in ident

ownerFor :: Ledger -> Text -> Either Text Scope
ownerFor b name = do
  unless (name `elem` A.scope (allocation b) || name==poolId b) (Left "wrong_scope")
  let (world,_,account,market) = coordinates (pool b)
  scope world name account market

boundary :: Ledger -> Text -> Either Text Natural
boundary b name
  | Reissued owner _ base <- source b = do
      unless (owner==name) (Left "wrong_scope")
      total <- maybe (Left "wrong_scope") Right (M.lookup name (A.attribution (allocation b)))
      pure (total-base)
  | route b==Separate =
      maybe (Left "wrong_scope") Right (M.lookup name (A.attribution (allocation b)))
  | otherwise = pure (A.consumed (allocation b))

gate :: Scope -> Activity -> Integer -> Permit -> Evidence -> Either Text ()
gate owner activity at permission evidence = do
  unless (checkAt evidence==at) (Left "invalid_time")
  case authorize owner activity permission evidence of
    Pass -> pure ()
    Hold why -> Left why
    Block why -> Left why

fresh :: Ledger -> Text -> Either Text ()
fresh b ident = do
  unless (validName ident) (Left "invalid_order")
  when (S.member ident (commands b)) (Left "already_consumed")

step :: Integer -> Transition -> Ledger -> Either Text (Ledger,Result)
step at change b = do
  when (at<moment b) (Left "invalid_time")
  (after,selected) <- transition at change b
  let v = if after==b then version b else version b+1
  pure (after {version=v,moment=at},selected)

transition :: Integer -> Transition -> Ledger -> Either Text (Ledger,Result)
transition at change b = case change of
  Fill order ident amount -> do
    unless (validName ident && amount>0) (Left "invalid_fill")
    case M.lookup (order,ident) (trades b) of
      Just n | amount==n -> pure (b,Duplicate)
             | otherwise -> Left "conflict"
      Nothing -> do
        (next,applied) <- case source b of
          Reissued participant key _
            | order==key -> A.individually participant amount slots
            | otherwise -> Left "recovery_required"
          _ | route b==Separate -> A.individually order amount slots
            | order==poolId b -> A.advance amount slots
            | otherwise -> Left "wrong_scope"
        pure (b {allocation=next,trades=M.insert (order,ident) amount (trades b)},Attributed applied)
  Revoke name -> do
    _ <- A.capacity name slots
    let next = case phase b of
          Proposed participant _ | participant==name -> Withdrawn
          stage -> stage
    pure (b {blocked=S.insert name (blocked b),phase=next},NoSend)
  RequestReduction key name permit evidence -> do
    fresh b key
    unless (phase b==Standing) (Left "pending_order")
    unless (name `S.member` blocked b) (Left "wrong_scope")
    size <- A.capacity name slots
    when (size==0) (Left "invalid_size")
    let target = case source b of
          Initial Separate -> name
          Initial _ -> poolId b
          Reissued _ original _ -> original
    owner <- ownerFor b (if route b==Separate then name else poolId b)
    gate owner (Reduction target) at permit evidence
    let command = case route b of
          Separate -> CancelOne name
          Reduce -> Shrink (revision b) (A.pending slots) (A.pending slots-size)
          CancelAll -> CancelEverything
    issue key (Adjust command) (Awaiting (Pending key command name))
  LoseReply key -> case phase b of
    Awaiting pending@(Pending ident _ _) | key==ident -> pure (b {phase=Uncertain pending},Reconcile)
    Uncertain (Pending ident _ _) | key==ident -> pure (b,Reconcile)
    _ -> Left "wrong_scope"
  Resolve key filled accepted -> case M.lookup key (resolved b) of
    Just old | old==(filled,accepted) -> pure (b,Duplicate)
             | otherwise -> Left "conflict"
    Nothing -> do
      Pending ident command name <- case phase b of
        Uncertain request -> pure request
        Awaiting request -> pure request
        _ -> Left "recovery_required"
      actual <- boundary b name
      unless (key==ident && actual==filled) (Left "recovery_required")
      let recorded=b {resolved=M.insert key (filled,accepted) (resolved b),phase=Standing}
          close owners result = do
            released <- A.release owners slots
            pure (result {allocation=released,revision=revision b+1},NoSend)
      if not accepted then pure (recorded,NoSend) else case command of
        Shrink rev prior wanted -> do
          n <- A.capacity name slots
          unless (revision b==rev && A.pending slots==prior && prior==wanted+n)
            (Left "recovery_required")
          close [name] recorded
        CancelOne target -> close [target] recorded
        CancelEverything -> close (A.scope slots) recorded {phase=Withdrawn,loss=Just (at,Nothing)}
  Repropose name target -> do
    unless (phase b==Withdrawn) (Left "pending_order")
    when (S.member name (blocked b)) (Left "revoked")
    unless (M.lookup name (A.original slots)==Just target) (Left "wrong_scope")
    done <- maybe (Left "wrong_scope") Right (M.lookup name (A.attribution slots))
    unless (done<target) (Left "invalid_size")
    pure (b {phase=Proposed name (target-done)},NoSend)
  Submit key permit evidence -> do
    fresh b key
    (name,size) <- case phase b of
      Proposed participant n -> pure (participant,n)
      _ -> Left "pending_order"
    when (S.member name (blocked b)) (Left "revoked")
    when (size>available b) (Left "insufficient_limit")
    owner <- ownerFor b name
    reserved <- A.reopen name size slots
    gate owner Exposure at permit evidence
    base <- maybe (Left "wrong_scope") Right (M.lookup name (A.attribution slots))
    (next,chosen) <- issue key (Reopen name size) Standing
    let untilNow (start,_) = (start,Just at)
    pure (next {allocation=reserved,source=Reissued name key base,loss=fmap untilNow (loss b)},chosen)
  where
    slots=allocation b
    issue key command next =
      pure (b {commands=S.insert key (commands b),phase=next},Dispatch key command)
