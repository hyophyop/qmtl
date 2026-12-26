{-# LANGUAGE BangPatterns, OverloadedStrings #-}
-- | Recording-only remote owner. One request per frame. Two contenders
-- can queue against the same cut; the service alone advances its ledger.
module Probe.BudgetOwner
  (serve, Segment(..), Terms(..), Side, Parties, State(..), WindowPair
  , prepare, decision, resolve, readSpec, payload, tag, revision, entry, at, put
  , response, request, decodeLine, setup) where

import Control.Exception (evaluate)
import Control.Monad (unless)
import Data.Aeson
import Data.Aeson.Types (Parser,parseEither)
import qualified Data.ByteString.Char8 as B
import qualified Data.ByteString.Lazy as L
import Data.Text (Text)
import Data.Word (Word64)
import Numeric.Natural (Natural)
import System.IO
import qualified Qmtl.Execution.Account as A
import Qmtl.Execution.Authority (scope,coordinates,Scope)
import qualified Qmtl.Portfolio.Budget as F
import Probe.Channel (now)
import StrategyWire (strict,reason)

type Side = Bool -- False is X, True is Y, independent of arrival order.
type Parties = (Scope,Scope)
type WindowPair = (F.Window,F.Window)
data Segment = Independent | Central | Delegated deriving (Eq,Show)
data Terms = Terms !Natural !Parties !(Natural,Natural) !(Natural,Natural) deriving (Eq,Show)
data State = Combined !A.Account | Split !F.Pool !WindowPair deriving (Eq,Show)

at :: Side -> (a,a) -> a
at False = fst
at True = snd

put :: Side -> a -> (a,a) -> (a,a)
put False v (_,y) = (v,y)
put True v (x,_) = (x,v)

tag :: Segment -> Text
tag Independent = "independent"
tag Central = "central"
tag Delegated = "delegated"

readSpec :: Value -> Parser (Segment,Terms)
readSpec = withObject "budget scenario" $ \o -> do
  strict o ["mode","limit","scope","initial","requests"]
  path <- o .: "mode" >>= \k -> case (k::Text) of
    "independent" -> pure Independent
    "central" -> pure Central
    "delegated" -> pure Delegated
    _ -> fail "unknown budget comparison"
  let owner (w,s,a,m) = reason (scope w s a m)
  n <- o .: "limit"
  (left,right) <- o .: "scope"
  a <- owner left
  b <- owner right
  provided@(x,y) <- o .: "initial"
  asked@(u,v) <- o .: "requests"
  let (_,_,acct,_) = left
      (_,_,other,_) = right
  unless (a/=b && acct==other && x+y<=n && min u v>0 && max u v<=n &&
          n<=9223372036854775807) (fail "invalid comparison")
  pure (path, Terms n (a,b) provided asked)

setup :: Segment -> Terms -> Value
setup mode (Terms cap (x,y) initial amounts) =
  object ["mode" .= tag mode, "limit" .= cap, "scope" .= (coordinates x,coordinates y)
         ,"initial" .= initial,"requests" .= amounts]

entry :: Terms -> Side -> Either Text A.Submission
entry (Terms _ owners _ amounts) side =
  A.buy (if side then "Y1" else "X1") (at side owners) 1 (at side amounts)

prepare :: Segment -> Terms -> Either Text State
prepare Delegated (Terms n (x,y) (a,b) _) = do
  root <- F.pool "shared" n [x,y]
  (one,w) <- F.allocate 0 1 x 1 10 a root
  (both,z) <- F.allocate 1 1 y 1 10 b one
  pure (Split both (w,z))
prepare _ (Terms n (x,_) _ _) =
  let (_,_,acct,_) = coordinates x
  in Combined <$> A.account acct n

revision :: State -> Natural
revision (Combined a) = A.version a
revision (Split p _) = F.revision p

-- A central request locks one order. A delegated escalation raises a
-- window ceiling. The local writer must still lock its order separately.
decision :: Terms -> Side -> Natural -> State -> Either Text State
decision terms side expected current = do
  order <- entry terms side
  case current of
    Combined a -> Combined <$> A.reserve expected 1 order a
    Split p cells -> do
      (next,w) <- F.extend expected 1 2 (A.quantity order) (at side cells) p
      pure (Split next (put side w cells))

-- End the synthetic trace with proof of non-transmission. Reconstruct the
-- two isolated local histories before the parent accepts either return.
resolve :: Terms -> (Natural,Natural) -> State -> Either Text Natural
resolve terms@(Terms total _ _ _) locks state = case state of
  Combined a -> do
    unless (A.reserved a == fst locks + snd locks) (Left "reservation_mismatch")
    let clear side acc = if at side locks==0 then pure acc else do
          order <- entry terms side
          unless ((A.offer <$> A.order (A.orderId order) acc)==Just order &&
                   A.quantity order == at side locks) (Left "missing_order")
          A.discardUnsent 1 (A.orderId order) acc
    done <- clear False a >>= clear True
    unless (A.available done == toInteger total) (Left "debt_mismatch")
    pure total
  Split p cells -> do
    let clear side root = do
          let w = at side cells
          order <- entry terms side
          restored <- if at side locks==0 then pure w else do
            unless (at side locks==A.quantity order) (Left "reservation_mismatch")
            held <- F.lock (F.localVersion w) 1 3 order w
            F.discardUnsent (A.orderId order) held
          receipt <- F.seal (F.freeze restored)
          F.reclaim receipt root
    done <- clear False p >>= clear True
    unless (F.available done==total) (Left "debt_mismatch")
    pure total

type Response = (Text,Natural,Natural,Word64,Word64)
payload :: State -> Natural
payload (Combined a) = A.reserved a
payload (Split p _) = F.committed p

decodeLine :: FromJSON a => Handle -> IO a
decodeLine h = B.hGetLine h >>= either fail pure . eitherDecodeStrict'

request :: ToJSON a => Handle -> a -> IO ()
request h msg = L.hPut h (encode msg <> "\n") >> hFlush h

response :: Handle -> IO Response
response = decodeLine

serve :: IO ()
serve = do
  hSetBuffering stdout LineBuffering
  let initLoop = do
        end <- hIsEOF stdin
        unless end $ do
          (mode,terms) <- decodeLine stdin >>= either fail pure . parseEither readSpec
          initial <- either (fail . show) pure (prepare mode terms)
          request stdout (revision initial,payload initial)
          step terms initial
      step terms state = do
        raw <- B.hGetLine stdin
        takeAt <- now
        action <- either fail pure (eitherDecodeStrict' raw)
        case action of
          Left (side,expected) -> do
            let (reasonCode,!next) = case decision terms side expected state of
                  Left err -> (err,state)
                  Right changed -> ("granted",changed)
            charged <- evaluate (payload next)
            rev <- evaluate (revision next)
            done <- now
            request stdout (reasonCode,rev,charged,takeAt,done)
            step terms next
          Right locked -> do
            released <- either (fail . show) pure (resolve terms locked state)
            request stdout released
            initLoop
  initLoop
