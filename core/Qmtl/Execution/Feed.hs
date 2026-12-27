{-# LANGUAGE OverloadedStrings #-}
-- | A recording has exact successors. Only a full snapshot can restore
-- continuity. Disconnecting never forgets an observed position.
module Qmtl.Execution.Feed
  ( Feed, Kind(..), Outcome(..), disconnect, observe, latest ) where

import qualified Data.Map.Strict as M
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Strategy.Definition (validName)

data Kind = Increment | Snapshot deriving (Eq,Show)
data Outcome = Recorded | Repeated | Withheld !Text deriving (Eq,Show)
data Position = Ready !Natural !Integer | Gap !Natural !Integer | Conflict !Natural !Integer
  deriving (Eq,Show)
data Other = Retired | Pending !Position deriving (Eq,Show)
-- The selected position is read on every cut. Only a different session
-- needs to consult the history of candidates and retired sources.
data Feed = Disconnected | Feed !Text !Position !(M.Map Text Other) deriving (Eq,Show)

latest :: Feed -> Maybe (Text,Natural,Integer)
latest (Feed key (Ready n expiry) _) = Just (key,n,expiry)
latest _ = Nothing

interrupt :: Position -> Position
interrupt (Ready n expiry) = Gap n expiry
interrupt position = position

disconnect :: Maybe Feed -> Feed
disconnect (Just (Feed key position others)) = Feed key (interrupt position) others
disconnect _ = Disconnected

-- A refusal can itself be new evidence. In particular an expired successor
-- or a conflicting copy invalidates an earlier cut on replay too.
observe :: Integer -> Kind -> Text -> Natural -> Integer -> Maybe Feed
        -> Either Text (Feed,Outcome)
observe now kind key n expiry prior
  | not (validName key) || n==0 || expiry<0 = Left "invalid_quote"
  | otherwise = case active of
      Disconnected -> advance (prior==Nothing && n==1)
      Feed current position others
        | key==current -> compareWith position
        | otherwise -> case M.lookup key others of
            Just Retired -> Left "retired_session"
            Just (Pending seen) -> compareWith seen
            Nothing -> advance False
  where
    active = maybe Disconnected id prior
    full = kind==Snapshot
    compareWith (Ready old limit) = check True old limit
    compareWith (Gap old limit) = check False old limit
    compareWith (Conflict old _)
      | n < old = Left "stale_quote"
      | n == old = Left "quote_conflict"
      | otherwise = advance False
    check ready old limit
      | n < old = Left "stale_quote"
      | n > old = advance (ready && n==old+1)
      | expiry /= limit = write (Conflict n limit) (Withheld "quote_conflict")
      | full && not ready = advance False
      | otherwise = Right (active,Repeated)
    advance continuous = write position result
      where
        position | full || continuous = Ready n expiry
                 | otherwise = Gap n expiry
        result | now>=expiry = Withheld "stale_quote"
               | otherwise = Recorded
    write position result = Right (select position,result)
    select position = case active of
      Disconnected -> Feed key position M.empty
      Feed current previous others
        | current==key -> Feed key position others
        | Ready{} <- position -> Feed key position (M.insert current Retired (M.delete key others))
        | otherwise -> Feed current (interrupt previous) (M.insert key (Pending position) others)
