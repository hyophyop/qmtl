{-# LANGUAGE OverloadedStrings #-}
module Time (tests) where

import Control.Monad (forM, forM_, unless)
import Data.Aeson (Value, Object, toJSON)
import Data.List (groupBy)
import Data.Maybe (mapMaybe)
import Numeric.Natural (Natural)
import Test.QuickCheck (property, isSuccess, quickCheckWithResult, stdArgs, maxSuccess, NonNegative(..))
import qualified Test.QuickCheck as QC
import Test.QuickCheck.Random (mkQCGen)
import Qmtl.Bar
import Qmtl.Stream
import Qmtl.Observation
import Support

tests :: IO ()
tests = do
  testBars
  testControls
  testStream
  testFrozen
  forM_ [property causal, property newest] $ \p -> do
    result <- quickCheckWithResult stdArgs {maxSuccess = 2500,
      QC.replay = Just (mkQCGen 2125, 0)} p
    unless (isSuccess result) (fail "TIME-OBSERVATION property failed")

-- Adding a later arrival cannot change the value, reason or inspection trace.
causal :: Int -> NonNegative Int -> Bool -> Bool -> Bool
causal t (NonNegative n) a f =
  let now = toInteger t
      end = now - toInteger n
      cal = schedule [end, now]
      rows = [Evidence end (Just end) a f]
      run = select (AllowPrevious (fromIntegral n)) now cal
  in run rows == run (Evidence end (Just (now+1)) True True : rows)

newest :: NonNegative Int -> [(NonNegative Int, Bool, Bool)] -> Bool
newest (NonNegative limit) xs =
  let ends = zip [0..] xs
      now = toInteger (length xs)
      rows = [Evidence t (Just (t + toInteger d)) a f | (t,(NonNegative d,a,f)) <- ends]
      expected = [t | (t,(NonNegative d,True,True)) <- ends,
                       t + toInteger d <= now, now - t <= toInteger limit]
      got = outcome (select (AllowPrevious (fromIntegral limit)) now (schedule (map fst ends)) (reverse rows))
  in either (const (null expected)) (\x -> x : filter (> x) expected == [x] && x `elem` expected) got

testBars :: IO ()
testBars = do
  (dataIn, expected) <- fixture "bar_selection"
  bars <- field dataIn "bars" :: IO [Object]
  cuts <- field dataIn "cuts" :: IO [Object]
  period <- field dataIn "period_ms"
  limit <- field dataIn "fallback_max_age_ms"
  forM_ [(RequiredClose, "default"), (AllowPrevious limit, "explicit_fallback")] $ \(policy, key) -> do
    results <- forM cuts $ \cut -> do
      now <- field cut "at_ms"
      appliedIds <- field cut "applied" :: IO [String]
      finalIds <- field cut "final"
      observations <- forM bars $ \bar -> do
        ident <- field bar "id"
        end <- field bar "close_ms"
        r <- field bar "received_ms"
        pure (Evidence end r (ident `elem` appliedIds) (ident `elem` (finalIds :: [String])), ident)
      cal <- must (continuous period now (map (closedAt . fst) observations))
      let report = select policy now cal (map fst observations)
      pure (either (const Nothing) (\t -> lookup t [(closedAt e,i) | (e,i) <- observations]) (outcome report))
    want <- field expected key
    checkSeries ("TIME-OBSERVATION " ++ show policy) want results
  expect "zero period" (Left "invalid_period") (continuous 0 0 [])
  let at = outcome . select RequiredClose 60 (schedule [60])
  expect "receipt before close" (Left InvalidReceipt) (at [Evidence 60 (Just 0) True True])
  expect "conflicting revisions" (Left ConflictingVersion)
    (at [Evidence 60 (Just 60) True f | f <- [False, True]])

type Scenario = (Integer, [Integer], Maybe Natural, [(Integer, Maybe Integer, Bool, Bool)])

testControls :: IO ()
testControls = do
  (dataIn, expected) <- fixture "d3_boundaries"
  rows <- field dataIn "cases" :: IO [Scenario]
  want <- field expected "selection_or_reason" :: IO [Value]
  let run (now, closes, age, bars) =
        let p = maybe RequiredClose AllowPrevious age
            es = [Evidence t r a f | (t,r,a,f) <- bars]
        in either (toJSON . failureName) toJSON (outcome (select p now (schedule closes) es))
  checkSeries "TIME-OBSERVATION calendar" want (map run rows)

testStream :: IO ()
testStream = do
  (dataIn, expected) <- fixture "first_run"
  stream <- field dataIn "stream"
  version <- field dataIn "version"
  session <- field dataIn "session"
  src <- must (source "demo" stream version session)
  variants <- field dataIn "variants"
  raw <- field dataIn "quotes"
  let parseRow (n, t, b, a) = must (quote src n (t * 1000) b a Nothing)
  qs <- mapM parseRow raw
  let start = begin src 32
      rowAt n = must (maybe (Left n) Right (lookup n (map (\q -> (number q, q)) qs)))
      range lo hi = mapM rowAt [lo..hi]
      run = must . replay start
  steps <- field expected "applied"
  spreads <- field expected "spread_ticks"
  interval <- field variants "control_interval_ms"
  slower <- mapM (\(n,_,b,a) -> parseRow (n,1700000000000+(toInteger n-1)*interval,b,a)) raw
  forM_ [qs, slower] $ \rows -> do
    (c, out, duplicates) <- run rows
    checkSeries "TIME-OBSERVATION sequence" steps (map number out)
    checkSeries "spread decisions" spreads (map spread out)
    expect "no false gaps" (Nothing,[], rows) (missing c,duplicates,out)
  let buckets = groupBy (\x y -> atMicros x `div` 1000000 == atMicros y `div` 1000000)
  expect "explicit second aggregation" [20] (map length (buckets qs))
  expect "1s controls" (replicate 20 1) (map length (buckets slower))
  before <- range 1 6
  seven <- rowAt 7
  eight <- rowAt 8
  (gap, partial, _) <- run (before ++ [eight])
  expect "7 missing" (Just 7, before) (missing gap, partial)
  restored <- must (restore src 32 (snapshot gap))
  (repaired, new, dups) <- must (replay restored [seven,seven])
  expect "ordered repair" (Nothing,[seven,eight],[7]) (missing repaired,new,dups)
  expect "forged H" (Left BadCheckpoint) (restore src 32 (8, before))
  other <- must (source "demo" stream version "other")
  expect "session mismatch" (Left WrongSession) (ingest (begin other 32) seven)
  expect "bounded backlog" (Left (BufferLimit 1)) (ingest (begin src 2) eight)
  h <- field dataIn "history" >>= mapM rowAt
  live <- field dataIn "live" >>= mapM rowAt
  (checkpoint, _, _) <- run h
  c <- must (restore src 32 (snapshot checkpoint))
  (after, newRows, repeated) <- must (replay c live)
  expectedDup <- field expected "duplicates"
  expect "overlap" expectedDup repeated
  checkSeries "resume no reapply" [14..20] (map number newRows)
  checkSeries "resume history" qs (history after)
  (delayed, _, _) <- run (filter ((/= 12) . number) h)
  twelve <- rowAt 12
  fixed <- must (ingest delayed twelve)
  expect "H is contiguous" (13,11,13) (highWater delayed, position delayed, position (cursor fixed))
  conflict <- field variants "conflicting_live_row" >>= parseRow
  expect "same id different value" (Left (Conflict 13)) (ingest c conflict)
  (held, blocked, _) <- must (replay c (filter ((/= 14) . number) live))
  expect "live hole" (13,Just 14,[]) (position held,missing held,blocked)
  -- Same clock, different price and quantity changes. Preserve the events.
  (lt, latency) <- fixture "latency_path"
  sample <- field lt "quotes" :: IO [(Natural,Integer,Integer,Integer,Natural)]
  timed <- mapM (\(n,t,b,a,x) -> must (quote src (n-100) t b a (Just (1,x)))) sample
  (_, every, _) <- run timed
  decisions <- field latency "decisions"
  sizes <- field latency "size_at_spread_five"
  checkSeries "equal clocks" decisions (map ((+100) . number) every)
  checkSeries "size updates" sizes (mapMaybe askSize (filter ((== 5) . spread) every))

testFrozen :: IO ()
testFrozen = do
  (dataIn, expected) <- fixture "frozen_quote"
  src <- must (source "demo" "X" 1 "event")
  let readQuote key = do
        obj <- field dataIn key
        n <- field obj "seq"
        t <- field obj "at_us"
        b <- field obj "bid_ticks"
        a <- field obj "ask_ticks"
        must (quote src n t b a Nothing)
  q <- readQuote "applied"
  next <- readQuote "next_received"
  freeze <- field dataIn "freeze_us"
  done <- field dataIn "computed_us"
  end <- field dataIn "decision_us"
  limit <- field dataIn "budget_us"
  variants <- field dataIn "variants"
  exact <- field variants "exact_budget_us"
  short <- field variants "short_budget_us"
  late <- field variants "shared_arrival_us"
  times <- field variants "external_applied_us"
  let key = Lineage "k1" "spread" 1
      frozen b = Frozen q (atMicros q) freeze key b
      runLocal b = withCut (frozen b) $ \c -> local c done >>= \d -> decision c d end
      incoming row k s t = withCut (frozen limit) $ \c ->
        shared c row k s done t >>= \d -> decision c d end
  n <- field expected "source_seq"
  s <- field expected "spread_ticks"
  let want = Right (Decision n s end)
  expect "frozen input" want (runLocal limit)
  expect "inclusive deadline" want (runLocal exact)
  expect "deadline" (Left DeadlineExceeded) (runLocal short)
  cases <- field dataIn "shared_us" :: IO [(Integer,Integer,Integer,Integer,Integer)]
  allowed <- field expected "shared_valid" :: IO [Bool]
  expect "clock cases" (length cases) (length allowed)
  forM_ (zip cases allowed) $ \((seenAt,completed,cut,arrival,finish),valid) -> do
    let result = withCut (Frozen q seenAt cut key limit) $ \c ->
          shared c q key s completed arrival >>= \d -> decision c d finish
    expect ("shared producer and consumer " ++ show (seenAt,completed,cut,arrival,finish))
      (if valid then Right (Decision n s finish) else Left ImpossibleClock) result
  expect "matching shared" want (incoming q key s done)
  expect "late share" (Left DeadlineExceeded) (incoming q key s late)
  expect "different cut, same value" (Left RejectedLineage) (incoming next key s done)
  expect "changed build" (Left RejectedLineage) (incoming q key {build="k2"} s done)
  expect "corrupt share" (Left InvalidResult) (incoming q key (s+1) done)
  expect "external input" (Right [True,False]) (withCut (frozen limit) $ \c -> Right (map (available c) times))
  nextSeq <- field expected "next_required_seq"
  expect "Q42 own cut" (Right (Decision nextSeq s end))
    (withCut (Frozen next 2 2 key limit) $ \c -> local c done >>= \d -> decision c d end)
  expect "valid gate" (Right ()) (sendCheck Current)
  forM_ [PriceInvalidated, RevocationApplied, PendingRequired] $ \g ->
    expect "pre-dispatch veto" (Left g) (sendCheck g)
