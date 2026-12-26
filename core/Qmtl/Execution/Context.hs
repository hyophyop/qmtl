{-# LANGUAGE OverloadedStrings #-}
-- | The current executor cut. No request can override a later quote, an
-- applied revocation or a required failure domain with older evidence.
module Qmtl.Execution.Context
  ( Environment, initial, Change(..), change, Cut(..), validate, preview, ruleFor
  ) where

import Control.Monad (unless,when)
import qualified Data.Map.Strict as M
import Data.Text (Text)
import Numeric.Natural (Natural)
import Qmtl.Execution.Authority
import Qmtl.Execution.Venue
import Qmtl.Strategy.Definition (validName)

data Feed = Current !Text !Natural !Integer | Missing deriving (Eq,Show)
data Environment = Environment
  { rulesByMarket :: !(M.Map Text Rules)
  , grants :: !(M.Map (Scope,Activity) (Natural,Permit))
  , feeds :: !(M.Map Text Feed)
  , recovery :: !Coverage
  } deriving (Eq,Show)

data Change = Install !Natural !Permit
            | Revoke !Scope !Activity !Natural !Integer
            | Quote !Text !Text !Natural !Integer
            | Disconnect !Text
            | Resync !Text !Text !Natural !Integer
            deriving (Eq,Show)

-- Only medium, deadline, ownership and the observation the proposal used
-- are supplied by the caller. The executable cut comes from the reducer.
data Cut = Cut
  { expectedEpoch :: !Natural, due :: !Integer
  , observation :: !(Maybe (Text,Natural)), channel :: !Bool
  , evidence :: !(Maybe Coverage), caughtUp :: !Bool
  } deriving (Eq,Show)

initial :: Coverage -> [Rules] -> Either Text Environment
initial coverage items
  | null items || M.size byMarket/=length items = Left "unsupported_rule"
  | otherwise = Right (Environment byMarket M.empty M.empty coverage)
  where byMarket = M.fromList [(venue r,r) | r <- items]

ruleFor :: Environment -> Text -> Either Text Rules
ruleFor env market = maybe (Left "unsupported_market") Right (M.lookup market (rulesByMarket env))

change :: Integer -> Change -> Environment -> Either Text Environment
change now event env = case event of
  Install rev policy -> do
    let key = (holder policy,purpose policy)
    when (rev==0 || epoch policy==0 || installedAt policy/=Nothing ||
          maybe False (>now) (revokedAt policy)) (Left "invalid_policy")
    _ <- ruleFor env (marketOf (holder policy))
    case M.lookup key (grants env) of
      Just (old,prior)
        | old==rev && prior==policy -> pure env
        | old>=rev || epoch prior > epoch policy -> Left "stale_policy"
      _ -> pure (install key rev policy)
  Revoke owner action rev committed -> do
    let key = (owner,action)
    (old,prior) <- lookupGrant env owner action
    unless (old==rev && committed<=now &&
            maybe True (==committed) (revokedAt prior)) (Left "stale_policy")
    case installedAt prior of
      Just _ -> pure env
      Nothing -> pure (install key rev prior {revokedAt=Just committed,installedAt=Just now})
  Disconnect m -> update m Missing
  Resync m session n expiry -> readQuote m session n expiry
  Quote m session n expiry -> case M.lookup m (feeds env) of
    Nothing | n==1 -> readQuote m session n expiry
    Just (Current before prior _) | before==session && prior+1==n ->
      readQuote m session n expiry
    _ -> update m Missing
  where
    install key rev policy = env {grants=M.insert key (rev,policy) (grants env)}
    update m state = do
      _ <- ruleFor env m
      pure env {feeds=M.insert m state (feeds env)}
    readQuote m session n expiry = do
      unless (validName session && n>0 && expiry>=now) (Left "invalid_quote")
      update m (Current session n expiry)

marketOf :: Scope -> Text
marketOf s = let (_,_,_,m) = coordinates s in m

lookupGrant :: Environment -> Scope -> Activity -> Either Text (Natural,Permit)
lookupGrant env owner action =
  maybe (Left "missing_authority") Right (M.lookup (owner,action) (grants env))

validate :: Environment -> Integer -> Natural -> Scope -> Activity -> Cut
         -> Either Text (Permit,Evidence)
validate env now ownerEpoch owner action cut = do
  unless (expectedEpoch cut==ownerEpoch) (Left "ownership_lost")
  (_,permit) <- lookupGrant env owner action
  let (complete,fresh) = case M.lookup (marketOf owner) (feeds env) of
        Just (Current session n expiry) -> (True,observation cut==Just (session,n) && now<expiry)
        _ -> (False,False)
      proof = Evidence now (due cut) ownerEpoch complete fresh (channel cut) (evidence cut)
                (recovery env) (caughtUp cut)
  pure (permit,proof)

-- A proposal may be reserved while its durable transmission record is
-- pending. This preliminary check never returns a permit or an Issued value.
preview :: Environment -> Integer -> Natural -> Scope -> Activity -> Cut -> Either Text ()
preview env now ownerEpoch owner action cut = do
  (permit,proof) <- validate env now ownerEpoch owner action cut
  case authorize owner action permit proof {recordReady=Just (recovery env)} of
    Pass -> pure ()
    Block why -> Left why
    Hold why -> Left why
