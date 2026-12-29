{-# LANGUAGE OverloadedStrings #-}
-- | The proposal binds one observation. No execution or reservation handles.
module Qmtl.Execution.Intent
  ( Terms, terms, Desired, desired, Status(..), Open, outstanding
  , Snapshot, snapshot, Intent, target, weight, limit, Mode(..), quotes
  , Preview, preview, result, Plan(..), Change(..)
  ) where

import Control.Monad (unless, when)
import Data.List (sort)
import Data.List.NonEmpty (NonEmpty, nonEmpty)
import qualified Data.Map.Strict as M
import Data.Maybe (mapMaybe)
import qualified Data.Set as S
import Data.Text (Text)
import Qmtl.Execution.Arithmetic (deficit)
import Qmtl.Execution.Authority (Scope)
import Qmtl.Execution.Venue (Style)
import Qmtl.Forecast.Decision (Side(..))
import Qmtl.Strategy.Definition (validName)

data Terms = Terms !Side !Integer !Integer !Style deriving (Eq,Show)
data Desired = Desired !Terms !Integer deriving (Eq,Show)
data Status = Live | Cancelling | Uncertain deriving (Eq,Show)
-- Order-independent priority when several obligations are unresolved.
data Pending = Expiry | Cancellation | Recovery deriving (Eq,Ord)
data Open = Open !Text !Text !Status !Desired deriving (Eq,Show)
type Versions = (Integer,Integer,Integer,Integer,Integer,Integer,Integer,Integer)
data Snapshot = Snapshot !Scope !Text !Versions !Integer !Integer !Integer !Integer
                         !(S.Set Text) !Bool !(M.Map Text [Open]) deriving (Eq,Show)
data Mode = Full | Partial deriving (Eq,Show)
data Intent = Target !Integer | Direct !Desired !Integer
            | Quotes !Mode !(M.Map Text (Maybe Desired)) deriving (Eq,Show)

data Change = Add !Text !Integer | Supplement !Text !Integer | Cancel !Text !(NonEmpty Text)
  deriving (Eq,Show)
data Plan = Keep | Reconcile !Text | Delta !Side !Integer | Change !(NonEmpty Change)
  deriving (Eq,Show)
data Preview = Preview !(Maybe Integer) !Plan deriving (Eq,Show)

result :: Preview -> (Maybe Integer,Plan)
result (Preview converted plan) = (converted,plan)

within :: Integer -> Bool
within n = abs n <= 9223372036854775807

positive :: Integer -> Bool
positive n = n > 0 && within n

terms :: Side -> Integer -> Integer -> Style -> Either Text Terms
terms side ticks expiry style
  | positive ticks && positive expiry = Right (Terms side ticks expiry style)
  | otherwise = Left "invalid_order"

desired :: Terms -> Integer -> Either Text Desired
desired price lots
  | positive lots = Right (Desired price lots)
  | otherwise = Left "invalid_size"

outstanding :: Text -> Text -> Status -> Desired -> Either Text Open
outstanding name slot status leaves
  | validName name && validName slot = Right (Open name slot status leaves)
  | otherwise = Left "invalid_order"

snapshot :: Scope -> Text -> Versions -> Integer -> Integer -> Integer -> Integer
         -> [Text] -> (Bool,Bool) -> [Open] -> Either Text Snapshot
snapshot scope decision versions@(strategy,observation,policy,allocation,ledger,orders,authority,venue)
         now held positionFill orderFill slots (policyAllows,venueAllows) open = do
  unless (validName decision && all positive [strategy,observation,policy,allocation,ledger,orders,authority,venue]
          && within held && all (\n -> n >= 0 && within n) [now,positionFill,orderFill]) (Left "invalid_input")
  unless (length slots <= 64 && length open <= 64) (Left "invalid_size")
  let managed = S.fromList slots
  unless (S.size managed == length slots) (Left "duplicate_slot")
  unless (all validName slots && all (\(Open _ slot _ _) -> S.member slot managed) open) (Left "wrong_scope")
  unless (S.size (S.fromList [name | Open name _ _ _ <- open]) == length open) (Left "duplicate_order")
  let book = M.fromListWith (++) [(slot,[o]) | o@(Open _ slot _ _) <- open]
  pure (Snapshot scope decision versions now held positionFill orderFill managed (policyAllows && venueAllows) book)

target :: Integer -> Either Text Intent
target lots
  | within lots = Right (Target lots)
  | otherwise = Left "overflow"

weight :: Integer -> Integer -> Integer -> Integer -> Either Text Intent
weight bps capital ticks unit
  | abs bps > 10000 || not (all positive [capital,ticks,unit]) = Left "invalid_size"
  | otherwise = target (quot (capital * bps) (10000 * ticks * unit))

limit :: Desired -> Integer -> Either Text Intent
limit order@(Desired _ lots) filled
  | filled >= 0 && filled <= lots = Right (Direct order filled)
  | otherwise = Left "invalid_fill"

quotes :: Mode -> [(Text, Maybe Desired)] -> Either Text Intent
quotes mode entries
  | length entries > 64 = Left "invalid_size"
  | M.size bySlot /= length entries = Left "duplicate_slot"
  | otherwise = Right (Quotes mode bySlot)
  where bySlot = M.fromList entries

preview :: Snapshot -> Intent -> Either Text Preview
preview (Snapshot _ _ _ now held positionFill orderFill managed replenish book) intent =
  case intent of
    Target lots -> size (Just lots) Nothing (lots - held)
    Direct d@(Desired price@(Terms side _ _ _) lots) filled -> do
      validUntil d
      size Nothing (Just price) (case side of Buy -> lots - filled; Sell -> filled - lots)
    Quotes mode entries -> do
      unless (S.isSubsetOf (M.keysSet entries) managed) (Left "wrong_scope")
      mapM_ (mapM_ validUntil) entries
      let affected = case mode of
            Full -> M.union entries (M.fromSet (const Nothing) managed)
            Partial -> entries
          current = M.restrictKeys book (M.keysSet affected)
          changes = mapMaybe (\(slot,want) -> revise slot want (M.findWithDefault [] slot current))
                             (M.toAscList affected)
      pure (Preview Nothing (checked (concat (M.elems current)) (maybe Keep Change (nonEmpty changes))))
  where
    validUntil (Desired (Terms _ _ expiry _) _) = when (expiry <= now) (Left "invalid_time")
    pending (Open _ _ Uncertain _) = Just Recovery
    pending (Open _ _ Cancelling _) = Just Cancellation
    pending (Open _ _ Live (Desired (Terms _ _ expiry _) _))
      | expiry <= now = Just Expiry
      | otherwise = Nothing
    checked current ready
      | positionFill /= orderFill = Reconcile "mixed_fill"
      | otherwise = case foldr (max . pending) Nothing current of
          Just Recovery -> Reconcile "recovery_required"
          Just Cancellation -> Reconcile "cancel_pending"
          Just Expiry -> Reconcile "expiry_pending"
          Nothing -> ready
    remaining open = sum [n | Open _ _ _ (Desired _ n) <- open]
    size converted price signed = do
      let side = if signed < 0 then Sell else Buy
          lots = abs signed
          open = concat (M.elems book)
          matches (Open _ _ _ (Desired t@(Terms s _ _ _) _)) =
            s == side && maybe True (== t) price
          leaves = remaining open
          missing = deficit lots 0 leaves
          proposal
            | leaves > lots || not (all matches open) = Reconcile "obligation_conflict"
            | missing == 0 = Keep
            | otherwise = Delta side missing
      unless (within lots) (Left "overflow")
      pure (Preview converted (checked open proposal))
    revise slot want open =
      let cancel = Cancel slot <$> nonEmpty (sort [name | Open name _ _ _ <- open])
          leaves = remaining open
          compatible price = all (\(Open _ _ _ (Desired t _)) -> price == t) open
      in case want of
        Nothing -> cancel
        Just (Desired price lots)
          | null open -> Just (Add slot lots)
          | not (compatible price) || leaves > lots -> cancel
          | leaves == lots -> Nothing
          | replenish -> Just (Supplement slot (deficit lots 0 leaves))
          | otherwise -> cancel
