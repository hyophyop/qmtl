{-# LANGUAGE OverloadedStrings #-}
-- | A bounded, recording-only institutional assessment. The reference
-- interpreter and the incremental one must agree on every observable frame,
-- including automatic expirations and ignored duplicates.
module Qmtl.Control.Assessment
  ( History(..), prepare, Assessment(..), Posting(..), Simulation(..)
  , assess, validObservation, firstDifference
  ) where

import Control.Monad (unless,when)
import Data.List (findIndex)
import qualified Data.Set as S
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Execution.Account as A
import qualified Qmtl.Stream as Q
import qualified Qmtl.Strategy.Composition as C
import Qmtl.Strategy.Definition
import Qmtl.Strategy.Input
import Qmtl.Strategy.Replay
import Qmtl.Strategy.State

data History = History
  { bars :: ![(Integer,Natural)], gaps :: ![Integer], supplemented :: ![(Integer,Natural)] }
  deriving (Eq,Show)

-- The supplement is additional evidence at the same cut. A later revision
-- can supersede a visible one, never bypass the availability check.
prepare :: Program -> Config -> [Candle] -> [Candle] -> [Datum] -> Either Text History
prepare program config original extra inputs = do
  when (length inputs>64 || length original+length extra>512) (Left "buffer_limit")
  minutes <- case decision program of
    Quotes {} -> pure 60
    Cross {} -> pure 0
    Composed c -> pure (maybe 0 toInteger (S.lookupMax (C.windows c)))
    Target {} -> Left "unsupported_capability"
  let now=cut config
      end=now-now `mod` 60000
      expected=[end-60000*i | i<-reverse [0..minutes-1]]
  before <- makeWindow now original
  combined <- makeWindow now (original++extra)
  let missing=[t | t<-expected,selectCandle combined t==Nothing]
      versions=revisions combined
      changes=filter (`notElem` revisions before) versions
  _ <- launch Incremental program config (original++extra)
  pure (History versions missing changes)

data Posting = Create !Text !Integer !Natural
             | Repriced !Text !Text !Integer
             | Reduce !Text !Text
             | Matched !Text !Text !Natural
             | Released !Text !Natural
             | PriceAt !Integer
  deriving (Eq,Show)
data Simulation = Simulation
  { frames :: ![Frame], postings :: ![(Int,Posting)], first :: !(Maybe Natural)
  , count :: !Int, fillDecisions :: !Int, appliedEvents :: !Int, ending :: !Natural
  , peak :: !Natural, preparation :: ![Int]
  } deriving (Eq,Show)
data Assessment = Ineligible !Text !(Maybe Int) !(Maybe Simulation)
                | Candidate !Simulation deriving (Eq,Show)

firstDifference :: Eq a => [a] -> [a] -> Maybe Int
firstDifference xs ys=case findIndex (uncurry (/=)) (zip xs ys) of
  Just n -> Just (n+1)
  Nothing | length xs/=length ys -> Just (1+min (length xs) (length ys))
          | otherwise -> Nothing

validObservation :: Frame -> Bool
validObservation row=case (message (event row),result row,report row) of
  (_,Judged Unavailable{} _ _,_) -> False
  (_,_,Declined _) -> False
  (Price {},Judged {},_) -> True
  _ -> False

eligible :: Frame -> Bool
eligible row = case (result row,report row) of
  (Judged Unavailable{} _ _,_) -> False
  (_,Declined _) -> False
  _ -> True

-- Partial quotes always target the first market, even if a peer quote
-- triggered the decision. Another market's mark cannot price this slot.
translate :: Text -> Frame -> [Posting]
translate primary row = observed++issued
  where
    observed=case (message (event row),result row) of
      (Price market q,Judged {}) | market==primary -> [PriceAt (Q.bid q)]
      (Trade _ _ _ _ _,Skipped "duplicate") -> []
      (Trade market order ident n _,_) | market==primary -> [Matched ident order n]
      (CancelledAt ident n,Skipped why) | why/="duplicate" -> [Released ident n]
      _ -> []
    issued=case report row of
      Recorded command -> case A.instruction command of
        A.Open request -> [Create (A.orderId request) (A.price request) (A.quantity request)]
        A.Cancel ident order -> [Reduce ident order]
        A.Reprice ident order price -> [Repriced ident order price]
      _ -> []

-- An expired or misaligned pair has both positions. It must fail, even
-- when it is the first pair observed or later quotes restore freshness.
preparing :: Frame -> Bool
preparing row = case (result row,report row) of
  (Judged (Unavailable "alignment" _) _ _,Declined "alignment") -> length (watermark row)==1
  _ -> False

assess :: Program -> Config -> [Candle] -> [Candle] -> [Datum] -> Either Text Assessment
assess program config original extra inputs = do
  available <- prepare program config original extra inputs
  if null (gaps available) then evaluateRows else pure (Ineligible "missing_history" Nothing Nothing)
  where
    evaluateRows = do
      let replay mode = launch mode program config (original++extra) >>= (\r -> run r inputs)
      (reference,expected) <- replay Reference
      (actual,rows) <- replay Incremental
      case firstDifference expected rows of
        Just n -> pure (Ineligible "different_result" (Just n) Nothing)
        Nothing -> do
          unless (ledger reference==ledger actual && inventory reference==inventory actual &&
                  barVersions (view reference)==barVersions (view actual) &&
                  positions (view reference)==positions (view actual) && expiry (view reference)==expiry (view actual) &&
                  privateView (view reference)==privateView (view actual) && marketViews reference==marketViews actual)
            (Left "recovery_required")
          let good=[Q.number q | row<-rows,validObservation row,Price _ q<-[message (event row)]]
              firstValid=case good of [] -> Nothing; n:_ -> Just n
              fills=[() | row<-rows,Trade {}<-[message (event row)],Judged {}<-[result row]]
              exposure=initialInventory config + maximum (0:[using row+locked row | row<-rows])
              numbered=zip [1..] rows
              waiting=[n | (n,row)<-numbered,preparing row]
              changes=[(n,change) | (n,row)<-numbered,change<-translate (primaryMarket program) row]
              simulated=Simulation rows changes firstValid (length good) (length fills) (length inputs)
                                   (inventory actual) exposure waiting
              failed=length good<2 || any (\row -> not (eligible row || preparing row)) rows
              restored=any (\row -> case message (event row) of Standing {} -> True; _ -> False) rows
          pure $ if failed then Ineligible "evaluation_failed" Nothing (Just simulated)
                 else if restored then Ineligible "replay_only" Nothing (Just simulated)
                 else Candidate simulated
