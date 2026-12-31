{-# LANGUAGE OverloadedStrings #-}
-- | Single account authority. Quantity risk, funded spot obligations and
-- the command owner advance together, including through replay and handoff.
module Qmtl.Execution.Account
  ( Account, account, version, generation, capacity, used, reserved, available
  , handover, resize, Submission, buy, sell, direction, orderId, scopeOf, price, quantity
  , Direction(..), Charge(..), withResources, balances, changes, unsettled, purchases
  , Status(..), Close(..), Order, order, offer, leaves, status, filled, working
  , Command(..), commandId, commandOrder, Issued, instruction, issuedVersion
  , restoreWorking, reserve, consume, discardUnsent, Notice(..), Update(..), applyNotice
  , positionDelta, consumed, orderList
  , Claim(..), dispute, disputed, reconcile, matchesFill
  ) where

import Control.Monad (unless, when)
import qualified Data.Map.Strict as M
import qualified Data.Set as S
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Execution.Authority
import Qmtl.Execution.Resources (Direction(..),Charge(..))
import qualified Qmtl.Execution.Resources as R
import Qmtl.Execution.Arithmetic (afterTrade)
import Qmtl.Strategy.Definition (bounded,validName)

data Submission = Submission !Text !Scope !Integer !Natural !Direction deriving (Eq,Show)

buy, sell :: Text -> Scope -> Integer -> Natural -> Either Text Submission
buy = submit Purchase
sell = submit Sale

submit :: Direction -> Text -> Scope -> Integer -> Natural -> Either Text Submission
submit side ident owner ticks size
  | not (validName ident) || size==0 || size>9223372036854775807 = Left "invalid_order"
  | otherwise = Submission ident owner <$> bounded ticks <*> pure size <*> pure side

orderId :: Submission -> Text
orderId (Submission k _ _ _ _) = k

scopeOf :: Submission -> Scope
scopeOf (Submission _ s _ _ _) = s

marketOf :: Submission -> Text
marketOf request = let (_,_,_,m) = coordinates (scopeOf request) in m

price :: Submission -> Integer
price (Submission _ _ p _ _) = p

quantity :: Submission -> Natural
quantity (Submission _ _ _ q _) = q

direction :: Submission -> Direction
direction (Submission _ _ _ _ side) = side

data Close = Filled | Cancelled | Rejected | NeverSent deriving (Eq,Show)
data Status = Reserved !Natural !Natural | Uncertain | Live | Cancelling !Text !Bool
            | Amending !Text !Integer | Closed !Close deriving (Eq,Show)
-- The original offer is immutable. The active price can only change with a
-- confirmed amendment. A pending cancellation still has its full remaining risk.
data Order = Order !Submission !Integer !Natural !Status deriving (Eq,Show)

offer :: Order -> Submission
offer (Order details _ _ _) = details

status :: Order -> Status
status (Order _ _ _ state) = state

filled :: Order -> Natural
filled (Order _ _ n _) = n

leaves :: Order -> Natural
leaves o = case status o of
  Closed _ -> 0
  _ -> quantity (offer o) - filled o

working :: Order -> (Integer,Natural)
working o@(Order _ active _ _) = (active, leaves o)

data Command = Open !Submission | Cancel !Text !Text | Reprice !Text !Text !Integer
  deriving (Eq,Show)

commandId, commandOrder :: Command -> Text
commandId (Open request) = orderId request
commandId (Cancel ident _) = ident
commandId (Reprice ident _ _) = ident
commandOrder (Open request) = orderId request
commandOrder (Cancel _ k) = k
commandOrder (Reprice _ k _) = k

-- Exposed only by consume. The caller persists this choice atomically with
-- the new account version and never re-executes it while restoring the log.
data Issued = Issued !Command !Natural deriving (Eq,Show)

instruction :: Issued -> Command
instruction (Issued cmd _) = cmd

issuedVersion :: Issued -> Natural
issuedVersion (Issued _ v) = v

type FillKey = (Text,Text)
data Match = Match !Natural !(Maybe Charge) deriving (Eq,Show)
data Claim = Absent | Confirm !Natural !Charge deriving (Eq,Show)

data Account = Account
  { key :: !Text, maxRisk :: !Natural, change :: !Natural, ownerEpoch :: !Natural
  , orders :: !(M.Map Text Order), issued :: !(M.Map Text Command)
  , resolutions :: !(M.Map Text Notice)
  , trades :: !(M.Map FillKey Match)
  , payments :: !(M.Map FillKey R.Payment), disputes :: !(S.Set FillKey)
  , wallet :: !R.Wallet
  , booked :: !Natural, outstanding :: !Natural
  , positions :: !(M.Map Scope (Natural,Natural))
  } deriving (Eq,Show)

account :: Text -> Natural -> Either Text Account
account name limit
  | not (validName name) = Left "invalid_scope"
  | otherwise = Right (Account name limit 0 1 M.empty M.empty M.empty M.empty M.empty S.empty R.empty 0 0 M.empty)

withResources :: Natural -> [(Text,Natural)] -> Natural -> Account -> Either Text Account
withResources cash stock fee a = do
  unless (version a==0 && wallet a==R.empty) (Left "invalid_checkpoint")
  resources <- R.funded cash stock fee
  pure a {wallet=resources}

type Balance = (Natural,Natural,Natural,Natural,Natural)
balances :: Account -> Maybe (Balance,M.Map Text Balance)
balances = R.holdings . wallet

unsettled, disputed :: Account -> [FillKey]
unsettled = M.keys . payments
disputed = S.toAscList . disputes

matchesFill :: FillKey -> Natural -> Maybe Charge -> Account -> Bool
matchesFill key' n terms a = M.lookup key' (trades a)==Just (Match n terms)

-- A contradictory notification invalidates any prior decision to spend.
-- Only an issued order can acquire a dispute. Preserve the original amounts.
dispute :: FillKey -> Account -> Account
dispute key'@(k,ident) a
  | wallet a==R.empty || not (consumed k a && validName ident) ||
    M.notMember k (orders a) || S.member key' (disputes a) = a
  | otherwise = a {disputes=S.insert key' (disputes a),change=version a+1}

reconcile :: FillKey -> Claim -> Account -> Either Text (Account,Update)
reconcile key'@(k,ident) claim a = do
  unless (S.member key' (disputes a)) (Left "not_disputed")
  let cleared = a {disputes=S.delete key' (disputes a)}
      resolve = pure (cleared {change=version a+1},Changed)
  case claim of
    Absent -> do
      when (M.member key' (trades a)) (Left "conflict")
      resolve
    Confirm n actual -> do
      result <- applyNotice (PricedTrade k ident n actual) cleared
      case snd result of
        Duplicate -> resolve
        _ -> pure result

requireClear :: Account -> Either Text ()
requireClear a = unless (S.null (disputes a)) (Left "reconciliation_required")

checkOrder :: Text -> Account -> Either Text ()
checkOrder k a = when (any ((==k) . fst) (disputed a)) (Left "reconciliation_required")

version, generation, capacity, used, reserved :: Account -> Natural
version = change
generation = ownerEpoch
capacity = maxRisk
used = booked
reserved = outstanding

available :: Account -> Integer
available a = toInteger (capacity a) - toInteger (used a) - toInteger (reserved a)

orderList :: Account -> [Order]
orderList = M.elems . orders

order :: Text -> Account -> Maybe Order
order ident a = M.lookup ident (orders a)

consumed :: Text -> Account -> Bool
consumed ident = M.member ident . issued

purchases :: Scope -> Account -> Natural
purchases owner = fst . M.findWithDefault (0,0) owner . positions

positionDelta :: Scope -> Account -> Integer
positionDelta owner a =
  let (bought,sold) = M.findWithDefault (0,0) owner (positions a)
  in toInteger bought - toInteger sold

changes :: Account -> [(Scope,Integer)]
changes a = [(s,positionDelta s a) | s <- M.keys (positions a)]

obligation :: Order -> (Integer,Natural)
obligation item = case status item of
  Amending _ target -> (max (fst (working item)) target,leaves item)
  _ -> working item

-- Sole writer of the order map and its projections. An existing immutable
-- submission cannot change owner. Retain closed orders for late notices
-- without traversing them on unrelated quotes. Each old contribution is
-- already included in the account projection before it is removed.
replace :: Order -> Account -> Either Text Account
replace next a = do
  let ident = orderId (offer next)
      owner = scopeOf (offer next)
      previous = order ident a
      old field = maybe 0 field previous
      adjusted field total = total - old field + field next
      (bought,sold) = M.findWithDefault (0,0) owner (positions a)
      side = direction (offer next)
      position = case side of
        Purchase -> (adjusted filled bought,sold)
        Sale -> (bought,adjusted filled sold)
      owners | old filled==filled next = positions a
             | otherwise = M.insert owner position (positions a)
  resources <- R.move side (marketOf (offer next)) (maybe (0,0) obligation previous)
                      (obligation next) (wallet a)
  pure a { orders=M.insert ident next (orders a), change=version a+1,wallet=resources
       , booked=adjusted filled (used a)
       , outstanding=adjusted leaves (reserved a), positions=owners }

handover :: Natural -> Account -> Either Text Account
handover original a
  | original /= generation a = Left "ownership_lost"
  | otherwise = Right a { ownerEpoch=original+1, change=version a+1 }

resize :: Natural -> Account -> Account
resize n a = a { maxRisk=n, change=version a+1 }

-- A synthetic opening balance, not an authorization to issue anything.
-- Only an empty account can be initialized from this one confirmed order.
-- Retain the historical command ID so neither retry nor fill can reopen it.
restoreWorking :: Submission -> Account -> Either Text Account
restoreWorking prior a = do
  unless (version a==0) (Left "invalid_checkpoint")
  let (_,_,name,_) = coordinates (scopeOf prior)
      ident = orderId prior
  unless (name==key a) (Left "wrong_scope")
  when (toInteger (quantity prior)>available a) (Left "insufficient_limit")
  next <- replace (Order prior (price prior) 0 Live) a
  pure next {issued=M.singleton ident (Open prior)}

reserve :: Natural -> Natural -> Submission -> Account -> Either Text Account
reserve expected epochNo request a
  | Just prior <- order ident a =
      if offer prior==request then Right a else Left "request_conflict"
  | consumed ident a = Left "request_conflict"
  | name /= key a = Left "wrong_scope"
  | epochNo /= generation a = Left "ownership_lost"
  | expected /= version a = Left "reservation_conflict"
  | not (S.null (disputes a)) = Left "reconciliation_required"
  | toInteger (quantity request)>available a = Left "insufficient_limit"
  | otherwise = replace (Order request (price request) 0 (Reserved (expected+1) epochNo)) a
  where
    ident = orderId request
    (_,_,name,_) = coordinates (scopeOf request)

requireOrder :: Text -> Account -> Either Text Order
requireOrder k a = maybe (Left "recovery_required") Right (order k a)

discardUnsent :: Natural -> Text -> Account -> Either Text Account
discardUnsent epochNo k a = do
  unless (epochNo==generation a) (Left "ownership_lost")
  Order original p n state <- requireOrder k a
  case state of
    Reserved _ _ | not (consumed k a) -> replace (Order original p n (Closed NeverSent)) a
    Closed NeverSent -> pure a
    _ -> Left "recovery_required"

consume :: Permit -> Evidence -> Natural -> Command -> Account -> Either Text (Account,Issued)
consume grant proof expected cmd a = do
  let ident = commandId cmd
      k = commandOrder cmd
  unless (validName ident) (Left "invalid_order")
  case M.lookup ident (issued a) of
    Just prior | prior==cmd -> Left "already_consumed"
               | otherwise -> Left "request_conflict"
    Nothing -> pure ()
  unless (currentEpoch proof==generation a) (Left "ownership_lost")
  unless (version a==expected) (Left "reservation_conflict")
  Order original p n state <- requireOrder k a
  let active = state==Live || state==Uncertain
  (action,next) <- case cmd of
    Open request -> do
      unless (request==original) (Left "request_conflict")
      unless (state==Reserved expected (generation a)) (Left "invalid_reservation")
      when (available a<0) (Left "insufficient_limit")
      pure (Exposure, Uncertain)
    Cancel _ _ -> do
      when (M.member ident (orders a)) (Left "request_conflict")
      unless active (Left "pending_order")
      pure (Reduction k,Cancelling ident (state==Live))
    Reprice _ _ target -> do
      when (M.member ident (orders a)) (Left "request_conflict")
      unless (state==Live) (Left "pending_order")
      when (target<=0 && wallet a/=R.empty) (Left "invalid_price")
      when (available a<0) (Left "insufficient_limit")
      validated <- bounded target
      pure (Exposure,Amending ident validated)
  when (action==Exposure) (requireClear a)
  case authorize (scopeOf original) action grant proof of
    Block err -> Left err
    Hold err -> Left err
    Pass -> do
      advanced <- replace (Order original p n next) a
      let recorded = advanced { issued=M.insert ident cmd (issued a) }
      pure (recorded,Issued cmd (version recorded))

data Notice = Acknowledged !Text | Denied !Text | Trade !Text !Text !Natural
            | PricedTrade !Text !Text !Natural !Charge | Settle !Text !Text
            | CancelFinal !Text !Natural | AmendFinal !Text deriving (Eq,Show)
data Update = Changed | Duplicate | AppliedFill !Scope !Natural deriving (Eq,Show)

-- Match asynchronous replies by command ID. A late acknowledgement cannot
-- revive a closed order or replace the current amendment.
applyNotice :: Notice -> Account -> Either Text (Account,Update)
applyNotice notice a = case notice of
  Trade k ident size -> fill k ident size Nothing
  PricedTrade k ident size charge -> fill k ident size (Just charge)
  Settle k ident -> do
    checkOrder k a
    let link = (k,ident)
    case (M.lookup link (trades a),M.lookup link (payments a)) of
      (Nothing,_) -> Left "recovery_required"
      (Just (Match _ Nothing),_) -> Left "invalid_fill"
      (_,Nothing) -> pure (a,Duplicate)
      (_,Just payment) -> do
        updated <- R.settle payment (wallet a)
        pure (a {wallet=updated,payments=M.delete link (payments a),change=version a+1}, Changed)
  Acknowledged ident -> modifyIssued ident $ \cmd p _ state -> case (cmd,state) of
    (Open _, Uncertain) -> Right (p,Live)
    (Open _, Cancelling pending False) -> Right (p,Cancelling pending True)
    _ -> Right (p,state)
  Denied ident -> modifyIssued ident $ \cmd p n state -> case (cmd,state) of
    (Open _,Uncertain) | n==0 -> Right (p,Closed Rejected)
    (Open _,Closed Rejected) -> Right (p,state)
    (Cancel _ _,Cancelling pending known) | pending==ident -> Right (p,if known || n>0 then Live else Uncertain)
    (Reprice _ _ _,Amending pending _) | pending==ident -> Right (p,Live)
    (Cancel _ _,Closed Filled) -> Right (p,state)
    (Reprice _ _ _,Closed Filled) -> Right (p,state)
    _ -> Left "recovery_required"
  CancelFinal ident cumulative -> modifyIssued ident $ \cmd p n state -> case (cmd,state) of
    (Cancel _ _,Cancelling pending _) | pending==ident && cumulative==n -> Right (p,Closed Cancelled)
    (Cancel _ _,Closed _) | cumulative==n -> Right (p,state)
    _ -> Left "recovery_required"
  AmendFinal ident -> modifyIssued ident $ \cmd p _ state -> case (cmd,state) of
    (Reprice _ _ proposed,Amending pending newPrice) | pending==ident && proposed==newPrice -> Right (proposed,Live)
    (Reprice _ _ _,Closed Filled) -> Right (p,state)
    _ -> Left "recovery_required"
  where
    fill k ident size actual = do
      unless (size>0 && validName ident) (Left "invalid_fill")
      when (S.member (k,ident) (disputes a)) (Left "reconciliation_required")
      current@(Order details p n state) <- requireOrder k a
      case M.lookup (k,ident) (trades a) of
        Just (Match old terms)
          | old==size && actual==terms -> pure (a,Duplicate)
          | otherwise -> Left "conflict"
        Nothing -> do
          unless (consumed k a && size <= leaves current) (Left "recovery_required")
          let left = afterTrade (toInteger (quantity details)) (toInteger n) (toInteger size)
              next | left==0 = Closed Filled
                   | state==Uncertain = Live
                   | otherwise = state
          updated <- replace (Order details p (n+size) next) a
          (assets,payment) <- R.match (direction details) (marketOf details) p size actual (wallet updated)
          let posted = M.insert (k,ident) (Match size actual) (trades a)
              pending = maybe (payments a) (\x -> M.insert (k,ident) x (payments a)) payment
          pure (updated {wallet=assets,trades=posted,payments=pending}, AppliedFill (scopeOf details) size)
    modifyIssued ident f
      | Just prior <- M.lookup ident (resolutions a) =
          if prior==notice || notice==Acknowledged ident then pure (a,Duplicate)
          else Left "conflict"
      | otherwise = update ident f
    update ident f = do
      cmd <- maybe (Left "recovery_required") Right (M.lookup ident (issued a))
      when (notice/=Acknowledged ident) (checkOrder (commandOrder cmd) a)
      Order details p n state <- requireOrder (commandOrder cmd) a
      (p',state') <- f cmd p n state
      let next = if notice==Acknowledged ident then a
                 else a { resolutions=M.insert ident notice (resolutions a) }
      if p==p' && state==state' && notice==Acknowledged ident then pure (a,Duplicate)
      else do
        updated <- replace (Order details p' n state') next
        pure (updated, Changed)
