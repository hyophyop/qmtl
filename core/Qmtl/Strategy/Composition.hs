{-# LANGUAGE GADTs, OverloadedStrings, StandaloneDeriving #-}
-- | The constructor of Checked and the typed expression constructors are private.
-- An evaluator cannot read next state, an action capability, or an untyped port.
module Qmtl.Strategy.Composition
  ( Term(..), Body(..), Update, Checked, check, primary, markets, triggers, normalized, legacy, windows
  , ttl, Private, initial, snapshot, Request(..), Outcome(..), step
  ) where

import Control.Monad (unless, when)
import Data.Bifunctor (first)
import Data.Foldable (foldlM)
import Data.List (sort, sortOn)
import qualified Data.Map.Strict as M
import qualified Data.Set as S
import Data.Monoid (First(..))
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)
import Qmtl.Strategy.Types

-- Terms cross the protocol boundary. Only typed expressions are executed.
data Term = Read !Text | Previous !Text | Next !Text
          | Ticks !Integer | Lots !Integer | Boolean !Bool
          | Width !Term !Integer | Binary !Text !Term !Term
          | Choose !Term !Term !Term | Bid !Text !Term !Term | Empty | Command !Text
          | Unknown !Text
          deriving (Eq,Show)
type Update = (Text,Bool,Term)
data Body = Body !Text ![Update] !Term !(Maybe (Natural,[Text])) deriving (Eq,Show)

data Tick
data Lot
newtype Amount u = Amount Integer deriving (Eq,Show)
data Request = Want !Integer !Natural | Clear deriving (Eq,Show)
data Comparison = AtLeast | AtMost deriving (Eq,Show)

data Expr a where
  Price :: !Text -> !Bool -> Expr (Amount Tick)
  Inventory :: Expr (Amount Lot)
  Range :: !Natural -> Expr (Amount Tick)
  Prior :: !Text -> Expr Bool
  Literal :: (Eq a, Show a) => !a -> Expr a
  Difference :: !(Expr (Amount Tick)) -> !(Expr (Amount Tick)) -> Expr (Amount Tick)
  Plus :: !(Expr (Amount u)) -> !(Expr (Amount u)) -> Expr (Amount u)
  ComparePrice :: !Comparison -> !(Expr (Amount Tick)) -> !(Expr (Amount Tick)) -> Expr Bool
  CompareSize :: !Comparison -> !(Expr (Amount Lot)) -> !(Expr (Amount Lot)) -> Expr Bool
  Both :: !(Expr Bool) -> !(Expr Bool) -> Expr Bool
  Select :: !(Expr Bool) -> !(Expr a) -> !(Expr a) -> Expr a
  Post :: !(Expr (Amount Tick)) -> !(Expr (Amount Lot)) -> Expr Request

deriving instance Eq (Expr a)
deriving instance Show (Expr a)

data Some = PriceValue !(Expr (Amount Tick)) | SizeValue !(Expr (Amount Lot))
          | Test !(Expr Bool) | Output !(Expr Request) | Bars
data Checked = Checked
  { primary :: !Text, triggers :: ![Trigger], normalized :: !Body
  , writes :: !(M.Map Text (Expr Bool)), output :: !(Expr Request), windows :: !(S.Set Natural)
  } deriving (Eq,Show)

markets :: Checked -> [Text]
markets p = [primary p]

ttl :: Checked -> Maybe Natural
ttl program = let Body _ _ _ expiry = normalized program in fst <$> expiry

