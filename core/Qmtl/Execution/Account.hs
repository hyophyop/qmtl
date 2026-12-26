{-# LANGUAGE OverloadedStrings #-}
-- | One account reservation authority. The limit is expressed in lots of
-- unit risk. Execution prices and cash fees belong to the settlement ledger.
module Qmtl.Execution.Account
  ( Account, account, version, generation, capacity, used, reserved, available
  , handover, resize, Submission, buy, orderId, scopeOf, price, quantity
  , Status(..), Close(..), Order, order, offer, leaves, status, filled, working
  , Command(..), commandId, commandOrder, Issued, instruction, issuedVersion
  , restoreWorking, reserve, consume, discardUnsent, Notice(..), Update(..), applyNotice
  , positionDelta, consumed, orderList
  ) where

import Control.Monad (unless, when)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Execution.Authority
import Qmtl.Execution.Arithmetic (afterTrade)
import Qmtl.Strategy.Definition (bounded,validName)

data Submission = Buy !Text !Scope !Integer !Natural deriving (Eq,Show)

buy :: Text -> Scope -> Integer -> Natural -> Either Text Submission
buy ident owner ticks size
  | not (validName ident) || size==0 || size>9223372036854775807 = Left "invalid_order"
  | otherwise = Buy ident owner <$> bounded ticks <*> pure size

orderId :: Submission -> Text
orderId (Buy k _ _ _) = k

scopeOf :: Submission -> Scope
scopeOf (Buy _ s _ _) = s

price :: Submission -> Integer
price (Buy _ _ p _) = p

quantity :: Submission -> Natural
quantity (Buy _ _ _ q) = q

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

data Account = Account
  { key :: !Text, maxRisk :: !Natural, change :: !Natural, ownerEpoch :: !Natural
  , orders :: !(M.Map Text Order), issued :: !(M.Map Text Command)
  , resolutions :: !(M.Map Text Notice)
  , trades :: !(M.Map (Text,Text) Natural)
  , booked :: !Natural, outstanding :: !Natural
  , positions :: !(M.Map Scope Natural)
  } deriving (Eq,Show)

account :: Text -> Natural -> Either Text Account
account name limit
  | not (validName name) = Left "invalid_scope"
  | otherwise = Right (Account name limit 0 1 M.empty M.empty M.empty M.empty 0 0 M.empty)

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

positionDelta :: Scope -> Account -> Natural
positionDelta owner a = M.findWithDefault 0 owner (positions a)

-- Sole writer of the order map and its projections. An existing immutable
-- submission cannot change owner. Retain closed orders for late notices
-- without traversing them on unrelated quotes. Each old contribution is
-- already included in the account projection before it is removed.
replace :: Order -> Account -> Account
replace next a =
  let ident = orderId (offer next)
      owner = scopeOf (offer next)
      previous = order ident a
      old field = maybe 0 field previous
      adjusted field total = total - old field + field next
      position = adjusted filled (positionDelta owner a)
      owners | old filled==filled next = positions a
             | otherwise = M.insert owner position (positions a)
  in a { orders=M.insert ident next (orders a), change=version a+1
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
  let next = replace (Order prior (price prior) 0 Live) a
  pure next {issued=M.singleton ident (Open prior)}

reserve :: Natural -> Natural -> Submission -> Account -> Either Text Account
reserve expected epochNo request a
  | Just prior <- order ident a =
      if offer prior==request then Right a else Left "request_conflict"
  | consumed ident a = Left "request_conflict"
  | name /= key a = Left "wrong_scope"
  | epochNo /= generation a = Left "ownership_lost"
  | expected /= version a = Left "reservation_conflict"
  | toInteger (quantity request)>available a = Left "insufficient_limit"
  | otherwise = Right (replace (Order request (price request) 0 (Reserved (expected+1) epochNo)) a)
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
    Reserved _ _ | not (consumed k a) -> pure (replace (Order original p n (Closed NeverSent)) a)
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
      validated <- bounded target
      pure (Exposure,Amending ident validated)
  case authorize (scopeOf original) action grant proof of
    Block err -> Left err
    Hold err -> Left err
    Pass -> do
      let advanced = replace (Order original p n next) a
          recorded = advanced { issued=M.insert ident cmd (issued a) }
      pure (recorded,Issued cmd (version recorded))

data Notice = Acknowledged !Text | Denied !Text | Trade !Text !Text !Natural
            | CancelFinal !Text !Natural | AmendFinal !Text deriving (Eq,Show)
data Update = Changed | Duplicate | AppliedFill !Scope !Natural deriving (Eq,Show)

-- Match asynchronous replies by command ID. A late acknowledgement cannot
-- revive a closed order or replace the current amendment.
applyNotice :: Notice -> Account -> Either Text (Account,Update)
applyNotice notice a = case notice of
  Trade k ident size -> do
    unless (size>0 && validName ident) (Left "invalid_fill")
    current@(Order details p n state) <- requireOrder k a
    case M.lookup (k,ident) (trades a) of
      Just old | old==size -> pure (a,Duplicate)
               | otherwise -> Left "conflict"
      Nothing -> do
        unless (consumed k a && size <= leaves current) (Left "recovery_required")
        let left = afterTrade (toInteger (quantity details)) (toInteger n) (toInteger size)
            next | left==0 = Closed Filled
                 | state==Uncertain = Live
                 | otherwise = state
            updated = replace (Order details p (n+size) next) a
        pure (updated {trades=M.insert (k,ident) size (trades a)}, AppliedFill (scopeOf details) size)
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
    modifyIssued ident f
      | Just prior <- M.lookup ident (resolutions a) =
          if prior==notice || notice==Acknowledged ident then pure (a,Duplicate)
          else Left "conflict"
      | otherwise = update ident f
    update ident f = do
      cmd <- maybe (Left "recovery_required") Right (M.lookup ident (issued a))
      Order details p n state <- requireOrder (commandOrder cmd) a
      (p',state') <- f cmd p n state
      let next = if notice==Acknowledged ident then a
                 else a { resolutions=M.insert ident notice (resolutions a) }
      if p==p' && state==state' && notice==Acknowledged ident then pure (a,Duplicate)
      else pure (replace (Order details p' n state') next, Changed)
