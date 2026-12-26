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
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Execution.Account as A
import qualified Qmtl.Stream as Q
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
  case decision program of
    Quotes {} -> pure ()
    _ -> Left "unsupported_capability"
  let now=cut config
      end=now-now `mod` 60000
      expected=[end-60000*i | i<-[59,58..0]]
  before <- makeWindow now original
  combined <- makeWindow now (original++extra)
  let missing=[t | t<-expected,selectCandle combined t==Nothing]
      versions=revisions combined
      changes=filter (`notElem` revisions before) versions
  _ <- launch Incremental program config (original++extra)
  pure (History versions missing changes)

data Posting = Create !Text !Integer !Natural
             | Reduce !Text !Text
             | Matched !Text !Text !Natural
             | Released !Text !Natural
             | PriceAt !Integer
  deriving (Eq,Show)
data Simulation = Simulation
  { frames :: ![Frame], postings :: ![(Int,Posting)], first :: !(Maybe Natural)
  , count :: !Int, fillDecisions :: !Int, appliedEvents :: !Int, ending :: !Natural
  , peak :: !Natural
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

translate :: Frame -> Either Text [Posting]
translate row=do
  let observed=case (message (event row),result row) of
        (Price _ q,Judged {}) -> [PriceAt (Q.bid q)]
        (Trade _ _ _ _ _,Skipped "duplicate") -> []
        (Trade _ order ident n _,_) -> [Matched ident order n]
        (CancelledAt ident n,Skipped why) | why/="duplicate" -> [Released ident n]
        _ -> []
  issued <- case report row of
    Recorded command -> case A.instruction command of
      A.Open request -> pure [Create (A.orderId request) (A.price request) (A.quantity request)]
      A.Cancel ident order -> pure [Reduce ident order]
      A.Reprice {} -> Left "unsupported_capability"
    _ -> pure []
  pure (observed++issued)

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
                  positions (view reference)==positions (view actual) && expiry (view reference)==expiry (view actual))
            (Left "recovery_required")
          let good=[Q.number q | row<-rows,validObservation row,Price _ q<-[message (event row)]]
              firstValid=case good of [] -> Nothing; n:_ -> Just n
              fills=[() | row<-rows,Trade {}<-[message (event row)],Judged {}<-[result row]]
              exposure=maximum (initialInventory config:[held row+locked row | row<-rows])
          effects <- mapM translate rows
          let changes=[(n,change) | (n,events)<-zip [1..] effects,change<-events]
              simulated=Simulation rows changes firstValid (length good) (length fills) (length inputs)
                                   (inventory actual) exposure
          if length good<2 || not (all eligible rows) then
            pure (Ineligible "evaluation_failed" Nothing (Just simulated))
          else pure (Candidate simulated)
