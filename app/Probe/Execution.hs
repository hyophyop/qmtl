{-# LANGUAGE BangPatterns, OverloadedStrings #-}
-- | Timing boundaries for the production interpreter. No service credentials,
-- venue addresses or network connection code. The parent passes two local
-- descriptors, one for the observation log and one for recording commands.
module Probe.Execution
  ( Runtime(..), Config(..), Delay(..), ioRow, step, metric, summary ) where

import Control.Concurrent (threadDelay)
import Control.Exception (evaluate)
import Control.Monad (forM,unless,when)
import Data.Aeson
import qualified Data.ByteString as B
import qualified Data.ByteString.Lazy as L
import Data.Int (Int64)
import Data.Text (Text)
import qualified Data.Text as T
import Data.Word (Word64)
import GHC.Conc (getAllocationCounter)
import GHC.Stats
import System.Posix.IO.ByteString (fdWrite)
import System.Posix.Types (Fd)
import System.Posix.Unistd (fileSynchronise)
import qualified Qmtl.Execution.Account as Account
import qualified Qmtl.Placement.Pair as Pair
import qualified Qmtl.Strategy.Features as F
import Qmtl.Strategy.Input (Datum)
import qualified Qmtl.Strategy.Replay as R
import Qmtl.Strategy.State hiding (start)
import qualified PlacementWire
import Probe.Channel
import ReplayWire (frame,command,parseEvent)
import Data.Aeson.Types (parseEither)

data Runtime = Receive !DecisionState | One !R.Replay | Both !Pair.Pair

data Delay = Delay
  { pauseWorker :: !Int, pauseStrategy :: !Int, pauseRecord :: !Int
  , pauseDispatch :: !Int } deriving (Eq,Show)

data Config = Config
  { proof :: !Fd, sink :: !Fd, sync :: !Bool, strictResults :: !Bool
  , stall :: Int -> Delay }

ioRow :: Value -> IO ()
ioRow = L.putStr . (<> "\n") . encode

metric :: RTSStats -> Value
metric s = object
  ["cpu" .= cpu_ns s,"gc" .= gcs s,"gc_time" .= gc_elapsed_ns s,
   "max_live" .= max_live_bytes s,"live" .= gcdetails_live_bytes (gc s),
   "memory" .= gcdetails_mem_in_use_bytes (gc s),"max_memory" .= max_mem_in_use_bytes s,
   "copied" .= copied_bytes s,"allocated" .= allocated_bytes s]

summary :: Runtime -> Value
summary runtime = case runtime of
  Receive s -> object ["positions" .= positions s]
  Both p -> PlacementWire.stats p
  One r ->
    let s = R.view r
        F.Counts spread width = produced s
    in object ["positions" .= positions s,"inventory" .= R.inventory r,
        "ledger" .= Account.version (R.ledger r),"spread" .= spread,"range" .= width]

data Marks = Marks !Word64 !Word64 !Word64 !Word64

stamp :: Either Text a -> IO a
stamp = either (fail . T.unpack) evaluate

pause :: Int -> IO ()
pause d = when (d>0) (threadDelay d)

writeAll :: Fd -> B.ByteString -> IO Int
writeAll fd = go 0
  where
    go !n bytes
      | B.null bytes = pure n
      | otherwise = do
          amount <- fdWrite fd bytes
          unless (amount>0) (fail "incomplete write")
          go (n+1) (B.drop (fromIntegral amount) bytes)

line :: Value -> B.ByteString
line = L.toStrict . (<> "\n") . encode

send :: Config -> Delay -> B.ByteString -> IO Value
send cfg delays bytes = do
  pause (pauseDispatch delays)
  start <- now
  n <- writeAll (sink cfg) (B.take 1 bytes)
  first <- now
  m <- writeAll (sink cfg) (B.drop 1 bytes)
  lastByte <- now
  pure (object ["start" .= start,"first" .= first,"last" .= lastByte,
        "writes" .= (n+m),"bytes" .= B.length bytes])

-- The pre-send observation is the complete simulated transition, including
-- the local simulated ACK. This log is experimental evidence. The recovery
-- journal and its crash scope are measured by dispatch_trial separately.
finish :: Config -> Delay -> Int -> Text -> [R.Frame] -> Marks -> IO Value
finish cfg delays serialNo who rows (Marks frozenAt decision reserved consumed) = do
  let payloads = [line (object ["consumer" .= who,"input" .= serialNo,
                   "command" .= command (Account.instruction issued)])
                 | row<-rows,R.Recorded issued <- [R.report row]]
      logBytes = line (object ["consumer" .= who,"input" .= serialNo,"frames" .= map frame rows])
  bytes <- evaluate (B.length logBytes + sum (map B.length payloads))
  encoded <- now
  pause (pauseRecord delays)
  _ <- writeAll (proof cfg) logBytes
  logged <- now
  when (sync cfg && not (null payloads)) (fileSynchronise (proof cfg))
  synced <- now
  receipts <- forM payloads (send cfg delays)
  completed <- now
  pure (object ["consumer" .= who,"frozen" .= frozenAt,"decision" .= decision,
    "reservation" .= reserved,"consume" .= consumed,"encode" .= encoded,"log" .= logged,
    "sync" .= synced,"end" .= completed,"proof_bytes" .= B.length logBytes,
    "encoded_bytes" .= bytes,"writes" .= receipts])

single :: Config -> Delay -> Int -> R.Replay -> Datum -> IO (Runtime,[Value])
single cfg delays i r e = do
  (input,earlier) <- stamp (R.accept r e)
  when (strictResults cfg) (evaluate (R.forceInput input))
  frozenAt <- now
  pause (pauseStrategy delays)
  choice <- stamp (R.recommend F.local input)
  when (strictResults cfg) (evaluate (R.forceProposal choice))
  decision <- now
  plan <- stamp (R.stage choice)
  when (strictResults cfg) (evaluate (R.forceReservation plan))
  reserved <- now
  (next,rows) <- stamp (R.commit plan)
  let allRows = earlier++rows
  when (strictResults cfg) (mapM_ (evaluate . R.forceFrame) allRows)
  consumed <- now
  receipt <- finish cfg delays i "A" allRows (Marks frozenAt decision reserved consumed)
  pure (One next,[receipt])

-- In a paired trial both consumers use actual delivery order, including A's
-- logging cost. Combined interpretation is the decision endpoint here.
pair :: Config -> Delay -> Int -> Pair.Pair -> Datum -> IO (Runtime,[Value])
pair cfg delays i p e = do
  pause (pauseStrategy delays)
  delivery <- stamp (Pair.deliver p e)
  ready <- now
  (other,left) <- stamp (Pair.stepA delivery)
  when (strictResults cfg) (mapM_ (evaluate . R.forceFrame) left)
  first <- now
  a <- finish cfg delays i "A" left (Marks ready first first first)
  (next,right) <- stamp (Pair.stepB other)
  when (strictResults cfg) (mapM_ (evaluate . R.forceFrame) right)
  second <- now
  b <- finish cfg delays i "B" right (Marks ready second second second)
  pure (Both next,[a,b])

step :: Config -> Runtime -> Ingress B.ByteString -> IO Runtime
step cfg runtime entry = do
  before <- getRTSStats
  alloc <- getAllocationCounter
  let i = serial entry
      delays = stall cfg i
      bytes = item entry
  pause (pauseWorker delays)
  reading <- now
  event <- either fail evaluate (eitherDecodeStrict' bytes >>= parseEither parseEvent)
  decoded <- now
  (next,consumers) <- case runtime of
    One r -> single cfg delays i r event
    Both p -> pair cfg delays i p event
    Receive s -> do
      input <- stamp (freeze event s)
      pure (Receive (frozen input),[])
  _ <- evaluate next
  ended <- now
  remaining <- getAllocationCounter
  after <- getRTSStats
  ioRow (object ["i" .= i,"schedule" .= target entry,"receipt" .= injected entry,
    "relay" .= offered entry,"dequeue" .= taken entry,"reading" .= reading,
    "decode" .= decoded,"input_bytes" .= B.length bytes,"end" .= ended,
    "alloc" .= (alloc-remaining::Int64),"gc" .= gcs after,
    "gc_inside" .= (gcs after-gcs before),"gc_elapsed" .= gc_elapsed_ns after,
    "live" .= gcdetails_live_bytes (gc after),"memory" .= gcdetails_mem_in_use_bytes (gc after),
    "copied" .= copied_bytes after,"cpu" .= cpu_ns after,"consumers" .= consumers])
  pure next
