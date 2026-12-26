{-# LANGUAGE OverloadedStrings #-}
-- | A recording-only interpreter. No credential, IO handle or transport is
-- accessible to the program. Reservations and notices share one owner.
module Qmtl.Strategy.Replay
  ( Config(..), Replay, Frame(..), Report(..), launch, launchFor, apply, applyWith, run
  , view, ledger, inventory, slot
  ) where

import Control.Monad (unless,when)
import Data.Foldable (foldlM)
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)
import Qmtl.Execution.Account hiding (Trade)
import qualified Qmtl.Execution.Account as A
import Qmtl.Execution.Authority
import Qmtl.Execution.Planner
import Qmtl.Strategy.Definition
import Qmtl.Strategy.Input
import Qmtl.Strategy.State
import qualified Qmtl.Strategy.Features as F
import qualified Qmtl.Stream as Q

data Config = Config
  { cut :: !Integer, initialInventory :: !Natural, riskLimit :: !Natural
  , firstOrder :: !Natural, maxAge :: !Natural, policyEnd :: !Integer
  } deriving (Eq,Show)

data Replay = Replay
  { owner :: !Scope, settings :: !Config, state :: !DecisionState, book :: !Account
  , currentOrder :: !(Maybe Text), nextId :: !Natural
  } deriving (Eq,Show)

data Report = Idle | Declined !Text | Recorded !Issued deriving (Eq,Show)
data Frame = Frame
  { event :: !Datum, automatic :: !Bool, result :: !Step, proposed :: !Plan
  , report :: !Report, held :: !Natural, watermark :: ![(Text,Natural)]
  , alarm :: !(Maybe (Natural,Integer)), ledgerVersion :: !Natural
  , using :: !Natural, locked :: !Natural, free :: !Integer
  , openOrder :: !(Maybe (Text,Integer,Natural)), signalAt :: !(Maybe Natural)
  } deriving (Eq,Show)

view :: Replay -> DecisionState
view = state

ledger :: Replay -> Account
ledger = book

inventory :: Replay -> Natural
inventory r = initialInventory (settings r) + positionDelta (owner r) (book r)

slot :: Replay -> Maybe Order
slot r = currentOrder r >>= (\k -> order k (book r))

launch :: Evaluation -> Program -> Config -> [Candle] -> Either Text Replay
launch = launchFor "instance"

launchFor :: Text -> Evaluation -> Program -> Config -> [Candle] -> Either Text Replay
launchFor name evaluation program config history = do
  let begin = cut config
  _ <- bounded (policyEnd config)
  unless (all (\n -> n<=9223372036854775807)
    [firstOrder config,initialInventory config,riskLimit config,maxAge config]
    && firstOrder config>0 && maxAge config>0) (Left "invalid_size")
  s <- start evaluation program begin history
  let market = case decision program of
        Target x _ _ -> x
        Quotes x _ _ _ _ _ _ _ -> x
        Cross x _ _ _ _ _ -> x
  scopeKey <- scope "recording" name "simulated" market
  a <- account "simulated" (riskLimit config)
  pure (Replay scopeKey config s a Nothing (firstOrder config))

