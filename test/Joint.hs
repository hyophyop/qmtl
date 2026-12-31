{-# LANGUAGE OverloadedStrings #-}
module Joint (tests) where

import Control.Monad (forM, forM_)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Execution.Authority
import Qmtl.Execution.Joint
import qualified Qmtl.Portfolio.Allocation as A
import Support

caps :: Admission
caps = Admission True True True True True

grant :: Scope -> Activity -> Permit
grant s a = Permit s a 1 100 (Bounded 100 0) Nothing Nothing

proof :: Integer -> Evidence
proof now = Evidence now now 1 True True True (Just Process) Process True

balances :: Ledger -> [Natural]
balances ledger =
  let slots=allocation ledger
  in map (A.attribution slots M.!) ["A","B"]++
     map (A.reservations slots M.!) ["A","B"]++[available ledger]

apply :: Integer -> Transition -> Ledger -> IO Ledger
apply t event book = fst <$> must (step t event book)

tests :: IO ()
tests = do
  (input,expected) <- fixture "joint_order"
  orders <- field input "orders"
  limit <- field input "limit"
  rule <- field input "rule"
  revoke <- field input "revoke" :: IO Text
  s <- must (scope "W" "joint" "cash" "X")
  a <- must (scope "W" "A" "cash" "X")
  b <- must (scope "W" "B" "cash" "X")
  let start policy path=begin policy path s limit rule orders
      own path = if path==Separate then b else s
      request t key path =
        let target = if path==Separate then revoke else "joint"
        in RequestReduction key revoke (grant (own path) (Reduction target)) (proof t)
      initial path = do
        original <- must (start caps path)
        first <- case path of
          Separate -> apply 0 (Fill "A" "F1" 4) original >>= apply 0 (Fill "B" "F1" 2)
          _ -> apply 0 (Fill "joint" "F1" 6) original
        stopped <- apply 1 (Revoke revoke) first
        field expected "common" >>= checkSeries "confirmed prefix" (map balances [first,stopped])
        expect "exposure grant cannot cancel" (Left "wrong_scope")
          (step 2 (RequestReduction "R1" revoke (grant (own path) Exposure) (proof 2)) stopped)
        (requested,emit) <- must (step 2 (request 2 "R1" path) stopped)
        expect "original command" (Dispatch "R1" (Adjust (case path of
          Separate -> CancelOne "B"
          Reduce -> Shrink 1 6 4
          CancelAll -> CancelEverything))) emit
        (lost,action) <- must (step 3 (LoseReply "R1") requested)
        expect "lost response" Reconcile action
        expect "reservation held" (balances requested) (balances lost)
        expect "do not resubmit" (Left "pending_order") (step 4 (request 4 "R2" path) lost)
        more <- case path of
          Separate -> apply 4 (Fill "A" "F2" 1) lost >>= apply 4 (Fill "B" "F2" 1)
          _ -> apply 4 (Fill "joint" "F2" 2) lost
        let late = if path==Separate then Fill "B" "F2" 1 else Fill "joint" "F2" 2
        expect "persisted notice" (Right (more,Duplicate)) (step 4 late more)
        expect "unreconciled cumulative" (Left "recovery_required") (step 4 (Resolve "R1" 0 True) more)
        pure (requested,more)
  expect "unknown boundary" (Left "unqualified") (start caps {confirmedBoundary=False} Reduce)
  expect "no conditional revision" (Left "unqualified") (start caps {conditionalLeaves=False} Reduce)
  expect "priority rule" (Left "unqualified") (start caps {preservesPriority=False} Reduce)
  expect "unaccepted gap" (Left "unqualified") (start caps {acceptsLoss=False} CancelAll)
  expect "authority missing" (Left "forbidden") (start caps {canReduce=False} Separate)
  priorities <- forM [Separate,Reduce,CancelAll] $ \path -> do
    (requested,more) <- initial path
    lastBook <- case path of
      Separate -> do
        confirmed <- apply 5 (Resolve "R1" 3 True) more
        field expected "separate" >>= checkSeries "separate reservations" (map balances [requested,more,confirmed])
        expect "lost no priority" (Just 0) (gap confirmed)
        pure confirmed
      Reduce -> do
        early <- apply 3 (Resolve "R1" 6 True) requested
        field expected "early_reduction" >>= expect "early reduction" (balances early)
        next <- apply 4 (Fill "joint" "FF" 4) early
        expect "only A can fill after release" [8,2,0,0,2] (balances next)
        expect "stale acceptance" (Left "recovery_required") (step 5 (Resolve "R1" 8 True) more)
        stale <- apply 5 (Resolve "R1" 8 False) more
        (retry,decision) <- must (step 6 (request 6 "R2" path) stale)
        expect "amend remaining" (Dispatch "R2" (Adjust (Shrink 1 4 3))) decision
        confirmed <- apply 7 (Resolve "R2" 8 True) retry
        expect "revision advanced once" 2 (revision confirmed)
        field expected "reduce" >>= checkSeries "joint decrease" (map balances [requested,more,stale,confirmed])
        pure confirmed
      CancelAll -> do
        closed <- apply 5 (Resolve "R1" 8 True) more
        expect "unfilled quote time open" Nothing (gap closed)
        expect "revocation persists" (Left "revoked") (step 6 (Repropose "B" 4) closed)
        proposal <- apply 6 (Repropose "A" 8) closed
        let send = Submit "O2" (grant a Exposure) (proof 8)
        expect "fresh authority required" (Left "expired")
          (step 8 (Submit "O2" (grant a Exposure) {expires=8} (proof 8)) proposal)
        (renewed,selected) <- must (step 8 send proposal)
        expect "reissue quantity" (Dispatch "O2" (Reopen "A" 3)) selected
        expect "gap to submission" (Just 3) (gap renewed)
        field expected "cancel" >>= checkSeries "cancel all" (map balances [requested,more,closed,proposal,renewed])
        expect "no late fill on old suffix" (Left "recovery_required") (step 9 (Fill "joint" "F3" 1) renewed)
        later <- apply 9 (Fill "O2" "F3" 1) renewed >>= apply 10 (Revoke "A")
        waiting <- apply 11 (RequestReduction "K" "A" (grant a (Reduction "O2")) (proof 11)) later
        final <- apply 12 (Resolve "K" 1 True) waiting
        expect "do not use cumulative of the prior order" [6,3,0,0,3] (balances final)
        pure renewed
    pure (priorityLost lastBook)
  field expected "A_priority_lost" >>= checkSeries "remaining priority" priorities

  -- The suffix belongs to the original owners even after cancellation has
  -- been requested, a reply has been lost and a different owner is revoked.
  schedule <- field expected "slots" :: IO String
  (requested,_) <- initial CancelAll
  lost <- apply 3 (LoseReply "R1") requested
  forM_ [0..6] $ \extra -> do
    let total=6+extra
        prefix=take (fromIntegral total) schedule
        count tag=fromIntegral (length (filter (==tag) prefix))
        x=count 'A'
        y=count 'B'
    forM_ [0..extra] $ \split -> do
      let receive _ 0 book = pure book
          receive key n book = do
            let event=Fill "joint" key n
            next <- apply 4 event book
            expect "split repeated once" (Right (next,Duplicate)) (step 4 event next)
            expect "split conflict" (Left "conflict") (step 4 (Fill "joint" key (n+1)) next)
            pure next
      actual <- receive "L" split lost >>= receive "R" (extra-split)
      expect "ordered split under cancellation" [x,y,8-x,4-y,0] (balances actual)
      expect "cannot release against an old cumulative" (Left "recovery_required")
        (step 5 (Resolve "R1" (total-1) True) actual)
      let final=Resolve "R1" total True
      released <- apply 5 final actual
      expect "release remaining only" [x,y,0,0,12-total] (balances released)
      expect "release once" (Right (released,Duplicate)) (step 5 final released)
