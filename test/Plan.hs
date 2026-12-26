{-# LANGUAGE OverloadedStrings #-}
module Plan (tests) where

import Data.Aeson (Object)
import qualified Data.Map.Strict as M
import qualified Data.Set as S
import Data.Text (Text)
import Qmtl.Discovery
import Qmtl.Plan
import Qmtl.Stream
import Support

tests :: IO ()
tests = do
  src <- must (source "demo" "X" 1 "demo-BTC")
  stream <- must (sample src)
  (c, _, _) <- must (replay (begin src 20) stream)
  p <- must (ports [("lhs","ask"),("rhs","bid")])
  reversePorts <- must (ports [("rhs","bid"),("lhs","ask")])
  expect "named order" p reversePorts
  (i,e) <- fixture "first_run"
  expected <- field i "quotes"
  checkSeries "emitted rows" expected
    [(number x, atMicros x `div` 1000, bid x, ask x) | x <- stream]
  let output = compute p c
  field e "spread_ticks" >>= \xs -> checkSeries "spread" xs (map differenceTicks output)
  field e "mean_numerators" >>= \xs -> checkSeries "sum" xs (map sumOfThree output)
  expect "waiting only affects history" Ready (readiness (Progress 13 11) Append)
  expect "reject inverted cursor" (Blocked "reconcile_position") (readiness (Progress 11 13) Analyze)
  expect "no mode grants" (Left "forbidden") (authorize "research" True Promote)
  testDiscovery

testDiscovery :: IO ()
testDiscovery = do
  (input, expected) <- fixture "tag_query"
  wanted <- field input "tags" >>= must . tags
  raw <- field input "catalog" :: IO (M.Map Text [Text])
  catalog <- traverse (must . tags) (M.mapKeys (`Member` 1) raw)
  let x = Member "X" 1
      z = Member "Z" 1
      after = M.insert z wanted (M.delete (Member "Y" 1) catalog)
      find q gen rows = discover q gen rows (M.keysSet rows)
      fixed = Query wanted All Fixed One
      following = Query wanted All Following One
      anyQ = Query wanted Any Following Many
      allQ = Query wanted All Following Many
      bound (Bound b) = pure b
      bound state = fail (show state)
      names b = [name | Member name _ <- members b]
      compareList section name q gen rows = do
        outcomes <- field expected section :: IO Object
        xs <- field outcomes name
        result <- bound (find q gen rows Nothing)
        checkSeries "membership" xs (names result)
  old <- bound (find allQ 1 catalog Nothing)
  unrelated <- bound (find anyQ 2 catalog Nothing)
  expect "any cannot update all" Unrelated (update old unrelated)
  mapM_ (\key -> do
    compareList key "all" allQ 1 catalog
    compareList key "any" anyQ 1 catalog) ["initial","after_refresh"]
  compareList "after_replace" "all" allQ 2 after
  compareList "after_replace" "any" anyQ 2 after
  pin <- bound (find fixed 1 catalog Nothing)
  expect "fixed after addition" (Bound pin) (find fixed 2 after (Just pin))
  expect "following ambiguity" Ambiguous (find following 2 after Nothing)
  expect "revoked fixed" Stopped (discover fixed 3 after (S.singleton z) (Just pin))
  expect "no member" WaitingForInput (discover fixed 4 after S.empty Nothing)
  expect "stale resolution" Refresh (find fixed 0 after (Just pin))
  changed <- bound (find allQ 2 after Nothing)
  future <- bound (find allQ 4 after Nothing)
  expect "single revision" (Replace changed) (update old changed)
  expect "gap requires snapshot" NeedRefresh (update old future)
  expect "stale update" Same (update changed old)
  expect "pin original member" [x] (members pin)
