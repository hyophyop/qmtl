{-# LANGUAGE OverloadedStrings #-}
-- | Capacity in common risk units. An external owner publishes a local
-- window once, serializes its history and durably fences it before reporting
-- a return. The parent cannot free an allocation on timeout or failover.
module Qmtl.Portfolio.Budget
  ( Pool, pool, advance, revision, available, generation, spent, committed
  , Window, line, limit, localVersion, pending, used, allocate, extend
  , lock, issue, discardUnsent, observe, freeze, Return, seal, reclaim
  ) where

import Control.Monad (unless, when)
import qualified Data.Map.Strict as M
import qualified Data.Set as S
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Execution.Account as A
import Qmtl.Execution.Authority
import Qmtl.Strategy.Definition (validName)

data Line = Line !Text !Scope !Natural !Integer !Natural deriving (Eq,Show)
data Return = Return !Line !Natural !Natural deriving (Eq,Show)
data Balance = Held !Line | Settled !Return deriving (Eq,Show)
data Pool = Pool !Text !Natural !(S.Set Scope) !Natural !Natural
                 !(M.Map (Scope,Natural) Balance) deriving (Eq,Show)

pool :: Text -> Natural -> [Scope] -> Either Text Pool
pool ident total owners
  | not (validName ident) || null owners || S.size permitted /= length owners = Left "invalid_scope"
  | otherwise = Right (Pool ident total permitted 1 0 M.empty)
  where permitted = S.fromList owners

advance :: Natural -> Pool -> Either Text Pool
advance old (Pool ident total permitted e v balances)
  | old/=e = Left "ownership_lost"
  | otherwise = Right (Pool ident total permitted (e+1) (v+1) balances)

revision, generation, spent, committed, available :: Pool -> Natural
revision (Pool _ _ _ _ v _) = v
generation (Pool _ _ _ e _ _) = e
spent (Pool _ _ _ _ _ m) = sum [q | Settled (Return _ _ q) <- M.elems m]
committed (Pool _ _ _ _ _ m) = sum [q | Held (Line _ _ _ _ q) <- M.elems m]
available fund@(Pool _ total _ _ _ _) = total - spent fund - committed fund

data Phase = Running | Frozen deriving (Eq,Show)
data Window = Window !Line !Phase !Integer !A.Account deriving (Eq,Show)

line :: Window -> (Scope,Natural,Integer)
line (Window (Line _ owner e end _) _ _ _) = (owner,e,end)

limit, localVersion, pending, used :: Window -> Natural
limit (Window (Line _ _ _ _ q) _ _ _) = q
localVersion (Window _ _ _ a) = A.version a
pending (Window _ _ _ a) = A.reserved a
used (Window _ _ _ a) = A.used a

check :: Natural -> Natural -> Pool -> Either Text ()
check expected ownerEpoch fund = do
  unless (ownerEpoch==generation fund) (Left "ownership_lost")
  unless (expected==revision fund) (Left "reservation_conflict")

-- A zero line is allowed. It starts without spending power and needs a
-- successful extension to make a non-empty reservation.
allocate :: Natural -> Natural -> Scope -> Integer -> Integer -> Natural
         -> Pool -> Either Text (Pool,Window)
allocate expected e owner now end amount fund@(Pool ident total permitted _ v m) = do
  check expected e fund
  unless (S.member owner permitted) (Left "wrong_scope")
  when (now>=end) (Left "expired")
  when (amount>available fund) (Left "insufficient_limit")
  when (M.member (owner,e) m) (Left "request_conflict")
  when (any outstanding (M.elems m)) (Left "unreconciled")
  let (_,_,name,_) = coordinates owner
      grant = Line ident owner e end amount
  a <- A.account name amount
  pure (Pool ident total permitted e (v+1) (M.insert (owner,e) (Held grant) m),
        Window grant Running now a)
  where
    outstanding (Held (Line _ old _ _ _)) = owner==old
    outstanding (Settled _) = False

active :: Integer -> Natural -> Window -> Either Text ()
active now epochNo (Window (Line _ _ e untilAt _) phase previous _) = do
  unless (epochNo==e) (Left "ownership_lost")
  when (now<previous) (Left "recovery_required")
  when (phase==Frozen) (Left "revoked")
  when (now>=untilAt) (Left "expired")

-- The requested amount is a new total. An outdated local line cannot
-- install or replay an increment.
extend :: Natural -> Natural -> Integer -> Natural -> Window -> Pool
       -> Either Text (Pool,Window)
extend expected e now target w@(Window original _ _ a)
    fund@(Pool ident total permitted _ v m) = do
  check expected e fund
  active now e w
  let (owner,_,end) = line w
      next = Line ident owner e end target
  unless (M.lookup (owner,e) m==Just (Held original)) (Left "recovery_required")
  when (target<=limit w) (Left "invalid_limit")
  when (target-limit w>available fund) (Left "insufficient_limit")
  pure (Pool ident total permitted e (v+1) (M.insert (owner,e) (Held next) m),
        Window next Running now (A.resize target a))

-- A local reservation has no parent read or write. The owner must supply
-- the epoch from the installed lease, never the order's claimed authority.
lock :: Natural -> Natural -> Integer -> A.Submission -> Window -> Either Text Window
lock expected e now order w@(Window grant phase _ a) = do
  active now e w
  let (owner,_,_) = line w
  unless (A.scopeOf order==owner) (Left "wrong_scope")
  next <- A.reserve expected (A.generation a) order a
  pure (Window grant phase now next)

-- The lease generation and the nested account version are independent.
-- Check the external epoch before projecting the grant into this account.
issue :: Permit -> Evidence -> Natural -> A.Command -> Window
      -> Either Text (Window,A.Issued)
issue permit proof expected cmd w@(Window grant phase previous a) = do
  let now = checkAt proof
      (owner,e,_) = line w
  unless (holder permit==owner) (Left "wrong_scope")
  unless (epoch permit==e && currentEpoch proof==e) (Left "ownership_lost")
  when (now<previous) (Left "recovery_required")
  case cmd of
    A.Cancel _ _ -> pure ()
    _ -> active now e w
  (next,issued) <- A.consume (permit {epoch=A.generation a})
                    (proof {currentEpoch=A.generation a}) expected cmd a
  pure (Window grant phase now next,issued)

discardUnsent :: Text -> Window -> Either Text Window
discardUnsent ident (Window grant phase previous a) =
  Window grant phase previous <$> A.discardUnsent (A.generation a) ident a

observe :: A.Notice -> Window -> Either Text (Window,A.Update)
observe notice (Window grant phase previous a) = do
  (next,update) <- A.applyNotice notice a
  pure (Window grant phase previous next,update)

freeze :: Window -> Window
freeze (Window grant _ previous a) = Window grant Frozen previous a

-- This receipt exists only once the local writer is fenced and all
-- original orders have been resolved. A delayed fill remains chargeable.
seal :: Window -> Either Text Return
seal w@(Window grant phase _ _)
  | phase/=Frozen || pending w/=0 = Left "unreconciled"
  | otherwise = Right (Return grant (localVersion w) (used w))

reclaim :: Return -> Pool -> Either Text Pool
reclaim receipt@(Return original@(Line _ owner old _ _) _ _) fund@(Pool ident total permitted e v m) =
  case M.lookup (owner,old) m of
    Just (Held grant) | original==grant ->
      Right (Pool ident total permitted e (v+1) (M.insert (owner,old) (Settled receipt) m))
    Just (Settled previous) | previous==receipt -> Right fund
    _ -> Left "recovery_required"
