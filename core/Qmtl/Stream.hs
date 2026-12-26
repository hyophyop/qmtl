{-# LANGUAGE BangPatterns #-}
-- | TIME-HISTORY-HANDOFF. Positions belong to one versioned feed, including
-- the source session. An untrusted caller cannot construct a cursor or advance
-- it by claiming a higher maximum sequence number.
module Qmtl.Stream
  ( Source, source, sourceKey, Quote, quote, origin, number, atMicros, bid, ask
  , bidSize, askSize, spread, Fault (..), Cursor, begin, position, highWater
  , missing, Step (..), ingest, replay, snapshot, restore, history
  ) where

import qualified Data.Map.Strict as Map
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)

data Source = Source !Text !Text !Natural !Text deriving (Eq, Ord, Show)

source :: Text -> Text -> Natural -> Text -> Either Fault Source
source provider stream version session
  | any (T.null . T.strip) [provider, stream, session] || version == 0 = Left InvalidSource
  | otherwise = Right (Source provider stream version session)

sourceKey :: Source -> (Text, Text, Natural, Text)
sourceKey (Source p s v e) = (p, s, v, e)

data Quote = Quote !Source !Natural !Integer !Integer !Integer !(Maybe (Natural, Natural))
  deriving (Eq, Show)

-- Accessors, not exported record fields. Record update must not bypass quote.
origin :: Quote -> Source
origin (Quote src _ _ _ _ _) = src
number :: Quote -> Natural
number (Quote _ n _ _ _ _) = n
atMicros, bid, ask, spread :: Quote -> Integer
atMicros (Quote _ _ t _ _ _) = t
bid (Quote _ _ _ b _ _) = b
ask (Quote _ _ _ _ a _) = a
spread q = ask q - bid q
bidSize, askSize :: Quote -> Maybe Natural
bidSize (Quote _ _ _ _ _ sizes) = fst <$> sizes
askSize (Quote _ _ _ _ _ sizes) = snd <$> sizes

data Fault = InvalidSource | InvalidSequence | CrossedBook | WrongSession
           | Conflict !Natural | BadCheckpoint | BufferLimit !Natural
  deriving (Eq, Show)

quote :: Source -> Natural -> Integer -> Integer -> Integer -> Maybe (Natural, Natural)
      -> Either Fault Quote
quote src n t b a sizes
  | n == 0 = Left InvalidSequence
  | a < b = Left CrossedBook
  | otherwise = Right (Quote src n t b a sizes)

-- The in-memory reference retains exact rows for duplicate/conflict checks.
-- The pending bound limits reorder distance, not total retained evidence.
data Cursor = Cursor !Source !Natural !Natural !(Map.Map Natural Quote) deriving (Eq, Show)

begin :: Source -> Natural -> Cursor
begin src maxPending = Cursor src maxPending 0 Map.empty

position, highWater :: Cursor -> Natural
position (Cursor _ _ n _) = n
highWater (Cursor _ _ _ rows) = maybe 0 fst (Map.lookupMax rows)

missing :: Cursor -> Maybe Natural
missing c | highWater c > position c = Just (position c + 1)
          | otherwise = Nothing

data Step = Step { cursor :: !Cursor, applied :: ![Quote], duplicate :: !(Maybe Natural) }
  deriving (Eq, Show)

ingest :: Cursor -> Quote -> Either Fault Step
ingest c@(Cursor src bound prev rows) q
  | origin q /= src = Left WrongSession
  | Just old <- Map.lookup n rows =
      if old == q then Right (Step c [] (Just n)) else Left (Conflict n)
  | n > prev + 1 + bound = Left (BufferLimit (prev + 1))
  | otherwise = Right (advance prev [])
  where
    n = number q
    rows' = Map.insert n q rows
    advance !k acc = case Map.lookup (k + 1) rows' of
      Just next -> advance (k + 1) (next : acc)
      Nothing -> Step (Cursor src bound k rows') (reverse acc) Nothing

replay :: Cursor -> [Quote] -> Either Fault (Cursor, [Quote], [Natural])
replay initial qs = finish <$> foldl' step (Right (initial, [], [])) qs
  where
    step acc q = do
      (c, out, ds) <- acc
      Step next new repeated <- ingest c q
      pure (next, reverse new ++ out, maybe ds (:ds) repeated)
    finish (c, out, ds) = (c, reverse out, reverse ds)

history :: Cursor -> [Quote]
history (Cursor _ _ n rows) = takeWhile ((<= n) . number) (Map.elems rows)

-- Both the applied prefix and any staged suffix must survive a restart.
snapshot :: Cursor -> (Natural, [Quote])
snapshot (Cursor _ _ n rows) = (n, Map.elems rows)

restore :: Source -> Natural -> (Natural, [Quote]) -> Either Fault Cursor
restore src bound (n, rows) = do
  (c, _, ds) <- replay (begin src bound) rows
  if position c == n && null ds && snapshot c == (n, rows)
    then Right c
    else Left BadCheckpoint