-- A simulated venue accepts an open immediately, while cancellation remains
-- pending until the recording supplies its cumulative final. A price change
-- is confirmed separately, after it has been consumed and recorded.
send :: Plan -> Replay -> Either Text (Replay,Report)
send proposal r = case proposal of
  Keep -> pure (r,Idle)
  Reconcile why -> pure (r,Declined why)
  Create p n -> do
    request <- buy ("O"<>suffix) (owner r) p n
    let cmd = Open request
    case reserve (version a) gen request a of
      Left why -> pure (r,Declined why)
      Right reservedBook -> do
        let ident = orderId request
        case issue Exposure reservedBook cmd of
          Left why -> do
            released <- discardUnsent gen ident reservedBook
            pure (r {book=released,nextId=nextId r+1},Declined why)
          Right (issued,receipt) -> do
            (confirmedBook,_) <- applyNotice (Acknowledged ident) issued
            pure (r {book=confirmedBook,currentOrder=Just ident,nextId=nextId r+1},Recorded receipt)
  Stop ident -> case issue (Reduction ident) a (Cancel ("C"<>suffix) ident) of
    Left why -> pure (r,Declined why)
    Right (updated,receipt) -> pure (r {book=updated,nextId=nextId r+1},Recorded receipt)
  Amend ident ticks' -> do
    let modifier = "M"<>suffix
    case issue Exposure a (Reprice modifier ident ticks') of
      Left why -> pure (r,Declined why)
      Right (issued,receipt) -> do
        (updated,_) <- applyNotice (AmendFinal modifier) issued
        pure (r {book=updated,nextId=nextId r+1},Recorded receipt)
  where
    suffix = T.pack (show (nextId r))
    a = book r
    gen = generation a
    now = clock (state r)
    (_,_,_,market) = coordinates (owner r)
    fresh = maybe False (\(t,_) -> now<received t+toInteger (maxAge (settings r))) (latest market (state r))
    issue purpose' acc cmd =
      let -- Reduction is separately authorized on the named simulated order.
          until' = case purpose' of
            Reduction _ -> now+1
            _ -> policyEnd (settings r)
          bound = fromInteger (max 0 (until'-now))
          policy = Permit (owner r) purpose' gen until' (Bounded bound 0) Nothing Nothing
          proof = Evidence now now gen True fresh True (Just Process) Process True
      in consume policy proof (version acc) cmd acc

step :: F.Values -> Bool -> Datum -> Replay -> Either Text (Replay,[Frame])
step values synthetic e original = do
  s <- tick (time e) (state original)
  let r = original {state=s}
  case message e of
    Trade market k ident size conditional -> do
      let (_,_,_,name) = coordinates (owner r)
      unless (name==market) (Left "wrong_scope")
      if conditional && not (consumed k (book r))
        then pure (r,[])
        else do
          (updated,change) <- applyNotice (A.Trade k ident size) (book r)
          case change of
            Duplicate -> finish r (Skipped "duplicate")
            AppliedFill who _ | who==owner r -> judge r {book=updated}
            _ -> Left "wrong_scope"
    CancelledAt ident cumulative -> do
      (updated,change) <- applyNotice (CancelFinal ident cumulative) (book r)
      finish r {book=updated} (Skipped (if change==Duplicate then "duplicate" else "confirmed"))
    _ -> judge r
  where
    judge r = do
      (next,output) <- advanceWith values (inventory r) e (state r)
      finish r {state=next} output
    finish r output = do
      let a = book r
          (_,_,_,name) = coordinates (owner r)
          best = Q.bid . snd <$> latest name (state r)
      snap <- snapshot (version a,inventory r) (version a,slot r)
      let change = plan snap best output
      (next,record) <- send change r
      let after = book next
          active = case slot next of
            Just existing | leaves existing>0 ->
              let (p,n)=working existing in Just (orderId (offer existing),p,n)
            _ -> Nothing
          row = Frame e synthetic output change record (inventory next) (positions (state next))
                (expiry (state next)) (version after) (used after) (reserved after) (available after)
                active (signalPosition (state next))
      pure (next,[row])

apply :: Replay -> Datum -> Either Text (Replay,[Frame])
apply = applyWith F.local

applyWith :: F.Values -> Replay -> Datum -> Either Text (Replay,[Frame])
applyWith values r e = case due e (state r) of
  Nothing -> step values False e r
  Just (n,t) -> do
    when (t<clock (state r)) (Left "recovery_required")
    triggered <- stamp t t t >>= (\when' -> datum when' (Alarm n))
    (before,expired) <- step F.local True triggered r
    (after,rows) <- step values False e before
    pure (after,expired++rows)

run :: Replay -> [Datum] -> Either Text (Replay,[Frame])
run initial events = do
  (final,acc) <- foldlM one (initial,[]) events
  pure (final,reverse acc)
  where
    one (r,acc) e = do
      (next,rows) <- apply r e
      let accumulated = reverse rows ++ acc
      accumulated `seq` pure (next,accumulated)
