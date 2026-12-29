{-# LANGUAGE OverloadedStrings #-}
module Execution (tests) where

import Control.Monad (foldM,forM,forM_)
import qualified Data.Text as T
import Data.Aeson (Object)
import Data.Text (Text)
import Qmtl.Execution.Account
import Qmtl.Execution.Authority
import Qmtl.Execution.Planner
import qualified Qmtl.Execution.Venue as V
import Support

tests :: IO ()
tests = shared >> boundaries >> amendment >> venueRules >> projection

check :: Evidence
check = Evidence 4 5 1 True True True (Just Process) Process True

grantFor :: Scope -> Activity -> Permit
grantFor s action = Permit s action 1 6 (Bounded 3 0) Nothing Nothing

shared :: IO ()
shared = do
  (input,expected) <- fixture "shared_account"
  start <- field input "capacity" >>= must . account "A"
  row <- field input "order"
  own <- field row "world" >>= \w -> must (scope w "strategy" "A" "market")
  ident <- field row "id"
  firstSize <- field row "quantity"
  first <- must (buy ident own 4 firstSize)
  a <- must (reserve 0 1 first start)
  expect "idempotent reservation" (Right a) (reserve 0 1 first a)
  (b,_) <- must (consume (grantFor own Exposure) check (version a) (Open first) a)
  expect "no second consumption" (Left "already_consumed")
    (consume (grantFor own Exposure) check (version b) (Open first) b)
  (c,_) <- must (consume (grantFor own (Reduction ident)) check {quoteFresh=False}
                  (version b) (Cancel "K" ident) b)
  events <- field input "events" :: IO [Object]
  fills <- filterMType "fill" events
  (d,e,dups) <- case fills of
    [x,y] -> do
      firstTrade <- Trade ident <$> field x "id" <*> field x "quantity"
      secondTrade <- Trade ident <$> field y "id" <*> field y "quantity"
      (d,_) <- must (applyNotice firstTrade c)
      (e,update) <- must (applyNotice secondTrade d)
      duplicateId <- field y "id" :: IO Text
      pure (d,e,[duplicateId | update==Duplicate])
    _ -> fail "shared_account trades"
  expect "no early release" (Left "recovery_required") (applyNotice (CancelFinal "K" 0) e)
  (f,_) <- must (applyNotice (CancelFinal "K" (used e)) e)
  let trace = [a,b,b,b,c,d,e,e,f]
  field expected "used" >>= checkSeries "used" (map used trace)
  field expected "reserved" >>= checkSeries "reserved" (map reserved trace)
  field expected "available" >>= checkSeries "available" (map available trace)
  field expected "duplicate_fills" >>= expect "duplicates" dups
  contender <- field input "contender"
  size <- field contender "quantity"
  world <- field contender "world"
  field expected "contender_fits" >>= checkSeries "fits" (map ((>=toInteger size) . available) trace)
  after <- field input "after_final"
  paths <- field after "race_orders" :: IO [[Text]]
  winners <- forM paths $ \path -> case path of
    [leader,other] -> do
      let contenderFor name = do
            owner <- must (scope world "strategy" "A" name)
            must (buy name owner 4 size)
      firstOrder <- contenderFor leader
      second <- contenderFor other
      winner <- must (reserve (version f) 1 firstOrder f)
      expect "concurrent version" (Left "reservation_conflict") (reserve (version f) 1 second winner)
      expect "recheck limit" (Left "insufficient_limit") (reserve (version winner) 1 second winner)
      end <- field expected "after_winner"
      field end "used" >>= expect "race used" (used winner)
      field end "reserved" >>= expect "race reserved" (reserved winner)
      field end "available" >>= expect "race available" (available winner)
      pure (orderId firstOrder)
    _ -> fail "race length"
  field expected "race_winners" >>= checkSeries "winners" winners
  attempts <- field after "attempts" :: IO [Object]
  outcomes <- forM attempts $ \attempt -> do
    allowed <- field attempt "current_grant"
    timely <- field attempt "within_deadline"
    s <- must (scope world "strategy" "A" "X")
    order2 <- must (buy "request" s 4 size)
    let permit = (grantFor s Exposure) {installedAt=if allowed then Nothing else Just 4}
        cut = check {deadline=if timely then 5 else 3}
        result = do
          r <- reserve (version f) 1 order2 f
          consume permit cut (version r) (Open order2) r
    pure (either (const "block") (const "reserve") result :: Text)
  field expected "attempts" >>= checkSeries "post-release authority" outcomes
  where
    filterMType t rows = map snd . filter ((== (t::Text)) . fst) <$> mapM withType rows
    withType x = do tag <- field x "type"
                    pure (tag,x)

boundaries :: IO ()
boundaries = do
  (input,expected) <- fixture "authority"
  revoke <- field input "revocation"
  committed <- field revoke "committed"
  expiry <- field revoke "expires"
  cases <- field revoke "cases" :: IO [Object]
  outcomes <- forM cases $ \x -> do
    seen <- field x "applied"
    allowed <- field x "max_gap"
    guaranteed <- field x "guaranteed"
    now <- field x "check"
    let guard = case allowed of
          Just n | guaranteed -> Bounded n 0
          _ -> Unproven
    pure (case revocation guard (Just committed) seen expiry now of
           Block _ -> "block" :: Text
           Hold _ -> "hold"
           Pass -> "pass")
  field expected "revocation_gate" >>= checkSeries "D5" outcomes
  s <- must (scope "W" "B1" "A" "X")
  start <- must (account "A" 6)
  o <- must (buy "O" s 4 4)
  a <- must (reserve 0 1 o start)
  next <- must (handover 1 a)
  let grant = grantFor s Exposure
      attempt permit evidence = consume permit evidence 1 (Open o) a
  expect "old generation" (Left "ownership_lost") (consume grant check 1 (Open o) next)
  expect "expired" (Left "expired") (attempt grant check {checkAt=6,deadline=6})
  expect "applied revocation" (Left "revoked") (attempt grant {installedAt=Just 4} check)
  expect "unknown skew" (Left "unbounded_revocation") (attempt grant {propagation=Bounded 2 1} check)
  forM_ [(check {quoteFresh=False},"stale_quote"),(check {continuous=False},"gap")
        ,(check {requiredRecovery=Host},"recovery_required"),(check {priorApplied=False},"pending_input")
        ,(check {recordReady=Nothing},"recovery_required")] $ \(point,err) ->
    expect "check after staging" (Left err) (attempt grant point)
  expect "inquiry with no send log" Pass (authorize s Inquiry (grantFor s Inquiry) check {recordReady=Nothing})
  expect "separate read grant" (Block "wrong_scope") (authorize s Inquiry grant check)
  expect "old reservation lost" (Left "invalid_reservation")
    (consume grant {epoch=2} check {currentEpoch=2} (version next) (Open o) next)
  released <- must (discardUnsent 2 "O" next)
  expect "proven unsent" 6 (available released)
  forM_ [(1,0),(0,1)] $ \(i,j) ->
    expect "partial application" (Left "mixed_fill") (snapshot (i,3) (j,Nothing))
  expect "fill reflects both sides" [3,3] [targetChange 8 3 2,targetChange 8 4 1]

amendment :: IO ()
amendment = do
  s <- must (scope "W" "B" "A" "X")
  start <- must (account "A" 10)
  o <- must (buy "O" s 4 10)
  a <- must (reserve 0 1 o start)
  let send x cmd = fst <$> must (consume (grantFor s Exposure) check (version x) cmd x)
      apply x notice = fst <$> must (applyNotice notice x)
  b <- send a (Open o)
  c <- apply b (Acknowledged "O")
  d <- send c (Reprice "M" "O" 5)
  e <- apply d (Acknowledged "M")
  f <- apply e (Trade "O" "F" 4)
  g <- apply f (Trade "O" "F" 4)
  h <- apply g (Denied "M")
  expect "filled" 4 (positionDelta s h)
  expect "remaining" (Just (4,6)) (working <$> order "O" h)
  expect "reserved" 6 (reserved h)
  expect "no false rollback" (Left "recovery_required") (discardUnsent 1 "O" b)
  i <- send h (Reprice "M2" "O" 5)
  expect "late first operation" (Right (i,Duplicate)) (applyNotice (Denied "M") i)
  expect "contradictory first result" (Left "conflict") (applyNotice (AmendFinal "M") i)
  j <- apply i (AmendFinal "M2")
  expect "confirmed" (Just (5,6)) (working <$> order "O" j)

venueRules :: IO ()
venueRules = do
  (input,expected) <- fixture "dispatch_recovery"
  spec <- field input "rule"
  productName <- field spec "product"
  api <- field spec "api"
  rev <- field spec "version"
  let adapter = V.rules "X" productName api
  r <- must (adapter rev)
  remaining <- must (adapter 2)
  expect "unknown semantics" (Left "unsupported_rule") (adapter 3)
  activation <- field input "activation"
  start <- field activation "received_us"
  times' <- field activation "check_us"
  ordinary <- must (V.accepted r start V.Ordinary)
  exception <- must (V.accepted r start V.PostOnly)
  field expected "active" >>= expect "activation delay" (map (V.activeAt ordinary) times')
  field expected "exception_active" >>= expect "post-only exception" (map (V.activeAt exception) times')
  field expected "cancellable" >>= expect "cancel window" (map (V.cancellableAt ordinary) times')
  expect "previous effective during amendment" True (V.effectiveWhilePending ordinary (start+21))
  cancellation <- field input "cancel"
  prior <- field cancellation "applied_fill"
  rest <- field cancellation "requested_remaining"
  field expected "amend_total" >>= \n -> expect "total" (Right n) (V.amendment r prior rest)
  field expected "amend_leaves" >>= \n -> expect "leaves" (Right n) (V.amendment remaining prior rest)
  budget <- field expected "budget"
  timeLeft <- field budget "remaining_us"
  margin <- field budget "margin_us"
  costs <- field budget "external_us"
  expect "deadline evidence" [V.Internal 1000, V.Infeasible, V.Infeasible,V.Unmeasured]
    (map (V.internalBudget timeLeft margin) costs)

-- Cross-check incremental balances by an independent scan after every
-- application, including unchanged leaves, duplicates and final releases.
projection :: IO ()
projection = do
  initial <- must (account "A" 5000)
  a <- must (scope "W1" "S" "A" "X")
  b <- must (scope "W2" "S" "A" "Y")
  let verify book = do
        let allOrders = orderList book
        expect "sum of used capacity" (sum (map filled allOrders)) (used book)
        expect "sum of remaining risk" (sum (map leaves allOrders)) (reserved book)
        forM_ [a,b] $ \s -> do
          let byScope = [filled o | o<-allOrders,scopeOf (offer o)==s]
          expect "private total" (toInteger (sum byScope)) (positionDelta s book)
      cycleOrder book i = do
        let owner = if even i then a else b
            suffix = T.pack (show i)
            ident = "O"<>suffix
            cancel = "C"<>suffix
            fill = "F"<>suffix
            use cmd action prior = fst <$> must (consume (grantFor owner action) check (version prior) cmd prior)
            apply current notice = fst <$> must (applyNotice notice current)
        details <- must (buy ident owner 4 3)
        held <- must (reserve (version book) 1 details book)
        issued <- use (Open details) Exposure held
        confirmed <- apply issued (Acknowledged ident)
        trade <- apply confirmed (Trade ident fill 1)
        waiting <- use (Cancel cancel ident) (Reduction ident) trade
        after <- apply waiting (Trade ident ("late"<>suffix) 1)
        duplicate <- apply after (Trade ident fill 1)
        closed <- apply duplicate (CancelFinal cancel 2)
        final <- apply closed (CancelFinal cancel 2)
        mapM_ verify [held,issued,confirmed,trade,waiting,after,duplicate,closed,final]
        pure final
  result <- foldM cycleOrder initial [1..256::Int]
  expect "separate accounts never sum twice" 512 (used result)
  expect "final capacity" 4488 (available result)
