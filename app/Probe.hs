{-# LANGUAGE OverloadedStrings #-}
module Probe (main) where

import Control.Exception (evaluate)
import Control.Monad (unless,when)
import Data.Aeson
import Data.Aeson.Types (parseEither,Parser)
import qualified Data.ByteString as B
import Data.Int (Int32)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import qualified Data.Text.Encoding as T
import Data.Word (Word64)
import GHC.Conc (getNumCapabilities)
import GHC.Stats
import System.IO (stdout,hSetBuffering,BufferMode(..))
import System.Mem (performGC)
import System.Posix.Types (Fd)
import Text.Read (readMaybe)
import qualified Qmtl.Placement.Pair as P
import qualified Qmtl.Strategy.Replay as R
import Qmtl.Strategy.State (Evaluation(..),start)
import PlacementWire (placement)
import Probe.Channel
import Probe.Execution
import ReplayWire (recording)
import StrategyWire (reason,strategy,strict)

data Trial = Trial !Mode !Int !Config !Runtime ![(Word64,B.ByteString)]

scenario :: Fd -> Fd -> Object -> Parser Trial
scenario logFd outFd o = do
  strict o ["mode","capacity","strategy","recording","evaluation","layout","schedule_ns",
            "events","stalls_us","sync","force"]
  how <- o .: "mode" >>= \label -> case (label::Text) of
    "direct" -> pure Direct
    "queue" -> pure Queue
    "ring" -> pure Ring
    _ -> fail "invalid_mode"
  capacity <- o .: "capacity"
  when (capacity<1 || capacity>65536) (fail "invalid_capacity")
  program <- o .: "strategy" >>= strategy >>= either (const (fail "invalid_strategy")) pure
  (initial,history,empty) <- o .: "recording" >>= recording
  unless (null empty) (fail "unexpected_events")
  evaluation <- o .: "evaluation" >>= \label -> case (label::Text) of
    "reference" -> pure Reference
    "incremental" -> pure Incremental
    _ -> fail "invalid_evaluation"
  layout <- o .: "layout" :: Parser Text
  runtime <- case layout of
    "one" -> One <$> reason (R.launch evaluation program initial history)
    "ingress" -> Receive <$> reason (start evaluation program (R.cut initial) history)
    _ -> do
      plan <- placement layout
      Both <$> reason (P.launchPair plan evaluation program (initial,initial) history)
  times <- o .: "schedule_ns"
  events <- o .: "events"
  let n = length times
      payloads = map T.encodeUtf8 events
  unless (n>0 && n<=200000 && length events==n && all (<=3600000000000) times
    && and (zipWith (<=) times (drop 1 times))
    && all (\x -> B.length x>0 && B.length x<=4096) payloads) (fail "invalid_schedule")
  stalls <- o .: "stalls_us"
  let row (i,w,c,l,d) = (i,Delay w c l d)
      byInput = M.fromList (map row stalls)
      valid (i,w,c,l,d) = i>=0 && i<n && all (\dt -> dt>=0 && dt<=10000000) [w,c,l,d]
      delays idx = M.findWithDefault (Delay 0 0 0 0) idx byInput
  unless (length stalls==M.size byInput && all valid stalls) (fail "invalid_stall")
  config <- Config logFd outFd <$> o .: "sync" <*> o .: "force" <*> pure delays
  pure (Trial how capacity config runtime (zip times payloads))

descriptor :: String -> IO Fd
descriptor raw = case readMaybe raw :: Maybe Int32 of
  Just fd | fd>2 -> pure (fromIntegral fd)
  _ -> fail "invalid file descriptor"

main :: [String] -> IO ()
main ["check-ring"] = checkInterruption >> ioRow (object ["wraps" .= (1024::Int)])
main [a,b] = do
  logFd <- descriptor a
  outFd <- descriptor b
  when (logFd==outFd) (fail "distinct output descriptors required")
  enabled <- getRTSStatsEnabled
  unless enabled (fail "probe requires +RTS -T")
  hSetBuffering stdout (BlockBuffering (Just 65536))
  cpus <- getNumCapabilities
  bytes <- B.getContents
  started <- now
  initial <- getRTSStats
  request <- either fail evaluate (eitherDecodeStrict' bytes)
  parsed <- now
  trial <- either fail evaluate (parseEither (scenario logFd outFd) request)
  let Trial how capacity cfg runtime inputs = trial
  size <- evaluate (sum (map (B.length . snd) inputs))
  _ <- evaluate (summary runtime)
  ready <- now
  performGC
  prepared <- getRTSStats
  ioRow (object ["start" .= started,"parsed" .= parsed,"ready" .= ready,"input_bytes" .= size,
                 "config_bytes" .= B.length bytes,"initial" .= metric initial,
                 "before" .= metric prepared,"capabilities" .= cpus])
  begin <- now
  final <- iterateInputs how capacity inputs runtime (step cfg)
  end <- now
  snapshot <- getRTSStats
  performGC
  after <- getRTSStats
  ioRow (object ["begin" .= begin,"end" .= end,"runtime" .= summary final,
      "after" .= metric snapshot,"collected" .= metric after])
main _ = fail "qmtl-kernel --probe LOG_FD COMMAND_FD +RTS -T"
