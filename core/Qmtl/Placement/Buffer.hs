{-# LANGUAGE OverloadedStrings #-}
-- | Reader progress controls slot reuse, never the meaning of a result.
-- A durable recovery interval may isolate a stalled mandatory reader.
module Qmtl.Placement.Buffer
  ( Buffer, Mode(..), Reader, reader, position, missed, paused
  , buffer, written, retained, publish, acknowledge, isolate, restore
  , Delivery(..), selectInputs
  ) where

import Control.Monad (unless,when)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Strategy.Definition (validName)

data Mode = Required | Optional deriving (Eq,Show)
data Reader = Active !Mode !Natural !Natural | Detached !Natural !Natural deriving (Eq,Show)

position :: Reader -> Natural
position (Active _ n _) = n
position (Detached n _) = n

-- Previously overwritten positions already accounted for. Expiration never
-- masquerades as a consumer acknowledgement.
missed :: Reader -> Natural
missed (Active _ _ skipped) = skipped
missed (Detached _ _) = 0

paused :: Reader -> Bool
paused (Detached _ _) = True
paused _ = False

data Buffer = Buffer !Natural !Natural !(M.Map Text Reader) deriving (Eq,Show)
buffer :: Natural -> [(Text,Mode)] -> Either Text Buffer
buffer limit readers
  | limit==0 || null readers || not (all (validName . fst) readers) = Left "invalid_buffer"
  | length readers/=M.size byId = Left "duplicate_reader"
  | otherwise = Right (Buffer limit 0 byId)
  where byId = M.fromList [(name,Active mode 0 0) | (name,mode) <- readers]

reader :: Text -> Buffer -> Either Text Reader
reader name (Buffer _ _ peers) = maybe (Left "missing_reader") Right (M.lookup name peers)

written :: Buffer -> Natural
written (Buffer _ latest _) = latest

retained :: Buffer -> [Natural]
retained (Buffer limit n _) = [max n limit-limit+1 .. n]

publish :: Natural -> Buffer -> Either Text Buffer
publish n (Buffer limit current peers) = do
  unless (n == current+1) (Left "gap")
  let lastLost = max n limit - limit
      allowed (Active Required at _) = at>=lastLost
      allowed (Detached _ end) = end>=n
      allowed (Active Optional _ _) = True
      evict (Active Optional at skipped)
        | lastLost>at = Active Optional at (skipped+1)
      evict state = state
  unless (all allowed peers) (Left "backpressure")
  pure (Buffer limit n (fmap evict peers))

update :: Text -> (Reader -> Either Text Reader) -> Buffer -> Either Text Buffer
update name f b@(Buffer limit n peers) = do
  next <- reader name b >>= f
  pure (Buffer limit n (M.insert name next peers))

acknowledge :: Text -> Natural -> Buffer -> Either Text Buffer
acknowledge name point b@(Buffer limit n _) = update name ack b
  where
    ack (Detached _ _) = Left "recovery_required"
    ack active@(Active mode previous loss)
      | point==previous = Right active
      | point<=n && point==max previous (max n limit-limit)+1 = Right (Active mode point loss)
      | otherwise = Left "gap"

-- The caller has observed the reader's wait limit and verified an inclusive
-- interval in an independently retained publication log, with no gap.
isolate :: Text -> (Natural,Natural) -> Buffer -> Either Text Buffer
isolate name (lo,hi) b = update name detach b
  where
    detach (Active Required at _) = do
      when (lo==0 || lo>at+1 || hi<written b || hi<lo) (Left "recovery_required")
      pure (Detached at hi)
    detach _ = Left "invalid_reader_state"

restore :: Text -> [Natural] -> Buffer -> Either Text Buffer
restore name positions b = update name reattach b
  where
    reattach (Detached at hi) = do
      unless (hi>=written b && positions==[at+1..written b]) (Left "gap")
      pure (Active Required (written b) 0)
    reattach _ = Left "invalid_reader_state"

data Delivery = EveryEvent | LatestSnapshot | Delta | Fill | Cancellation | Authority
  deriving (Eq,Show)

selectInputs :: Delivery -> [Natural] -> Either Text ([Natural],[Natural])
selectInputs mode ids = do
  unless (all (>0) ids && and (zipWith (\a b -> a+1==b) ids (drop 1 ids))) (Left "gap")
  pure $ case (mode,reverse ids) of
    (LatestSnapshot,x:xs) -> ([x],reverse xs)
    _ -> (ids,[])
