{-# LANGUAGE GADTs, OverloadedStrings, StandaloneDeriving #-}
-- | The constructor of Checked and the typed expression constructors are private.
-- An evaluator cannot read next state, an action capability, or an untyped port.
module Qmtl.Strategy.Composition
  ( Term(..), Body(..), Update, Checked, check, primary, markets, triggers, normalized, legacy, windows
  , Signature, Call(..), ttl, Private, initial, snapshot, Request(..), Outcome(..), step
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
          | Invoke !Signature !Term | Unknown !Text
          deriving (Eq,Show)
type Update = (Text,Bool,Term)
type Signature = (Text,Integer,Text,Integer)
data Body = Body !Text ![Update] !Term !(Maybe (Natural,[Text])) !(Maybe Text)
          | Handle !Text !Signature !(Text,Bool) !Term !Term
          deriving (Eq,Show)

-- Checked programs have exactly one of the two sets of capabilities.
data Method = Graph !(M.Map Text (Expr Bool)) !(Expr Request)
            | Handler !Signature !Text !(Expr Bool) !(Expr (Amount Tick))
            deriving (Eq,Show)
data Call = Unary !Signature !Integer !Integer
          | Confirm !Signature !Bool !Bool !Integer !Request deriving (Eq,Show)

data Tick
data Lot
newtype Amount u = Amount Integer deriving (Eq,Show)
data Request = Want !Integer !Natural | Clear deriving (Eq,Show)
data Comparison = AtLeast | AtMost deriving (Eq,Show)

data Expr a where
  Price :: !Text -> !Bool -> Expr (Amount Tick)
  Inventory :: Expr (Amount Lot)
  Range :: !Natural -> Expr (Amount Tick)
  Apply :: !Signature -> !(Expr (Amount Tick)) -> Expr (Amount Tick)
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
  , peer :: !(Maybe Text), defaults :: !(M.Map Text Bool), method :: !Method, windows :: !(S.Set Natural)
  } deriving (Eq,Show)

markets :: Checked -> [Text]
markets p = primary p : maybe [] pure (peer p)

ttl :: Checked -> Maybe Natural
ttl program = case normalized program of
  Body _ _ _ expiry _ -> fst <$> expiry
  Handle {} -> Nothing

-- Exact compatibility, with no folding, reassociation or substitution of a
-- different minimum, scope or lot count. Legacy validation still applies.
legacy :: Checked -> Maybe (Integer,Natural,Natural,Natural,Maybe Natural)
legacy c
  | [m] <- markets c
  , Body "buy" [] (Choose condition yes Empty) _ _ <- normalized c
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

signature :: Text -> Text -> Signature -> Either Refusal ()
signature at kind (name,version,shape,n) = do
  case T.splitOn "." name of
    [a,b] | identifier a && identifier b -> pure ()
    _ -> deny "invalid_port" "operation"
  unless (shape==kind) (deny "type_mismatch" at)
  mapM_ (\(value,key) -> unless (value>0 && bounded value==Right value) (deny "invalid_size" key))
    [(version,"version"),(n,"parameter")]

check :: [Text] -> [Text] -> [Port] -> Body -> Either Refusal Checked
check names events refs declaration = do
  let (managed,expiry,alignment,slots,roots) = case declaration of
        Body slot changes result life paired ->
          (slot,life,paired,[(k,b) | (k,b,_) <- changes],result:[expr | (_,_,expr)<-changes])
        Handle slot _ cell ok px -> (slot,Nothing,Nothing,[cell],[ok,px])
  (market,other) <- case (names,alignment) of
    ([x],Nothing) | identifier x -> pure (x,Nothing)
    ([x,y],Just "same_time") | identifier x && identifier y && x/=y -> pure (x,Just y)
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
  when (length slots>32) (deny "buffer_limit" "updates")
  cells <- foldlM addCell M.empty slots
  inputs <- foldlM (bind market other) M.empty refs
  let infer = lower (M.keysSet cells) inputs
      update (k,_,expr) = (,) k <$> (infer k expr >>= truth k)
      terms = map nodes roots
      needed = S.fromList [k | Read k <- concat terms]
      ranges = S.fromList [fromInteger n | Width _ n <- concat terms]
  when (any ((>8192) . length) terms) (deny "buffer_limit" "expression")
  (body,action) <- case declaration of
    Body slot changes result life paired -> do
      let ordered = sortOn (\(k,_,_) -> k) changes
      setters <- M.fromList <$> traverse update ordered
      choice <- infer managed result >>= desire managed
      pure (Body slot ordered result life paired,Graph setters choice)
    Handle _ spec (key,_) ok px -> do
      signature "handler" "confirm_bid" spec
      unless (eventsToRun==[OnQuote]) (deny "unsupported_trigger" "triggers")
      eligible <- infer "eligible" ok >>= truth "eligible"
      value <- infer "price" px >>= price "price"
      pure (declaration,Handler spec key eligible value)
  case other of
    Just y -> unless (eventsToRun==[OnQuote] && S.null ranges &&
                      any (T.isPrefixOf (y<>".")) needed) (deny "unsupported_alignment" "markets")
    Nothing -> pure ()
  case S.lookupMin (M.keysSet inputs S.\\ needed) of
    Just field -> deny "invalid_port" field
    Nothing -> pure (Checked market eventsToRun body other cells action ranges)
  where
    addCell seen (k,v) = do
      unless (identifier k) (deny "invalid_port" k)
      when (M.member k seen) (deny "conflicting_write" k)
      pure (M.insert k v seen)

bind :: Text -> Maybe Text -> M.Map Text Some -> Port -> Either Refusal (M.Map Text Some)
bind market other table (name,source,unit) = do
  when (M.member name table) (deny "duplicate_port" name)
  let pricesFor m =
        [(m<>".ask","quote.ask","ticks", PriceValue (Price m True))
        ,(m<>".bid","quote.bid","ticks", PriceValue (Price m False))]
      schema = pricesFor market ++ maybe [] pricesFor other ++
        [(market<>".minute","closed.minute","bars", Bars)
        ,(market<>".inventory","self.inventory","lots", SizeValue Inventory)]
  case [(field,u,value) | (key,field,u,value)<-schema, name==key] of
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
  Invoke _ arg -> nodes arg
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
      Invoke spec arg -> do
        signature "edge" "floor_div" spec
        PriceValue . Apply spec <$> money "edge" arg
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
type Metrics = (First Integer,First Integer,[Call])
data Observations = Observations
  { prices :: M.Map Text (Integer,Integer), held :: Natural
  , window :: Natural -> Either Integer Integer, prior :: M.Map Text Bool
  }

initial :: Checked -> Private
initial = Private 0 . defaults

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
      Right n -> number (mempty,First (Just n),[]) n
    go (Difference a b) = selected ((,) <$> go a <*> go b) $
      \(Amount x,Amount y) -> number (First (Just (x-y)),mempty,[]) (x-y)
    go (Apply spec@(_,_,_,divisor) arg) = selected (go arg) $ \(Amount x) ->
      let y = x `div` divisor in number (mempty,mempty,[Unary spec x y]) y
    go (Plus a b) = selected ((,) <$> go a <*> go b) $
      \(Amount x,Amount y) -> number mempty (x+y)
    go (ComparePrice op a b) = compareValues op <$> go a <*> go b
    go (CompareSize op a b) = compareValues op <$> go a <*> go b
    go (Both a b) = (&&) <$> go a <*> go b
    go (Select c y n) = selected (go c) (\b -> go (if b then y else n))
    go (Post price' quantity) = selected ((,) <$> go price' <*> go quantity) $
      \(Amount p,Amount n) -> if n>0 then pure (Want p (fromInteger n)) else Eval (Left "invalid_size")

evaluateMethod :: Observations -> Method
               -> Either Text (M.Map Text Bool,Metrics,Either Missing Request)
evaluateMethod obs (Graph writes output) = do
  updates <- traverse (runEval . execute obs) writes
  ((edge,width,calls),choice) <- runEval (execute obs output)
  let applied = M.mapMaybe (either (const Nothing) Just . snd) updates
      invoked = concat [cs | ((_,_,cs),_) <- M.elems updates]
  pure (applied,(edge,width,invoked++calls),choice)
evaluateMethod obs (Handler spec@(_,_,_,quantity) key checkInput quote) = do
  let inputs = (,,) <$> execute obs (Prior key) <*> execute obs checkInput <*> execute obs quote
  (metrics,ready) <- runEval inputs
  case ready of
    Left missing -> pure (M.empty,metrics,Left missing)
    Right (prev,ok,Amount px) ->
      let request = if prev && ok then Want px (fromInteger quantity) else Clear
          call = Confirm spec prev ok px request
      in pure (M.singleton key ok,metrics<>(mempty,mempty,[call]),Right request)

step :: Checked -> Private -> M.Map Text (Integer,Integer) -> Natural
     -> (Natural -> Either Integer Integer)
     -> Either Text (Private,Outcome,Maybe Integer,Maybe Integer,[Call])
step program (Private version values) quotes inventory range = do
  unless (M.keysSet values==M.keysSet (defaults program)) (Left "recovery_required")
  let obs = Observations quotes inventory range values
  -- Alignment belongs to the whole event, before writes or lazy selection.
  (changed,(edge,width,calls),choice) <- case peer program of
    Just y | M.notMember y quotes -> pure (M.empty,mempty,Left ("alignment",Nothing))
    _ -> evaluateMethod obs (method program)
  let revision = if M.null changed then version else version+1
      next = Private revision (changed `M.union` values)
      intent = either (uncurry Unready) Proposed choice
  pure (next,intent,getFirst edge,getFirst width,calls)
