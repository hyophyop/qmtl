{-# LANGUAGE OverloadedStrings #-}
-- | SDK-STRATEGY-IR. Only this module can bind an unchecked declaration to
-- a decision. There is no operation for clocks, I/O, or command submission.
module Qmtl.Strategy.Definition
  ( Draft(..), Rule(..), Expression(..), Primitive(..), Registration(..)
  , Port, Refusal(..), Program, Decision(..), Trigger(..), Lifetime(..)
  , compile, decision, primaryMarket, marketNames, triggers, connections, parameters
  , evaluate, bounded, validName
  ) where

import Control.Monad (unless, when)
import Data.Bifunctor (first)
import qualified Data.Map.Strict as M
import Data.List (sort)
import Data.Foldable (foldlM)
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)
import Qmtl.Plan (Ports, bindings, ports)
import Qmtl.Strategy.Types
import qualified Qmtl.Strategy.Composition as C

data Primitive = Add | Subtract | Minimum | Maximum deriving (Eq, Show)
data Expression = Spread | Signal | Constant !Integer
                | Binary !Primitive !Expression !Expression deriving (Eq, Show)
data Registration = Registration !Text !Natural !Expression deriving (Eq, Show)
data Rule = Goal !Integer !Natural
          | Make !Integer !Natural !Natural !Natural !(Maybe Natural) !(Maybe Registration)
          | Compare !Integer !Natural !Natural
          | Compose !C.Body deriving (Eq, Show)
data Draft = Draft ![Text] ![Text] ![Port] !Rule deriving (Eq, Show)
data Decision
  = Target !Text !Integer !Natural
  | Quotes !Text !Ports !Integer !Natural !Natural !Natural !Lifetime !(Maybe Registration)
  | Cross !Text !Text !Ports !Integer !Natural !Natural
  | Composed !C.Checked
  deriving (Eq, Show)

-- A decision can be inspected, but the interpreter requires a checked Program.
data Program = Program !Decision ![Port] !Rule deriving (Eq, Show)

decision :: Program -> Decision
decision (Program d _ _) = d

parameters :: Program -> Rule
parameters (Program _ _ p) = p

connections :: Program -> [Port]
connections (Program _ ps _) = ps

primaryMarket :: Program -> Text
primaryMarket p = case decision p of
  Target x _ _ -> x
  Quotes x _ _ _ _ _ _ _ -> x
  Cross x _ _ _ _ _ -> x
  Composed c -> C.primary c

marketNames :: Program -> [Text]
marketNames p = case decision p of
  Cross x y _ _ _ _ -> [x,y]
  Composed c -> C.markets c
  _ -> [primaryMarket p]

triggers :: Program -> [Trigger]
triggers p = case decision p of
  Composed c -> C.triggers c
  Target {} -> [OnBar]
  Quotes _ _ _ _ _ _ (Expiring _) _ -> [OnQuote,OnFill,OnTimer]
  _ -> [OnQuote]

-- Validate every intermediate. Reassociation across an overflow is observable.
evaluate :: Integer -> Integer -> Expression -> Either Text Integer
evaluate raw signal = go
  where
    go Spread = bounded raw
    go Signal = bounded signal
    go (Constant n) = bounded n
    go (Binary op a b) = do
      x <- go a
      y <- go b
      bounded $ case op of
        Add -> x+y
        Subtract -> x-y
        Minimum -> min x y
        Maximum -> max x y

compile :: Draft -> Either Refusal Program
compile (Draft names events refs (Compose body)) = do
  program <- C.check names events refs body
  let prices fields = [(key,"quote."<>field,"ticks") | (key,field) <- bindings fields]
  case C.legacy program of
    Just (C.Position threshold size) -> compile $ Draft names events
      [("close","bar.close","ticks")] (Goal threshold size)
    Just (C.Pair fields cutoff size ttl) -> compile $ Draft names events (prices fields) (Compare cutoff size ttl)
    Just (C.Maker fields minimumEdge width cap size ttl) -> compile $ Draft names events
      (prices fields ++ [("bars","closed.minute","bars"),("owned","self.inventory","lots")])
      (Make minimumEdge width cap size ttl Nothing)
    Nothing -> pure (Program (Composed program) (sort refs) (Compose (C.normalized program)))
