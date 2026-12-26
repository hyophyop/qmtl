{-# LANGUAGE OverloadedStrings #-}
module Budget (tests) where

import Control.Monad (forM_, forM)
import Data.Aeson (Object)
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Execution.Account as A
import Qmtl.Execution.Authority
import Qmtl.Portfolio.Budget
import Support

outcome :: Either Text a -> Text
outcome = either id (const "granted")

proof :: Integer -> Natural -> Evidence
proof t e = Evidence t t e True True True (Just Process) Process True

grant :: Scope -> Activity -> Permit
grant s purpose' = Permit s purpose' 1 20 (Bounded 20 0) Nothing Nothing

allocateNext :: Pool -> Scope -> Natural -> Either Text (Pool,Window)
allocateNext p s q = allocate (revision p) (generation p) s 1 12 q p

tests :: IO ()
tests = do
  (input,expected) <- fixture "delegation"
  [a,b] <- field input "scope" >>= mapM (\(w,s,k,m) -> must (scope w s k m))
  n <- field input "limit"
  initial <- must (pool "desk" n [a,b])
  checkRecovery input expected a b initial
  checkDesk input expected
  checkExtend a b initial
  checkGrid a b n

checkRecovery :: Object -> Object -> Scope -> Scope -> Pool -> IO ()
checkRecovery input expected a b initial = do
  r <- field input "recovery"
  [now,expiry,late] <- field r "at"
  amount <- field r "line"
  bound <- field r "lease_until"
  locked <- field r "locked"
  q <- field r "fill"
  terms <- field r "retry"
  (charged,cell) <- must (allocate 0 1 a 1 bound amount initial)
  field expected "open_available" >>= expect "charge full line before use" (available charged)
  request <- must (A.buy "original" a 4 locked)
  field expected "lease_checks" >>= checkSeries "expiry inclusive"
    [outcome (lock 0 1 t request cell) | t <- [now,expiry,late]]
  other <- must (A.buy "original" b 4 locked)
  field expected "scope_error" >>= expect "isolation" (outcome (lock 0 1 now other cell))
  held <- must (lock 0 1 now request cell)
  let send t = issue (grant a Exposure) (proof t 1) 1 (A.Open request) held
  expect "lease expires after reserve" "expired" (outcome (send expiry))
  (sent,_) <- must (send now)
  expect "lost response" "unreconciled" (outcome (seal (freeze sent)))
  expect "sent cannot release" "recovery_required" (outcome (discardUnsent "original" sent))
  -- A restart can replay an order inside its window. It never reallocates
  -- that window upstream until the previous owner has supplied its cut.
  restored <- must (lock 0 1 now request cell >>= \w ->
    fst <$> issue (grant a Exposure) (proof now 1) 1 (A.Open request) w)
  expect "before takeover" sent restored
  successor <- must (advance 1 charged)
  field expected "old_epoch" >>= expect "no stale proposal" (outcome (lock 2 2 now request restored))
  expect "no transfer" "unreconciled" (outcome (allocateNext successor a 0))
  expect "other market waits" "insufficient_limit" (outcome (allocateNext successor b 1))
  let stopped = freeze restored
  expect "withdrawn" "revoked" (outcome (lock 2 1 now request stopped))
  (cancelling,_) <- must (issue (grant a (Reduction "original")) (proof late 1)
                                 (localVersion stopped) (A.Cancel "K" "original") stopped)
  (filled,_) <- must (observe (A.Trade "original" "F" q) cancelling)
  (duplicate,update) <- must (observe (A.Trade "original" "F" q) filled)
  expect "same fill again" (filled,A.Duplicate) (duplicate,update)
  mid <- field expected "after_fill"
  field mid "pending" >>= expect "remaining" (pending filled)
  field mid "used" >>= expect "trade" (used filled)
  field mid "available_parent" >>= expect "parent before return" (available successor)
  field expected "early_reclaim" >>= expect "incomplete" (outcome (seal filled))
  (final,_) <- must (observe (A.CancelFinal "K" q) filled)
  receipt <- must (seal final)
  cleared <- must (reclaim receipt successor)
  must (reclaim receipt cleared) >>= expect "idempotent" cleared
  end <- field expected "after_reconciliation"
  field end "pending" >>= expect "confirmed cancel" (pending final)
  field end "used" >>= expect "final trade" (spent cleared)
  field end "available_parent" >>= expect "actual release" (available cleared)
  field expected "next_epoch" >>= checkSeries "next epoch" [outcome (allocateNext cleared b n) | n <- terms]
  (again,installed) <- must (allocateNext cleared a (available cleared))
  field expected "old_epoch" >>= expect "delayed request" (outcome (lock 0 1 late request installed))
  expect "fully charged" 0 (available again)
  must (reclaim receipt again) >>= expect "late return cannot release next grant" again

checkDesk :: Object -> Object -> IO ()
checkDesk input expected = do
  desk <- field input "desk"
  [a,b] <- field desk "accounts" >>= mapM (\name -> must (scope "W" "A" name "X"))
  [x,y] <- field desk "requests"
  base <- field desk "limit" >>= \n -> must (pool "desk" n [a,b])
  results <- forM [(a,x,b,y),(b,y,a,x)] $ \(owner,n,second,m) -> do
    (first,_) <- must (allocateNext base owner n)
    expect "version" "reservation_conflict" (outcome (allocate 0 1 second 1 12 m first))
    expect "desk" "insufficient_limit" (outcome (allocateNext first second m))
    -- Failover alone cannot make the same six units available.
    next <- must (advance 1 first)
    expect "desk after failover" "insufficient_limit" (outcome (allocateNext next second m))
    pure [if k==owner then committed first else 0 | k <- [a,b]]
  field expected "desk" >>= expect "both orders" results

checkExtend :: Scope -> Scope -> Pool -> IO ()
checkExtend a b base = do
  (p,cell) <- must (allocateNext base a 3)
  foreignDesk <- must (pool "separate" (available base) [a,b])
  (_,other) <- must (allocateNext foreignDesk a 3)
  unrelated <- must (seal (freeze other))
  expect "other parent" "recovery_required" (outcome (reclaim unrelated p))
  (q,_) <- must (allocateNext p b 1)
  expect "stale" "reservation_conflict" (outcome (extend (revision p) 1 2 4 cell q))
  (z,extended) <- must (extend (revision q) 1 2 4 cell q)
  expect "extended" (0,4) (available z,limit extended)
  expect "old grant" "recovery_required" (outcome (extend (revision z) 1 2 4 cell z))
  early <- must (seal (freeze cell))
  expect "old cut" "recovery_required" (outcome (reclaim early z))
  expect "freeze blocks top up" "revoked" (outcome (extend (revision q) 1 2 4 (freeze cell) q))
  expect "no rewind" "recovery_required" (outcome (extend (revision z) 1 1 5 extended z))

checkGrid :: Scope -> Scope -> Natural -> IO ()
checkGrid a b n = do
  forM_ [0..n] $ \x -> forM_ [0..n-x] $ \y -> do
    base <- must (pool "desk" n [a,b])
    (one,left) <- must (allocateNext base a x)
    (both,right) <- must (allocateNext one b y)
    forM_ [1..n+1] $ \u -> forM_ [1..n+1] $ \v -> do
      let attempt k owner r window = do
            o <- must (A.buy k owner 1 r)
            pure (either (const window) id (lock 0 1 1 o window))
      first <- attempt "X" a u left
      second <- attempt "Y" b v right
      expect "local cap" (if u<=x then u else 0, if v<=y then v else 0) (pending first,pending second)
      expect "parent remains charged" n (available both + x+y)
      expect "conserved" True (available both + pending first + pending second <= n)
