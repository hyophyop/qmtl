{-# LANGUAGE ScopedTypeVariables #-}
-- | The offered stream enters an independent staging log before any
-- blocking handoff. The staging log is bounded by the size of the test.
module Probe.Channel
  ( Mode(..), Ingress(..), iterateInputs, checkInterruption, now ) where

import Control.Concurrent
import Control.Concurrent.STM
import Control.Exception
import Control.Monad (forM_,replicateM,unless,void)
import Data.Array (listArray,(!))
import Data.Word (Word64)
import GHC.Clock (getMonotonicTimeNSec)
import System.Timeout (timeout)

data Mode = Direct | Queue | Ring deriving (Show,Eq)

now :: IO Word64
now = getMonotonicTimeNSec

data Ingress a = Ingress
  { serial :: !Int, target :: !Word64, injected :: !Word64
  , offered :: !Word64, taken :: !Word64, item :: !a }

-- Exactly one writer and one reader advance monotonically. A ring cell
-- stays occupied until the handler exits. Payloads are immutable. A
-- cancelled writer returns its token unless publication already committed.
data Channel a = Channel (Int -> IO a -> IO ()) (Int -> IO (a,IO ()))

channel :: Mode -> Int -> IO (Channel a)
channel Ring size = do
  let cell = (,) <$> newMVar () <*> newEmptyMVar
  slots <- listArray (0,size-1) <$> replicateM size cell
  let slot j = slots ! (j `mod` size)
      send j build = mask $ \restore -> do
        let (free,published) = slot j
        takeMVar free
        value <- restore (build >>= evaluate) `onException` putMVar free ()
        putMVar published value
      receive j = do
        let (free,published) = slot j
        value <- takeMVar published
        pure (value,putMVar free ())
  pure (Channel send receive)
channel Queue size = do
  q <- newTBQueueIO (fromIntegral size)
  pure (Channel (\_ build -> build >>= evaluate >>= atomically . writeTBQueue q)
                (\_ -> do value <- atomically (readTBQueue q)
                          pure (value,pure ())))
channel Direct _ = do
  q <- newTQueueIO
  pure (Channel (\_ build -> build >>= evaluate >>= atomically . writeTQueue q)
                (\_ -> do value <- atomically (readTQueue q)
                          pure (value,pure ())))

withItem :: Channel a -> Int -> (a -> IO b) -> IO b
withItem (Channel _ takeNext) n f = bracket (takeNext n) snd (f . fst)

withProducer :: IO () -> IO a -> IO a
withProducer writer reader = mask $ \restore -> do
  consumer <- myThreadId
  finished <- newEmptyMVar
  let done (Left ex) | Just ThreadKilled <- fromException ex = putMVar finished ()
                     | otherwise = throwTo consumer ex `finally` putMVar finished ()
      done (Right _) = putMVar finished ()
  producer <- forkFinally (restore writer) done
  result <- restore reader `onException` killThread producer
  takeMVar finished
  pure result

waitUntil :: Word64 -> IO ()
waitUntil t = do
  n <- now
  if n>=t then pure () else threadDelay (fromIntegral ((t-n+999) `div` 1000)) >> waitUntil t

iterateInputs :: Mode -> Int -> [(Word64,a)] -> s -> (s -> Ingress a -> IO s) -> IO s
iterateInputs how size items initial work = do
  ingress@(Channel inject _) <- channel Direct size
  start <- now
  let indexed = zip [0..] items
      pump = forM_ indexed $ \(i,(dt,payload)) -> do
        let scheduled = start+dt
        waitUntil scheduled
        stamp <- now
        inject i (pure (Ingress i scheduled stamp stamp stamp payload))
      consume path s i = withItem path i $ \entry -> do
        arrival <- now
        work s entry {taken=arrival} >>= evaluate
      loop _ state [] = pure state
      loop path state ((i,_):rest) = do
        next <- consume path state i
        loop path next rest
  case how of
    Direct -> withProducer pump (loop ingress initial indexed)
    _ -> do
      path@(Channel send _) <- channel how size
      let relay = forM_ indexed $ \(i,_) -> withItem ingress i $ \entry -> do
            stamp <- now
            send i (pure entry {offered=stamp})
      withProducer pump (withProducer relay (loop path initial indexed))

-- Interrupt a reserved-but-unpublished slot and an active reader. Exercise
-- repeated wraparound with a reader held on an occupied cell. No sleeps are
-- used to assume an interrupt or an acknowledgement has taken effect.
checkInterruption :: IO ()
checkInterruption = do
  ok <- timeout 5000000 $ do
    path@(Channel send _) <- channel Ring 1
    let interrupt action = do
          entered <- newEmptyMVar
          never <- newEmptyMVar :: IO (MVar Int)
          ended <- newEmptyMVar
          tid <- forkFinally (action (putMVar entered () >> takeMVar never)) (putMVar ended)
          takeMVar entered
          killThread tid
          result <- takeMVar ended
          case result of
            Left ex | Just ThreadKilled <- fromException ex -> pure ()
            _ -> fail "interruption not observed"
    interrupt (send 0)
    send 0 (pure (41::Int))
    interrupt (\stop -> withItem path 0 (\n -> unless (n==41) (fail "slot") >> void stop))
    let ids = [1..1024]
    withProducer (mapM_ (\i -> send i (pure i)) ids)
      (mapM_ (\i -> withItem path i (\v -> unless (v==i) (fail "stale slot"))) ids)
  unless (ok==Just ()) (fail "ring did not recover")
