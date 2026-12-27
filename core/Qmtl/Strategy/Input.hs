{-# LANGUAGE OverloadedStrings #-}
-- | Observed inputs enter the strategy only in the recorded application order.
module Qmtl.Strategy.Input
  ( Stamp, stamp, occurred, received, applied
  , Candle, candle, closeAt, revision, confirmed, high, low, closePrice
  , Datum, datum, time, message, Message(..), ticks, millis
  , Window, makeWindow, selectCandle, addCandle, widthAt, widthFor, boundedWidth, minuteEnd, revisions, Change(..)
  ) where

import Control.Monad (unless)
import Data.Foldable (foldlM)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)
import qualified Qmtl.Bar as B
import qualified Qmtl.Strategy.BarWindow as W
import Qmtl.Strategy.Definition (bounded,validName)
import qualified Qmtl.Stream as Q

-- Relative milliseconds allow warm-up observations before the experiment.
data Stamp = Stamp !Integer !Integer !Integer deriving (Eq,Show)

stamp :: Integer -> Integer -> Integer -> Either Text Stamp
stamp source arrival commit
  | source > arrival || arrival > commit = Left "invalid_time"
  | otherwise = Stamp <$> bounded source <*> bounded arrival <*> bounded commit

occurred, received, applied :: Stamp -> Integer
occurred (Stamp n _ _) = n
received (Stamp _ n _) = n
applied (Stamp _ _ n) = n

data Candle = Candle !Stamp !Natural !Bool !Integer !Integer !Integer deriving (Eq,Show)

candle :: Stamp -> Natural -> Bool -> Integer -> Integer -> Integer -> Either Text Candle
candle s rev final hi lo price
  | rev == 0 || occurred s `mod` 60000 /= 0 || lo > price || hi < price = Left "invalid_bar"
  | otherwise = Candle s rev final <$> bounded hi <*> bounded lo <*> bounded price

low, high, closePrice, closeAt :: Candle -> Integer
high (Candle _ _ _ x _ _) = x
low (Candle _ _ _ _ x _) = x
closePrice (Candle _ _ _ _ _ x) = x
closeAt (Candle s _ _ _ _ _) = occurred s

revision :: Candle -> Natural
revision (Candle _ v _ _ _ _) = v

confirmed :: Candle -> Bool
confirmed (Candle _ _ x _ _ _) = x

data Change = Accepted | Provisional | Repeated | Outdated deriving (Eq,Show)
newtype Window = Window (M.Map Integer Candle) deriving (Eq,Show)

-- A provisional correction cannot displace an already observed final value.
addCandle :: Window -> Candle -> Either Text (Window,Change)
addCandle current@(Window bars) b
  | not (confirmed b) = pure (current,Provisional)
  | Just old <- M.lookup end bars, revision old > revision b = pure (current,Outdated)
  | Just old <- M.lookup end bars, revision old == revision b =
      if (high old,low old,closePrice old) == (high b,low b,closePrice b)
        then pure (current,Repeated)
        else Left "conflict"
  | otherwise = pure (Window (M.insert end b bars),Accepted)
  where end = closeAt b

makeWindow :: Integer -> [Candle] -> Either Text Window
makeWindow cut = foldlM push (Window M.empty)
  where
    push bars b@(Candle s _ _ _ _ _)
      | applied s > cut = Left "noncausal_input"
      | otherwise = fst <$> addCandle bars b

selectCandle :: Window -> Integer -> Maybe Candle
selectCandle (Window bars) end = M.lookup end bars

revisions :: Window -> [(Integer,Natural)]
revisions (Window bars) = M.toAscList (fmap revision bars)

-- Closed minute windows include the latest scheduled
-- close, even if the corresponding observation has not arrived. Return the
-- newest missing end. D3 controls what is visible at the cut.
widthAt :: Integer -> Window -> Either Integer Integer
widthAt = widthFor 60

widthFor :: Natural -> Integer -> Window -> Either Integer Integer
widthFor count cut = endingAt count cut (minuteEnd cut)

minuteEnd :: Integer -> Integer
minuteEnd cut = cut - cut `mod` 60000