compile (Draft markets requested items rule) = do
  unless (all validName markets) (deny "unsupported_market" "markets")
  table <- foldlM addPort M.empty items
  mapM_ (checkPort schema) items
  mapM_ (\name -> unless (M.member name table) (deny "missing_port" name)) (M.keys schema)
  let bound = [(name,field) | (name,source,_) <- items, name=="lhs" || name=="rhs",
                              Just field <- [T.stripPrefix "quote." source]]
      checked = first (\code -> Refusal code "spread") (ports bound)
  result <- case (rule,markets) of
    (Goal cutoff size,[market]) -> do
      requireTriggers ["bar"]
      checkTicks cutoff
      positive "lots" size
      pure (Target market cutoff size)
    (Make cutoff width cap size ttl registered,[market]) -> do
      life <- case ttl of
        Nothing -> requireTriggers ["quote"] >> pure UntilNextQuote
        Just t -> do
          positive "ttl_ms" t
          requireTriggers ["quote","fill","timer"]
          pure (Expiring t)
      checkTicks cutoff
      checkTicks (toInteger width)
      positive "ceiling" cap
      positive "lots" size
      when (size > cap) (deny "invalid_size" "lots")
      case registered of
        Nothing -> pure ()
        Just (Registration name rev expr) -> do
          unless (validName name && rev == 1) (deny "no_artifact" "filter")
          checkExpr (0::Int) expr
      p <- checked
      pure (Quotes market p cutoff width cap size life registered)
    (Compare cutoff size ttl,[x,y]) | x /= y -> do
      requireTriggers ["quote"]
      positive "ttl_ms" ttl
      positive "lots" size
      checkTicks cutoff
      p <- checked
      pure (Cross x y p cutoff size ttl)
    _ -> deny "unsupported_alignment" "markets"
  pure (Program result (sort items) rule)
  where
    deny code field = Left (Refusal code field)
    checkTicks v = first (\code -> Refusal code "ticks") (() <$ bounded v)
    checkExpr depth expr
      | depth > 8 = deny "unsupported_operation" "filter"
      | otherwise = case expr of
          Constant n -> checkTicks n
          Binary _ l r -> checkExpr (depth+1) l >> checkExpr (depth+1) r
          _ -> pure ()
    positive field n = unless (n > 0 && n <= 9223372036854775807) (deny "invalid_size" field)
    requireTriggers xs = unless (sort xs == sort requested) (deny "unsupported_trigger" "triggers")
    addPort acc (name,source,_) =
      if M.member name acc then deny "duplicate_port" name else pure (M.insert name source acc)
    checkPort allowed (name,source,unit)
      | "label." `T.isPrefixOf` source = deny "noncausal_input" name
      | source /= "self.inventory" && ".inventory" `T.isSuffixOf` source = deny "foreign_state" name
      | Just (options,expected) <- M.lookup name allowed =
          if source `notElem` options then deny "invalid_port" name
          else unless (unit == expected) (deny "type_mismatch" name)
      | otherwise = deny "invalid_port" name
    ticks = (["quote.ask","quote.bid"],"ticks")
    common = [("lhs",ticks),("rhs",ticks)]
    schema = M.fromList $ case rule of
      Goal {} -> [("close",(["bar.close"],"ticks"))]
      Make _ _ _ _ _ r -> common ++
        [("owned",(["self.inventory"],"lots")),("bars",(["closed.minute"],"bars"))] ++
        [("signal",(["observed.signal"],"ticks")) | Just _ <- [r]]
      Compare {} -> common
