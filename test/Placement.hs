{-# LANGUAGE OverloadedStrings #-}
module Placement (tests) where

import Control.Monad (foldM,forM,forM_)
import Data.Either (isLeft)
import Data.List (sort,(\\))
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Placement.Buffer as B
import Qmtl.Placement.Choice
import qualified Qmtl.Placement.Feature as F
import Qmtl.Placement.Identity
import Support

tests :: IO ()
tests = identity >> consumers >> planSearch >> delayed

identity :: IO ()
identity = do
  (input,expected) <- fixture "placement"
  dimensions <- field input "key" :: IO [Text]
  let make :: Text -> Either Text Access
      make key = do
        let unlessChanged k x y = if k==key then y else x
        ctx <- context (unlessChanged "graph" "spread" "inverse") (unlessChanged "artifact" "K" "K2")
          (unlessChanged "world" "W" "W2") (unlessChanged "domain" "paper" "backtest")
          (unlessChanged "as_of" 100 120) (unlessChanged "partition" "BTC" "ETH")
          (unlessChanged "schema" 1 2)
        source <- sourceVersion "ticks" (unlessChanged "lineage" 1 2) 41 "S1"
        state <- snapshot ctx [source] (unlessChanged "observed" 1 2) 1
                  (unlessChanged "private_state" Immutable PrivateState)
        pure (Access (unlessChanged "owner" "B" "A") (unlessChanged "grant" Both NoAccess) state)
  producer <- must (make "owner")
  follower@(Access _ _ original) <- must (make "same")
  group <- must (reuse producer [producer,follower])
  expect "reader identities" ["A","B"] (subscribers group)
  checks <- forM dimensions $ \k -> do
    reader <- must (make k)
    expect "deny on updated delivery" True (isLeft (deliver group reader))
    pure (isLeft (reuse producer [reader]))
  field expected "isolate_on_change" >>= checkSeries "isolation" checks
  let subscription = Access "B" PublicationOnly original
  expect "read projected only" (Right ()) (deliver group subscription)
  expect "no source after cache loss" (Left "recompute_forbidden") (recompute subscription)
  expect "independent if allowed" (Right ()) (recompute follower)
  (sub,proof) <- fixture "subscription"
  pricing <- field sub "subscription_cost"
  ownerCost <- field pricing "existing"
  ingress <- field pricing "delivery"
  store <- field pricing "store"
  single <- field pricing "independent"
  amounts <- field proof "cost"
  shared <- field amounts "subscribe"
  local <- field amounts "independent"
  let project (Accounted a b) = [a,b]
      compareCost who = let (a,b) = compareSubscription group who ownerCost ingress store single
                        in (project <$> a, project <$> b)
  expect "marginal versus total" (Right shared, Right local) (compareCost follower)
  forM_ [PublicationOnly,PublicationAndSource,PublicationAndCompute] $ \rights ->
    expect "no independent candidate without both source and computation"
      (Right shared,Left "recompute_forbidden") (compareCost (Access "B" rights original))
  expect "authorized independent only" (Left "read_revoked",Right local)
    (compareCost (Access "B" SourceAndCompute original))
  forM_ [NoAccess,SourceOnly,ComputeOnly] $ \rights ->
    expect "neither local nor published" (Left "read_revoked",Left "recompute_forbidden")
      (compareCost (Access "B" rights original))
  expect "duplicate consumer" (Left "invalid_identity") (reuse producer [follower,follower])

consumers :: IO ()
consumers = do
  (input,expected) <- fixture "placement"
  contract <- field input "buffer"
  cap <- field contract "capacity"
  lastB <- field contract "last_B"
  ids <- field contract "positions"
  let produce b n = B.publish n b >>= B.acknowledge "A" n
      prepare mode = B.buffer cap [("A",B.Required),("B",mode)] >>= \b ->
        foldM (\old n -> do
                  advanced <- produce old n
                  if n<=lastB then B.acknowledge "B" n advanced else pure advanced) b (take 6 ids)
  blocked <- must (prepare B.Required)
  expect "no overwrite" (Left "backpressure") (B.publish 7 blocked)
  expect "unrecoverable B" (Left "recovery_required") (B.isolate "B" (4,8) blocked)
  isolated <- must (B.isolate "B" (3,8) blocked)
  end <- must (foldM produce isolated (drop 6 ids))
  readerA <- must (B.reader "A" end)
  readerB <- must (B.reader "B" end)
  expect "A continues" 8 (B.position readerA)
  expect "B independently blocked" (2,True) (B.position readerB,B.paused readerB)
  expect "missing 3" (Left "gap") (B.restore "B" [4..8] end)
  bounds <- field expected "bounded"
  replay <- field bounds "isolated" >>= (`field` "restore")
  restored <- must (B.restore "B" replay end >>= B.reader "B")
  expect "B resumed" (8,False) (B.position restored,B.paused restored)
  optional <- must (prepare B.Optional >>= \b -> foldM produce b (drop 6 ids))
  cursor <- must (B.reader "B" optional)
  row <- field bounds "optional"
  lost <- field row "lost" :: IO [Natural]
  field row "retained" >>= expect "slot reuse" (B.retained optional)
  expect "optional loss" (fromIntegral (length lost)) (B.missed cursor)
  let kinds=[B.EveryEvent,B.LatestSnapshot,B.Delta,B.Fill,B.Cancellation,B.Authority]
  snapshots <- field input "snapshot" >>= (`field` "ids")
  retained <- must (mapM (fmap fst . (`B.selectInputs` snapshots)) kinds)
  field expected "snapshot" >>= expect "every vs latest" retained
  forM_ kinds $ \kind -> expect "gap before compaction" (Left "gap") (B.selectInputs kind [41,43])

planSearch :: IO ()
planSearch = do
  (input,expected) <- fixture "placement"
  base <- must (layout [Independent,Independent])
  thresholds <- must (policy 1 (Just 10) Worst 30 2)
  matrix <- field input "cost" :: IO [[Natural]]
  late <- field input "late" :: IO (M.Map Text Text)
  let table = M.fromList (zip (alternatives base) (concat matrix))
      cost x = measurement x (maybe (Right [table M.! x]) Left (M.lookup (code x) late)) 50 0
      select candidates = must (choose thresholds (Just (base,3)) [] (enumerate candidates cost))
      chosen r = case selected r of
        Prepare plan _ -> pure plan
        other -> fail (show other)
  full <- select (alternatives base)
  single <- select (neighborhood base)
  allPlans <- field expected "exhaustive"
  pruned <- field expected "single"
  field allPlans "count" >>= expect "all trials" (length (inspected full))
  field allPlans "eligible" >>= expect "feasible" (length (qualified full))
  field pruned "tested" >>= expect "pruned" (sort (map code (inspected single))) . sort
  field pruned "missed" >>= expect "missed" (sort (map code (qualified full \\ qualified single)))
  best <- chosen full
  local <- chosen single
  field pruned "chosen" >>= expect "local optimum" (code local)
  field allPlans "chosen" >>= expect "best" (code best)
  field pruned "gap" >>= expect "regret" (table M.! local - table M.! best)
  let cold=measurement base (Right []) 0 0
      fails=measurement base (Left "unqualified") 0 0
      other=measurement local (Right [400]) 40 1
      decide current rows=selected <$> must (choose thresholds current [] rows)
  decide (Just (base,0)) [fails,other] >>= expect "revoke immediately" (Prepare local Nothing)
  decide Nothing [fails] >>= expect "no eligible fallback" (Hold "unqualified")
  decide Nothing [cold,other] >>= expect "unpriced fallback" (Prepare base Nothing)
  decide (Just (base,1)) [cost base,cost best] >>= expect "minimum stay" (Keep base)
  assumptions <- field input "gain"
  horizon <- field assumptions "horizon"
  setup <- field assumptions "setup"
  margin <- field assumptions "margin"
  short <- field assumptions "exit_horizon"
  paired <- field assumptions "paired"
  let gain h method deltas=do
        worst <- must (estimate method deltas)
        pure (h*worst-setup-margin)
  benefits <- mapM (\h -> gain h Worst paired) [horizon,short]
  field expected "gains" >>= checkSeries "exit horizon" benefits
  spike <- field input "spikes"
  (p,q) <- field spike "fraction"
  samples <- field spike "windows"
  normal <- field spike "base"
  low <- field spike "low"
  forM_ [("minimum",Worst),("quantile",Lower p q)] $ \(label,method) -> do
    values <- forM samples $ \(count,shocks) ->
      gain horizon method (replicate shocks low ++ replicate (count-shocks) normal)
    field expected label >>= checkSeries "transient costs" values
  (load,control) <- fixture "strategy_load"
  ts <- field load "placement"
  (x,y) <- field ts "lower_fraction"
  sample <- field ts "samples"
  value <- must (estimate (Lower x y) sample)
  field control "lower_quartile_us" >>= expect "separate quartile" value

delayed :: IO ()
delayed = do
  (input,expected) <- fixture "placement"
  spec <- field input "feature"
  name <- field spec "name"
  rows <- field spec "versions"
  fallback <- field spec "fallback"
  cuts <- field spec "cuts" :: IO [Integer]
  series <- forM rows $ \(v,ref,receipt,pos,end,value) ->
    must (F.update name v ref receipt (pos,1) end value)
  let projection setting = forM cuts $ \t -> do
        result <- must (F.readAt name (t,1) setting series)
        pure $ case result of
          F.Observed _ n -> Just n
          F.Fallback n -> Just n
          F.Missing -> Nothing
  ordinary <- projection Nothing
  replacement <- projection (Just fallback)
  field expected "feature" >>= expect "arrival" ordinary
  field expected "fallback" >>= expect "explicit fallback" replacement
  expect "same-time before application" (Right F.Missing) (F.readAt name (2,0) Nothing series)
  expect "same-time after application" (Right (F.Observed 1 20)) (F.readAt name (2,1) Nothing series)
