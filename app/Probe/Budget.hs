{-# LANGUAGE BangPatterns, OverloadedStrings #-}
-- | A native reservation client with a separate authority on a local
-- socket. Trials offer two preordered requests from one version cut.
module Probe.Budget (main) where

import Control.Exception (bracket,evaluate)
import Control.Monad (unless, when)
import Data.Aeson
import Data.Aeson.Types (parseEither)
import Data.Text (Text)
import Data.Word (Word64)
import Numeric.Natural (Natural)
import System.IO
import System.Posix.IO (fdToHandle)
import Text.Read (readMaybe)
import qualified Qmtl.Execution.Account as A
import qualified Qmtl.Portfolio.Budget as F
import Probe.BudgetOwner
import Probe.Channel (now)
import Probe.Execution (ioRow)

type Exchange = Either (Side,Natural) (Natural,Natural)
type Start = (Word64,Word64)
type Answer = (Text,Natural,Natural,[Word64])

attempt :: Handle -> Side -> Natural -> IO Start
attempt h side expected = do
  begin <- now
  request h (Left (side,expected) :: Exchange)
  sent <- now
  pure (begin,sent)

receive :: Handle -> Start -> IO Answer
receive h (begin,sent) = do
  (!code,!version,!amount,!readAt,!ready) <- response h
  finish <- now
  -- Clocks are shared by both native processes on the same host.
  pure (code,version,amount,[begin,sent,readAt,ready,finish])

type Recorded = (Side,Text,Natural,Word64,Word64,[Answer])

verify :: Bool -> IO ()
verify ok = unless ok (fail "remote budget disagreement")

required :: Either Text a -> IO a
required = either (fail . show) pure

central :: Handle -> Terms -> Side -> IO (Recorded,Recorded)
central h (Terms _ _ _ amounts) first = do
  -- No client waits for the first reply before submitting the second.
  let second = not first
  a <- attempt h first 0
  b <- attempt h second 0
  firstAnswer@(code,_,n,_) <- receive h a
  verify (code=="granted" && n==at first amounts)
  firstDone <- now
  stale@(conflict,version,current,_) <- receive h b
  verify (conflict=="reservation_conflict" && current==n)
  retry@(reason,_,total,_) <- attempt h second version >>= receive h
  verify (total>=n)
  secondDone <- now
  pure ((first,code,n,fst a,firstDone,[firstAnswer]),
        (second,reason,total-n,fst b,secondDone,[stale,retry]))

-- A close is a separate action. Keep the actual local reservation alive
-- until *both* decisions have completed.
data Release = Direct !Text !A.Account | Local !Text !F.Window | NoHold

finishLocal :: Release -> IO ()
finishLocal (Direct ident a) = do
  next <- required (A.discardUnsent 1 ident a)
  verify (A.reserved next==0)
finishLocal (Local ident w) = do
  clear <- required (F.discardUnsent ident w)
  _ <- required (F.seal (F.freeze clear))
  pure ()
finishLocal NoHold = pure ()

independent :: Terms -> A.Account -> Side -> IO (Recorded,Release)
independent terms local side = do
  begin <- now
  req <- required (entry terms side)
  held <- required (A.reserve 0 1 req local)
  n <- evaluate (A.reserved held)
  end <- now
  pure ((side,"granted",n,begin,end,[]),Direct (A.orderId req) held)

delegated :: Handle -> Terms -> State -> Side -> IO (State,Recorded,Release)
delegated h terms state@(Split fund cells) side = do
  start <- now
  req <- required (entry terms side)
  let existing = at side cells
      reserve w = F.lock (F.localVersion w) 1 3 req w
      version = F.revision fund
  (next,result,messages) <- case reserve existing of
    Left "insufficient_limit" -> do
      answer@(remote,rev,charged,_) <- attempt h side version >>= receive h
      -- Install the parent's acknowledged change only after matching its
      -- scope, accepted revision and charged total. No extra remote call.
      case decision terms side version state of
        Right expanded@(Split _ updated) -> do
          verify (remote=="granted" && rev==revision expanded && charged==payload expanded)
          pure (expanded,reserve (at side updated),[answer])
        Left why -> do
          verify (remote==why && rev==version && charged==F.committed fund)
          pure (state,Left why,[answer])
        _ -> fail "unsupported authority"
    other -> pure (state,other,[])
  let (!status,!amount) = either (\e -> (e,0)) (\w -> ("granted",F.pending w)) result
  finished <- now
  let restore = either (const NoHold) (Local (A.orderId req)) result
  pure (next,(side,status,amount,start,finished,messages),restore)
delegated _ _ (Combined _) _ = fail "missing spending window"

run :: Handle -> Segment -> Terms -> Side -> IO Value
run h mode terms@(Terms cap _ _ _) first = do
  begin <- now
  state <- required (prepare mode terms)
  version <- evaluate (revision state)
  cost <- evaluate (payload state)
  when (mode/=Independent) $ do
    request h (setup mode terms)
    proof <- decodeLine h
    verify (proof==(version,cost))
  done <- now
  ((a,b),charged,releases) <- case (mode,state) of
    (Independent,Combined local) -> do
      (left,releaseA) <- independent terms local first
      (right,releaseB) <- independent terms local (not first)
      pure ((left,right),0,[releaseA,releaseB])
    (Central,_) -> do
      pair <- central h terms first
      pure (pair,0,[])
    (Delegated,_) -> do
      (updated,left,releaseA) <- delegated h terms state first
      (final,right,releaseB) <- delegated h terms updated (not first)
      total <- evaluate (payload final)
      pure ((left,right),total,[releaseA,releaseB])
    _ -> fail "invalid initial state"
  let amount (side,_,n,_,_,_) = (side,n)
      (x,lockedA)=amount a
      (y,lockedB)=amount b
      locks=put x lockedA (put y lockedB (0,0))
  returning <- now
  mapM_ finishLocal releases
  when (mode/=Independent) $ do
    request h (Right locks :: Exchange)
    released <- decodeLine h
    verify (released==cap)
  end <- now
  pure (object ["mode" .= tag mode,"clocks" .= [begin,done,returning,end]
               ,"charged" .= charged,"decisions" .= [a,b]])

main :: [String] -> IO ()
main ["owner"] = serve
main ["client",fd] = do
  descriptor <- maybe (fail "bad file descriptor") pure (readMaybe fd :: Maybe Int)
  unless (descriptor>=3 && descriptor<=1048576) (fail "invalid fd")
  bracket (fdToHandle (fromIntegral descriptor)) hClose $ \h -> do
    hSetBuffering stdout LineBuffering
    let loop = do
          eof <- hIsEOF stdin
          unless eof $ do
            (first,spec) <- decodeLine stdin
            (mode,terms) <- either fail pure (parseEither readSpec spec)
            run h mode terms first >>= ioRow
            loop
    loop
main _ = fail "qmtl-kernel --budget owner | client FD"