-- Exact compatibility, with no folding, reassociation or substitution of a
-- different minimum, scope or lot count. Legacy validation still applies.
legacy :: Checked -> Maybe (Integer,Natural,Natural,Natural,Maybe Natural)
legacy c
  | [m] <- markets c
  , Body "buy" [] (Choose condition yes Empty) _ <- normalized c
  , Bid "buy" (Read px) (Lots n) <- yes
  , Binary "and@1" (Binary "and@1" a b) cap <- condition
  , Binary "ge@1" (Binary "subtractTicks@1" (Read ask) (Read bid)) (Ticks floor') <- a
  , Binary "le@1" (Width (Read bars) 60) (Ticks limit) <- b
  , Binary "le@1" (Binary "add@1" (Read owned) (Lots add)) (Lots ceiling') <- cap
  , [ask,bid,bars,owned] == map (m<>) [".ask",".bid",".minute",".inventory"]
  , px==bid, n==add, n>0, ceiling'>=n, limit>=0
  , triggers c == if ttl c==Nothing then [OnQuote] else [OnQuote,OnFill,OnTimer]
  = Just (floor',fromInteger limit,fromInteger ceiling',fromInteger n,ttl c)
  | otherwise = Nothing

deny :: Text -> Text -> Either Refusal a
deny code = Left . Refusal code

identifier :: Text -> Bool
identifier key = validName key && T.take 1 key `notElem` ["_","-"]

check :: [Text] -> [Text] -> [Port] -> Body -> Either Refusal Checked
check names events refs (Body managed changes result expiry) = do
  market <- case names of
    [x] | identifier x -> pure x
    _ -> deny "unsupported_alignment" "markets"
  unless (managed=="buy") (deny "unauthorized_effect" managed)
  let eventsToRun = [OnQuote] ++ [OnFill | "fill" `elem` events] ++ [OnTimer | "timer" `elem` events]
  unless (sort events==sort (["quote"] ++ ["fill" | OnFill `elem` eventsToRun] ++ ["timer" | OnTimer `elem` eventsToRun]))
    (deny "unsupported_trigger" "triggers")
  case expiry of
    Just (t,["invalidate","withdraw"]) | OnTimer `elem` eventsToRun ->
      unless (t>0 && t<=9223372036854775807) (deny "invalid_size" "ttl_ms")
    Nothing | OnTimer `notElem` eventsToRun -> pure ()
    _ -> deny "unsupported_trigger" "expiry"
  when (length changes>32) (deny "buffer_limit" "updates")
  stateKeys <- foldlM addKey S.empty changes
  inputs <- foldlM (bind market) M.empty refs
  let infer = lower stateKeys inputs
      update (k,_,expr) = (,) k <$> (infer k expr >>= truth k)
      ordered = sortOn (\(k,_,_) -> k) changes
  setters <- M.fromList <$> traverse update ordered
  action <- infer managed result >>= desire managed
  let terms = map nodes (result:[x | (_,_,x)<-changes])
      needed = S.fromList [k | Read k <- concat terms]
      ranges = S.fromList [fromInteger n | Width _ n <- concat terms]
  when (any ((>8192) . length) terms) (deny "buffer_limit" "expression")
  case S.lookupMin (M.keysSet inputs S.\\ needed) of
    Just field -> deny "invalid_port" field
    Nothing -> pure (Checked market eventsToRun (Body managed ordered result expiry) setters action ranges)
  where
    addKey seen (k,_,_) = do
      unless (identifier k) (deny "invalid_port" k)
      when (S.member k seen) (deny "conflicting_write" k)
      pure (S.insert k seen)

bind :: Text -> M.Map Text Some -> Port -> Either Refusal (M.Map Text Some)
bind market table (name,source,unit) = do
  when (M.member name table) (deny "duplicate_port" name)
  let schema =
        [(".ask","quote.ask","ticks", PriceValue (Price market True))
        ,(".bid","quote.bid","ticks", PriceValue (Price market False))
        ,(".minute","closed.minute","bars", Bars)
        ,(".inventory","self.inventory","lots", SizeValue Inventory)]
  case [(field,u,value) | (suffix,field,u,value)<-schema, name==market<>suffix] of
    [(field,u,value)] -> do
      when ("label." `T.isPrefixOf` source) (deny "noncausal_input" name)
      when (source/="self.inventory" && ".inventory" `T.isSuffixOf` source) (deny "foreign_state" "inventory")
      unless (source==field) (deny "invalid_port" name)
      unless (unit==u) (deny "type_mismatch" name)
      pure (M.insert name value table)
    _ -> deny "invalid_port" name

nodes :: Term -> [Term]
nodes term = term : case term of
  Width t _ -> nodes t
  Binary _ a b -> nodes a ++ nodes b
  Choose c y n -> nodes c ++ nodes y ++ nodes n
  Bid _ p n -> nodes p ++ nodes n
  _ -> []

price :: Text -> Some -> Either Refusal (Expr (Amount Tick))
price _ (PriceValue x) = pure x
price field _ = deny "type_mismatch" field
size :: Text -> Some -> Either Refusal (Expr (Amount Lot))
size _ (SizeValue x) = pure x
size field _ = deny "type_mismatch" field
truth :: Text -> Some -> Either Refusal (Expr Bool)
truth _ (Test x) = pure x
truth field _ = deny "type_mismatch" field
desire :: Text -> Some -> Either Refusal (Expr Request)
desire _ (Output x) = pure x
desire field _ = deny "type_mismatch" field

lower :: S.Set Text -> M.Map Text Some -> Text -> Term -> Either Refusal Some
lower keys inputs = go
  where
    go at term = case term of
      Read k
        | "label." `T.isPrefixOf` k -> deny "noncausal_input" at
        | Just x <- M.lookup k inputs -> pure x
        | ".inventory" `T.isSuffixOf` k -> deny "foreign_state" "inventory"
        | otherwise -> deny "invalid_port" k
      Previous k | k `S.member` keys -> pure (Test (Prior k))
                 | otherwise -> deny "foreign_state" k
      Next k -> deny "cycle" k
      Ticks n -> PriceValue . Literal . Amount <$> checked at n
      Lots n -> SizeValue . Literal . Amount <$> checked at n
      Boolean b -> pure (Test (Literal b))
      Width port count -> do
        value <- go "range.bars" port
        case value of
          Bars -> do
            unless (count>=1 && count<=512) (deny "invalid_size" "count")
            pure (PriceValue (Range (fromInteger count)))
          _ -> deny "type_mismatch" "range.bars"
      Binary op a b -> case op of
        "and@1" -> Test <$> (Both <$> flag "and.lhs" a <*> flag "and.rhs" b)
        "subtractTicks@1" -> PriceValue <$> (Difference <$> money "subtract.lhs" a <*> money "subtract.rhs" b)
        "add@1" -> do
          x <- go "add.lhs" a
          case x of
            PriceValue e -> PriceValue . Plus e <$> money "add.rhs" b
            SizeValue e -> SizeValue . Plus e <$> lots "add.rhs" b
            _ -> deny "type_mismatch" "add.lhs"
        "ge@1" -> comparison AtLeast a b
        "le@1" -> comparison AtMost a b
        _ -> deny "unsupported_operation" at
      Choose condition yes no -> do
        c <- flag "choose.if" condition
        y <- go "choose.yes" yes
        n <- go "choose.no" no
        case y of
          PriceValue v -> PriceValue . Select c v <$> price "choose.no" n
          SizeValue v -> SizeValue . Select c v <$> size "choose.no" n
          Test v -> Test . Select c v <$> truth "choose.no" n
          Output v -> Output . Select c v <$> desire "choose.no" n
          Bars -> deny "type_mismatch" "choose.yes"
      Empty -> pure (Output (Literal Clear))
      Bid who p n -> do
        unless (who=="buy") (deny "unauthorized_effect" who)
        case n of
          Lots v | v<=0 -> deny "invalid_size" "buy.lots"
          _ -> pure ()
        Output <$> (Post <$> money "buy.price" p <*> lots "buy.lots" n)
      Command who -> deny "unauthorized_effect" who
      Unknown name -> deny "unsupported_operation" name
    checked at n = first (\e -> Refusal e at) (bounded n)
    money k expr = go k expr >>= price k
    lots k expr = go k expr >>= size k
    flag k expr = go k expr >>= truth k
    comparison op a b = do
      x <- go "compare.lhs" a
      case x of
        PriceValue e -> Test . ComparePrice op e <$> money "compare.rhs" b
        SizeValue e -> Test . CompareSize op e <$> lots "compare.rhs" b
        _ -> deny "type_mismatch" "compare.lhs"

-- Runtime observations are already frozen by the caller. Missing data is a
-- value distinct from a fault. Only the selected arm may inspect its inputs.
data Private = Private !Natural !(M.Map Text Bool) deriving (Eq, Show)
data Outcome = Unready !Text !(Maybe Integer) | Proposed !Request deriving (Eq,Show)
type Missing = (Text,Maybe Integer)
type Metrics = (First Integer,First Integer)
data Observations = Observations
  { prices :: M.Map Text (Integer,Integer), held :: Natural
  , window :: Natural -> Either Integer Integer, prior :: M.Map Text Bool
  }

initial :: Checked -> Private
initial p = Private 0 (M.fromList [(k,v) | (k,v,_)<-updates])
  where Body _ updates _ _ = normalized p

snapshot :: Private -> (Natural,M.Map Text Bool)
snapshot (Private version values) = (version,values)

-- Applicative composition demands both operands, even for false AND.
-- The outer Either aborts a faulty event. A missing input holds only the
-- writes that depend on it and still contributes observation evidence.
newtype Eval a = Eval { runEval :: Either Text (Metrics,Either Missing a) }

instance Functor Eval where
  fmap f (Eval x) = Eval (fmap (fmap (fmap f)) x)

instance Applicative Eval where
  pure x = Eval (Right (mempty,Right x))
  Eval f <*> Eval x = Eval $ do
    (e,fn) <- f
    (e',arg) <- x
    pure (e<>e',fn <*> arg)

selected :: Eval a -> (a -> Eval b) -> Eval b
selected (Eval condition) proceed = Eval $ do
  (notes,result) <- condition
  case result of
    Left missing -> pure (notes,Left missing)
    Right value -> do
      (next,answer) <- runEval (proceed value)
      pure (notes<>next,answer)

missingValue :: Text -> Maybe Integer -> Eval a
missingValue k t = Eval (Right (mempty,Left (k,t)))

number :: Metrics -> Integer -> Eval (Amount u)
number metric n = Eval $ do
  value <- bounded n
  pure (metric,Right (Amount value))

compareValues :: Comparison -> Amount u -> Amount u -> Bool
compareValues AtLeast (Amount x) (Amount y) = x>=y
compareValues AtMost (Amount x) (Amount y) = x<=y

execute :: Observations -> Expr a -> Eval a
execute obs = go
  where
    go :: Expr b -> Eval b
    go (Literal v) = pure v
    go (Price m ask) = case M.lookup m (prices obs) of
      Nothing -> missingValue "quote" Nothing
      Just (b,a) -> number mempty (if ask then a else b)
    go Inventory = number mempty (toInteger (held obs))
    go (Prior k) = case M.lookup k (prior obs) of
      Nothing -> Eval (Left "recovery_required")
      Just b -> pure b
    go (Range count) = case window obs count of
      Left end -> missingValue "closed.minute" (Just end)
      Right n -> number (mempty,First (Just n)) n
    go (Difference a b) = selected ((,) <$> go a <*> go b) $
      \(Amount x,Amount y) -> number (First (Just (x-y)),mempty) (x-y)
    go (Plus a b) = selected ((,) <$> go a <*> go b) $
      \(Amount x,Amount y) -> number mempty (x+y)
    go (ComparePrice op a b) = compareValues op <$> go a <*> go b
    go (CompareSize op a b) = compareValues op <$> go a <*> go b
    go (Both a b) = (&&) <$> go a <*> go b
    go (Select c y n) = selected (go c) (\b -> go (if b then y else n))
    go (Post price' quantity) = selected ((,) <$> go price' <*> go quantity) $
      \(Amount p,Amount n) -> if n>0 then pure (Want p (fromInteger n)) else Eval (Left "invalid_size")

step :: Checked -> Private -> M.Map Text (Integer,Integer) -> Natural
     -> (Natural -> Either Integer Integer)
     -> Either Text (Private,Outcome,Maybe Integer,Maybe Integer)
step program (Private version values) quotes inventory range = do
  unless (M.keysSet values==M.keysSet (writes program)) (Left "recovery_required")
  let obs = Observations quotes inventory range values
  updates <- traverse (runEval . execute obs) (writes program)
  ((edge,width),choice) <- runEval (execute obs (output program))
  let changed = M.mapMaybe (either (const Nothing) Just . snd) updates
      revision = if M.null changed then version else version+1
      next = Private revision (changed `M.union` values)
      intent = either (uncurry Unready) Proposed choice
  pure (next,intent,getFirst edge,getFirst width)
