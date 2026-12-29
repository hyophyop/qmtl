{-# LANGUAGE OverloadedStrings #-}
-- | One immutable, ordered publication log with generation-fenced writers.
-- Publish and restore are distinct. Replaying the last two *published* values
-- requires no source quotes and confers no source or production authority.
module Qmtl.Production
  ( Tape, Mode(..), Entry, entry, State(..), Outcome(..), empty, state
  , writer, committed, tailValues, published, publishedAt, readers, subscribe, unsubscribe
  , handover, confirm, append, startPositions
  ) where

import Control.Monad (unless)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Publication (Generation, generation, serial, transfer)
import Qmtl.Strategy.Definition (validName)

data Mode = Collected | OnDemand deriving (Eq, Show)
data State = Producing | Recovering | Released deriving (Eq, Show)
data Entry = Entry !Natural !Integer !Natural deriving (Eq, Show)
data Outcome = Added | Duplicate | Gap | Conflict | Fenced | NeedHistory deriving (Eq, Show)

entry :: Natural -> Integer -> Natural -> Either Text Entry
entry n time ticks
  | n==0 = Left "invalid_position"
  | otherwise = Right (Entry n time ticks)

-- A live generation has one holder. Each reader has a first required position.
-- Removing the last on-demand reader retires the writer but retains the log.
data Tape = Tape !Mode !Generation !State !(M.Map Text Natural) !(M.Map Natural Entry)
  deriving (Eq, Show)

empty :: Mode -> Either Text Tape
empty how = do
  first <- generation 1
  pure (Tape how first (if how==Collected then Producing else Released) M.empty M.empty)

state :: Tape -> State
state (Tape _ _ s _ _) = s

writer :: Tape -> Natural
writer (Tape _ w _ _ _) = serial w

committed :: Tape -> Natural
committed (Tape _ _ _ _ rows) = maybe 0 fst (M.lookupMax rows)

-- A contiguous prefix, independent of writer receipts and consumer delivery.
published :: Tape -> [(Natural,Integer,Natural)]
published (Tape _ _ _ _ rows) = [(n,t,v) | Entry n t v <- M.elems rows]

publishedAt :: Natural -> Tape -> Maybe (Integer,Natural)
publishedAt n (Tape _ _ _ _ rows) = do
  Entry _ t v <- M.lookup n rows
  pure (t,v)

tailValues :: Tape -> [Natural]
tailValues (Tape _ _ _ _ rows) =
  reverse [v | (_,Entry _ _ v) <- take 2 (M.toDescList rows)]

startPositions :: Tape -> [(Text,Natural)]
startPositions (Tape _ _ _ r _) = M.toAscList r

readers :: Tape -> [Text]
readers = map fst . startPositions

subscribe :: Text -> Tape -> Either Text Tape
subscribe name t@(Tape how w s r logRows) = do
  unless (validName name) (Left "invalid_identity")
  let next | s/=Released = s
           | M.null logRows = Producing
           | otherwise = Recovering
  pure (Tape how w next (M.insertWith (\_ old -> old) name (committed t+1) r) logRows)

unsubscribe :: Text -> Tape -> Either Text Tape
unsubscribe name t@(Tape how w s r logRows)
  | M.notMember name r = Right t
  | how==OnDemand && M.null remaining = do
      next <- transfer w w
      pure (Tape how next Released M.empty logRows)
  | otherwise = Right (Tape how w s remaining logRows)
  where remaining = M.delete name r

-- Recovery fencing is committed before verifying a replacement checkpoint.
handover :: Generation -> Tape -> Either Text Tape
handover supplied (Tape how current s r rows) = do
  unless (s/=Released) (Left "ownership_lost")
  next <- transfer current supplied
  pure (Tape how next Recovering r rows)

confirm :: Generation -> Natural -> [Natural] -> Tape -> Either Text Tape
confirm supplied n history t@(Tape how current s r rows) = do
  unless (current==supplied && s/=Released) (Left "ownership_lost")
  unless (n==committed t && history==tailValues t) (Left "invalid_checkpoint")
  pure (Tape how current Producing r rows)

append :: Generation -> Entry -> Tape -> (Tape,Outcome)
append offered row@(Entry n time _) t@(Tape how w s r logRows)
  | w/=offered || s==Released = (t,Fenced)
  | s==Recovering = (t,NeedHistory)
  | Just old <- M.lookup n logRows =
      if old==row then (t,Duplicate) else hold Conflict
  | n/=committed t+1 = hold Gap
  | Just (_,Entry _ latest _) <- M.lookupMax logRows, time<latest = hold Conflict
  | otherwise = (Tape how w s r (M.insert n row logRows), Added)
  where hold problem = (Tape how w Recovering r logRows, problem)
