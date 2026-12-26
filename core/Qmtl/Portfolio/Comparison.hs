{-# LANGUAGE OverloadedStrings #-}
-- | A fixed tape of independently marked instruments shares one cash
-- account. Quotas cap the original strategy, never the execution price.
-- Replaying a treatment cannot append to any imported statement.
module Qmtl.Portfolio.Comparison
  ( Offer(..), Miss(..), Horizon(..), Tape, tape
  , Leg(..), Run(..), Experiment(..), compareOffers
  ) where

import Control.Monad (unless,when)
import Data.Foldable (foldlM)
import Data.List (sort)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Portfolio.Book
import Qmtl.Portfolio.Positions
import Qmtl.Strategy.Definition (validName)

data Offer = Offer
  { owner :: !Text, quota :: !Natural, arrival :: !Natural, delay :: !Natural
  , size :: !Natural, entry :: !Natural, interim :: !Natural, exit :: !Natural
  } deriving (Eq,Show)
-- A late observation has no entry or exit in the accounting journal.
data Miss = Miss !Text !Natural !Natural !Natural !Natural !Natural deriving (Eq,Show)
data Horizon = Horizon
  { capital :: !Natural, fee :: !Natural, deadline :: !Natural, lossLimit :: !Natural
  , beginAt :: !Natural, markAt :: !Natural, settleAt :: !Natural, endAt :: !Natural
  } deriving (Eq,Show)

data Tape = Tape !Horizon ![Offer] !Miss deriving (Eq,Show)

tape :: Horizon -> [Offer] -> Miss -> Either Text Tape
tape h offers late@(Miss who t latency n buy sell) = do
  let eligible o = validName (owner o) && owner o `notElem` ["common","unassigned"]
                 && arrival o>=beginAt h && arrival o+delay o<=markAt h
                 && size o>0 && entry o>0 && interim o>0 && exit o>=fee h && exit o>0
      names=map owner offers
  case names of
    [x,y] | x/=y && who `elem` names -> pure ()
    _ -> Left "invalid_scope"
  unless (all eligible offers && buy>0 && n>0 && sell>0 && sell>=fee h) (Left "invalid_offer")
  let times=map arrival offers
  unless (times==sort times && beginAt h<markAt h && markAt h<settleAt h &&
          settleAt h<=t && t+latency<=endAt h && latency>deadline h) (Left "invalid_time")
  pure (Tape h offers late)

data Leg = Leg
  { quantity :: !Natural, missed :: !Natural, charged :: !Integer, profit :: !Integer
  , markChange :: !Integer, missedDeadline :: !Integer, estimate :: !Integer
  } deriving (Eq,Show)
data Run = Run
  { profile :: ![Integer], owners :: !(M.Map Text Leg), checkpoints :: ![Integer]
  , pnl :: !Integer
  } deriving (Eq,Show)
data Experiment = Experiment
  { cases :: !(M.Map Text Run), contributions :: !(M.Map Text [Integer]), columns :: ![Text]
  } deriving (Eq,Show)

empty :: Leg
empty = Leg 0 0 0 0 0 0 0

-- Every entry is prepaid out of uncommitted shared cash. Settlement cannot
-- fund earlier offers. Each instrument is marked at its own fixed price.
postLeg :: Horizon -> Natural -> Offer -> Either Text Leg
postLeg _ 0 o = pure empty {missed=size o}
postLeg h n o = do
  let unit=fee h
      payment=n*(entry o+unit)
      buy=toInteger (entry o)
      sell=toInteger (exit o)
      book b=foldlM apply b
      one=[(owner o,n)]
  before <- start Recording payment n []
  atMark <- book before [Reserve "buy" Buy one buy unit,Fill "entry" "buy" n buy (n*unit),
                          Settle "debit" "entry",Mark "mark" (toInteger (interim o))]
  mid <- netAssets atMark
  closed <- book atMark [Reserve "sell" Sell one sell unit,Fill "exit" "sell" n sell (n*unit),
                          Settle "credit" "exit"]
  unless (confirmed closed) (Left "unreconciled")
  end <- netAssets closed
  figures' <- total . M.elems <$> balances closed
  unless (end==toInteger payment+net figures') (Left "unreconciled")
  pure (Leg n (size o-n) (fees figures') (net figures') (mid-toInteger payment) 0 0)

hypothetical :: Horizon -> Natural -> Natural -> Natural -> Integer
hypothetical h n buy sell = toInteger n * (toInteger sell-toInteger buy-2*toInteger (fee h))

data Treatment = Included | Idle !Text | Reassign !Text deriving (Eq,Show)

run :: Tape -> Treatment -> Either Text Run
run (Tape h offers (Miss who _ _ count buy sell)) comparison = do
  let present name=case comparison of
        Included -> True
        Idle omitted -> name/=omitted
        Reassign omitted -> name/=omitted
      cap o=case comparison of Reassign _ -> size o; _ -> min (size o) (quota o)
      step (cash,done) o = do
        let unit=entry o+fee h
        leg <- if not (present (owner o)) then pure empty
          else if delay o>deadline h then
            pure empty {missedDeadline=1,estimate=hypothetical h (size o) (entry o) (exit o)}
          else postLeg h (min (cap o) (cash `div` unit)) o
        pure (cash-quantity leg*unit,M.insert (owner o) leg done)
      late l=l {missedDeadline=missedDeadline l+1,estimate=estimate l+hypothetical h count buy sell}
  (free,executions) <- foldlM step (capital h,M.empty) offers
  let result=if present who then M.adjust late who executions else executions
      legs=M.elems result
      cash=toInteger (capital h)
      marked=cash+sum (map markChange legs)
      gain=sum (map profit legs)
      closing=cash+gain
      d1=max 0 (cash-marked)
      d2=max 0 (max cash marked-closing)
      breach d a b=if d>toInteger (lossLimit h) then toInteger (b-a) else 0
      breachTime=breach d1 (markAt h) (settleAt h)+breach d2 (settleAt h) (endAt h)
      summary=map (toInteger . quantity) legs ++
        [sum (map charged legs),gain,closing,max d1 d2,breachTime,
         toInteger (length (filter ((>0) . missed) legs)),sum (map (toInteger . missed) legs),
         sum (map missedDeadline legs),sum (map estimate legs)]
      outlay=sum [quantity l*(entry o+fee h) | o<-offers,Just l<-[M.lookup (owner o) result]]
  when (outlay+free/=capital h) (Left "unreconciled")
  pure (Run summary result [cash,marked,closing] gain)

compareOffers :: Tape -> Either Text Experiment
compareOffers inputs@(Tape _ offers _) = do
  control <- run inputs Included
  let names=sort (map owner offers)
      pair name = do
        idle <- run inputs (Idle name)
        flex <- run inputs (Reassign name)
        let base="without_"<>name
        pure ([(base<>"_cash",idle),(base<>"_reassign",flex)],(name,(idle,flex)))
  results <- mapM pair names
  let summarize (who,(idle,flex)) = do
        alone <- case [pnl r | (_,(other,(_,r)))<-results,other/=who] of
          [standalone] -> pure standalone
          _ -> Left "invalid_scope"
        ledger <- maybe (Left "invalid_scope") Right (M.lookup who (owners control))
        pure (who,[alone,profit ledger,pnl control-pnl idle,pnl control-pnl flex])
  byOwner <- mapM (summarize . snd) results
  pure (Experiment (M.fromList (("included",control):concatMap fst results)) (M.fromList byOwner) names)
