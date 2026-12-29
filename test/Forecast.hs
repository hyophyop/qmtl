{-# LANGUAGE OverloadedStrings #-}
module Forecast (tests) where

import Control.Monad (forM_, replicateM)
import Data.Aeson (Object)
import Data.Ratio ((%))
import qualified Qmtl.Forecast.Decision as D
import qualified Qmtl.Forecast.Training as F
import qualified Qmtl.Plan as P
import Support

tests :: IO ()
tests = do
  (input,want) <- fixture "forecast"
  names <- field input "series" :: IO Object
  key <- F.series <$> field names "market" <*> field names "series" <*> field names "version" >>= must
  let readQuote (i,e,r,a,b,s) = must (F.quote key i e r a b s)
  forM_ [P.Fit, P.Forecast, P.Grade] $ \action -> do
    expect "study without a feed" P.Ready (P.readiness P.EventsUnavailable action)
    expect "study with no owner" (P.Blocked "services_unavailable") (P.readiness P.ServicesUnavailable action)
    expect "paper cannot run studies" (Left "forbidden") (P.authorize "paper" True action)
    expect "access revoked" (Left "read_revoked") (P.authorize "research" False action)
  let delayed = F.Maximum F.Spread (F.IntegerView (F.Stored F.BidRise))
  expect "no stored label" (Left "noncausal_input") (F.feature delayed)
  let nest F.Input = F.Stored
      nest F.OnLeft = flip F.Maximum F.Spread
      nest F.OnRight = F.Maximum F.Spread
  forM_ [0..7] $ \depth ->
    forM_ (replicateM depth [F.Input,F.OnLeft,F.OnRight]) $ \path ->
      expect "bounded operand path" (Left (F.Delayed path))
        (F.checkFeature (foldr nest F.BidRise path))
  expect "two delayed leaves" (Left (F.Delayed [F.OnLeft,F.Input]))
    (F.checkFeature (F.Maximum (F.IntegerView F.BidRise) F.BidRise))
  observable <- must (F.feature F.Spread)
  training <- field input "fit" :: IO Object
  rows <- field training "quotes" >>= mapM readQuote
  available <- field want "last_available_ms"
  done <- field training "completed_ms"
  expect "one ms before label" (Left "future_label") (F.fit observable (available-1) rows)
  earliest <- must (F.fit observable available rows)
  model <- must (F.fit observable done rows)
  expect "release does not alter counts" (F.buckets earliest) (F.buckets model)
  field want "labels" >>= \ys -> checkSeries "training origins" ys (F.labels model)
  field want "buckets" >>= \counts -> checkSeries "rise counts" counts (F.buckets model)
  body <- field input "forecast" :: IO Object
  present <- field body "quote" >>= readQuote
  cutoff <- field body "cut_ms"
  observed <- must (F.observe present cutoff)
  old <- must (F.fit observable cutoff rows)
  score <- must (F.predict old observed)
  late <- must (F.fit observable (cutoff+1) rows)
  expect "future model" (Left "future_model") (F.predict late observed)
  expect "origin expires at target" (Left "expired_prediction") (F.observe present (F.target score))
  expectedScore <- field want "score" :: IO Object
  (numer,denom) <- field expectedScore "rate"
  expect "exact rate" (numer % denom) (F.rate score)
  marking <- field input "grade" :: IO Object
  outcome <- field marking "quote" >>= readQuote
  expectedGrade <- field want "grade" :: IO Object
  released <- field expectedGrade "available_ms"
  expect "no label before application" (Left "future_label") (F.release outcome (released-1))
  actual <- must (F.release outcome released)
  (lossN,lossD) <- field expectedGrade "brier"
  up <- field expectedGrade "rise"
  expect "fixed prediction" (Right (F.Grade (F.origin score) (F.target score) released up (lossN % lossD)))
    (F.grade score actual)
  policy <- must (D.policy 1000 3500 6500 (Just (1,8)) 102 640)
  let forecast p held fills pending live = do
        order <- D.order D.Buy pending 102 640
        request <- D.request observed p 605 held fills 5 (Just (D.outstanding live order))
        D.decide model request
  before <- must (forecast policy 3 5 2 D.Live)
  after <- must (forecast policy 4 5 1 D.Live)
  expect "direction before fill" D.Increase (D.direction before)
  let intent n = Just <$> D.order D.Buy n 102 640
  gross <- must (intent 5)
  smaller <- must (intent 4)
  proposed <- must (intent 3)
  expect "gross and net" (Just 8,gross,proposed,Nothing) (D.plan before)
  expect "partial fill" (Just 8,smaller,proposed,Nothing) (D.plan after)
  mixed <- must (forecast policy 4 6 1 D.Live)
  expect "inventory and orders disagree" (Nothing,Nothing,Nothing,Just "mixed_fill") (D.plan mixed)
  held <- must (forecast policy 4 5 1 D.Unknown)
  expect "unknown outstanding" (Just 8,smaller,Nothing,Just "reconciliation_required") (D.plan held)
  forM_ [0..8] $ \n -> do
    p <- must (D.policy 1000 3500 6500 (Just (0,n)) 102 640)
    choice <- must (forecast p 9 5 1 D.Live)
    expect "do not sell when increasing" (Just 9,Nothing,Nothing,Just "reconciliation_required")
      (D.plan choice)