-- Pick only the newest visible final bar. If that anchor is usable, the
-- earlier bars must be consecutive and visible at the original cut.
boundedWidth :: Integer -> Window -> W.Query -> W.Report
boundedWidth cut history@(Window bars) query = W.Report required (inspect required)
  where
    required = minuteEnd cut
    policy = B.AllowPrevious (W.maxAgeMs query)
    inspect before = case M.lookupLE before bars of
      Nothing -> W.NoClose
      Just (end,b@(Candle s _ _ _ _ _))
        | applied s > cut -> inspect (end-1)
        | otherwise ->
          let bar = W.Anchor end (revision b) (fromInteger (cut-end))
              calendar = B.schedule [required,end]
              selection = B.select policy cut calendar [observedAt cut b]
          in case B.outcome selection of
            Right close -> either (W.Gap bar) (W.Ready bar) (endingAt (W.count query) cut close history)
            Left B.Expired -> W.Expired bar
            Left _ -> W.NoClose

observedAt :: Integer -> Candle -> B.Evidence
observedAt cut b@(Candle s _ final _ _ _) =
  B.Evidence (closeAt b) (Just (received s)) (applied s <= cut) final

endingAt :: Natural -> Integer -> Integer -> Window -> Either Integer Integer
endingAt count cut lastClose bars = do
  first <- exact lastClose
  (hi,lo) <- foldlM extend (high first,low first)
    [lastClose - 60000*i | i <- [1..toInteger count-1]]
  pure (hi-lo)
  where
    exact end = case selectCandle bars end of
      Nothing -> Left end
      Just b ->
        let evidence = observedAt cut b
        in case B.outcome (B.select B.RequiredClose cut (B.schedule [end]) [evidence]) of
          Right _ -> Right b
          Left _ -> Left end
    extend (hi,lo) end = do
      b <- exact end
      pure (max hi (high b), min lo (low b))

-- The fill flag distinguishes conditional simulated liquidity from an actual
-- notice. Only the account interpreter can convert a notice to an applied fill.
data Message
  = Price !Text !Q.Quote
  | Bar !Text !Candle
  | Standing !Text !Text !Integer !Natural
  | Trade !Text !Text !Text !Natural !Bool
  | CancelledAt !Text !Natural
  | Alarm !Natural
  | SignalValue !Natural !Integer !Integer
  | Advance
  | Restore
  deriving (Eq, Show)

data Datum = Datum !Stamp !Message deriving (Eq,Show)

message :: Datum -> Message
message (Datum _ m) = m

time :: Datum -> Stamp
time (Datum s _) = s

millis :: Q.Quote -> Integer
millis q = Q.atMicros q `div` 1000

ticks :: Text -> Text -> Natural -> Stamp -> Integer -> Integer -> Maybe (Natural,Natural)
      -> Either Text Datum
ticks market session seqNo s bid ask sizes = do
  unless (validName market && validName session) (Left "invalid_source")
  src <- either (const (Left "invalid_source")) pure (Q.source "recording" market 1 session)
  b <- bounded bid
  a <- bounded ask
  quote <- either (const (Left "invalid_quote")) pure (Q.quote src seqNo (occurred s*1000) b a sizes)
  datum s (Price market quote)

datum :: Stamp -> Message -> Either Text Datum
datum s m = do
  case m of
    Price market q -> do
      let (provider,key,version,session) = Q.sourceKey (Q.origin q)
      unless (key==market && validName key && validName session && provider=="recording" &&
              version==1 && Q.atMicros q==occurred s*1000) (Left "invalid_source")
    Bar market (Candle t _ _ _ _ _) ->
      unless (validName market && t==s) (Left "invalid_bar")
    Standing market order price size -> do
      unless (validName market && validName order && "P" `T.isPrefixOf` order &&
              size>0 && size<=9223372036854775807) (Left "invalid_order")
      () <$ bounded price
    Trade market order ident size _ ->
      unless (all validName [market,order,ident] && size>0) (Left "invalid_fill")
    CancelledAt ident _ -> unless (validName ident) (Left "invalid_order")
    Alarm ident -> unless (ident>0) (Left "invalid_time")
    SignalValue ver value expires -> do
      unless (ver>0 && expires>occurred s) (Left "invalid_time")
      () <$ bounded value
    Advance -> unless (occurred s == received s && received s == applied s) (Left "invalid_time")
    Restore -> pure ()
  pure (Datum s m)
