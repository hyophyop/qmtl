{-# LANGUAGE GADTs, OverloadedStrings, StandaloneDeriving #-}
-- | The constructor of Checked and the typed expression constructors are private.
-- An evaluator cannot read next state, an action capability, or an untyped port.
module Qmtl.Strategy.Composition
  ( Term(..), Cell(..), CellUnit(..), Body(..), Expiry(..), CallPolicy(..), Update, Checked, check, primary, markets, triggers, normalized, Template(..), legacy, windows, limits, freshness
  , Signature, Call(..), Eligibility(..), eligibleValue, Cause(..), ttl, expire, Private, initial, snapshot, Request(..), Patch(..), Outcome(..), Named, Transition(..), primaryHistory, step, closeStep
  ) where

import Control.Monad (unless, when)
import Data.Bifunctor (first)
import Data.Foldable (foldlM)
import Data.Int (Int64)
import Data.List (sort, sortOn)
import qualified Data.IntMap.Strict as IM
import qualified Data.Map.Strict as M
import qualified Data.Set as S
import Data.Monoid (First(..))
import Data.Text (Text)
import qualified Data.Text as T
import Numeric.Natural (Natural)
import Qmtl.Plan (Ports, ports)
import Qmtl.Strategy.Types
import qualified Qmtl.Strategy.BarWindow as W

-- Terms cross the protocol boundary. Only typed expressions are executed.
data Cell = Flag !Bool | TickCount !Int64 | LotCount !Int64 deriving (Eq,Show)
data CellUnit = Logical | InTicks | InLots deriving (Eq,Ord,Show)

cellUnit :: Cell -> CellUnit
cellUnit (Flag _) = Logical
cellUnit (TickCount _) = InTicks
cellUnit (LotCount _) = InLots

type Cells = M.Map Text Cell

data Term = Read !Text | Previous !Text !CellUnit | Next !Text | IsFill
          | Ticks !Integer | Lots !Integer | Boolean !Bool
          | Width !Term !Integer | LimitedWidth !Term !W.Query
          | Binary !Text !Term !Term
          | Choose !Term !Term !Term | Bid !Text !Term !Term | Empty | Command !Text
          | PartialBid !Text !Term !Term | Unchanged
          | Invoke !Signature !Term | Unknown !Text | InvalidParameter !Text !Text
          deriving (Eq,Ord,Show)
type Update = (Text,Cell,Term)
type Signature = (Text,Integer,Text,Integer)
data Expiry = Expiry !(Maybe (Natural,[Text])) !(Maybe [Text]) deriving (Eq,Show)
data CallPolicy = Separate | Identical deriving (Eq,Show)
type OutputPort = (Text,CellUnit,Term)
data Body = Body !Text ![Update] !Term !Expiry !(Maybe Text) !CallPolicy ![OutputPort]
          | Handle !Text !Signature !(Text,Bool) !Term !Term
          | OnClose !Term | OnEither !Text !Natural !Term
          deriving (Eq,Show)

-- The event source determines the output and the input scope.
data Cause = QuoteArrival | AppliedFill deriving (Eq,Show)
data Validity = Indefinite | Timed !Natural !Cells deriving (Eq,Show)
data Presence = Required | Observed deriving (Eq,Show)
data Eligibility = Plain !Bool | Ready !Bool | MissingMinute !Integer deriving (Eq,Show)

eligibleValue :: Eligibility -> Bool
eligibleValue (Plain ok) = ok
eligibleValue (Ready ok) = ok
eligibleValue (MissingMinute _) = False

-- The declaration compiler establishes unique destinations and freezes
-- evaluation order, including the distinction between a write and a report.
data Destination = Write !Text | Report !Text deriving (Eq,Show)
data Method = Graph !Validity ![(Destination,Expr Cell)] !(Expr Request)
            | Handler !Signature !Presence !Text !(Expr Bool) !(Expr (Amount Tick))
            | Closing !(Expr (Amount Lot)) | Paired !Natural !(Expr Patch)
            deriving (Eq,Show)
data Call = Unary !Signature !Integer !Integer
          | Confirm !Signature !Bool !Eligibility !Integer !Request deriving (Eq,Show)

data Tick
data Lot
newtype Amount u = Amount Integer deriving (Eq,Show)
data Request = Want !Integer !Natural | Clear deriving (Eq,Show)
data Patch = Change !Integer !Natural | Leave deriving (Eq,Show)
data Comparison = AtLeast | AtMost deriving (Eq,Show)

data Expr a where
  Price :: !Text -> !Bool -> Expr (Amount Tick)
  Close :: Expr (Amount Tick)
  Inventory :: Expr (Amount Lot)
  Range :: !Natural -> Expr (Amount Tick)
  WithLimit :: !W.Query -> Expr (Amount Tick)
  Apply :: !Signature -> !(Expr (Amount Tick)) -> Expr (Amount Tick)
  Once :: !Int -> !(Expr (Amount Tick)) -> Expr (Amount Tick)
  FromFill :: Expr Bool
  Prior :: !Text -> Expr Bool
  PriorPrice :: !Text -> Expr (Amount Tick)
  PriorSize :: !Text -> Expr (Amount Lot)
  SaveFlag :: !(Expr Bool) -> Expr Cell
  SavePrice :: !(Expr (Amount Tick)) -> Expr Cell
  SaveSize :: !(Expr (Amount Lot)) -> Expr Cell
  Literal :: (Eq a, Show a) => !a -> Expr a
  Difference :: !(Expr (Amount Tick)) -> !(Expr (Amount Tick)) -> Expr (Amount Tick)
  Plus :: !(Expr (Amount u)) -> !(Expr (Amount u)) -> Expr (Amount u)
  ComparePrice :: !Comparison -> !(Expr (Amount Tick)) -> !(Expr (Amount Tick)) -> Expr Bool
  CompareSize :: !Comparison -> !(Expr (Amount Lot)) -> !(Expr (Amount Lot)) -> Expr Bool
  Both :: !(Expr Bool) -> !(Expr Bool) -> Expr Bool
  Select :: !(Expr Bool) -> !(Expr a) -> !(Expr a) -> Expr a
  Post :: !(Expr (Amount Tick)) -> !(Expr (Amount Lot)) -> Expr Request
  Modify :: !(Expr (Amount Tick)) -> !(Expr (Amount Lot)) -> Expr Patch

deriving instance Eq (Expr a)
deriving instance Show (Expr a)

data Some = PriceValue !(Expr (Amount Tick)) | SizeValue !(Expr (Amount Lot))
          | Test !(Expr Bool) | Output !(Expr Request) | Adjustment !(Expr Patch) | Bars
data Alignment = Alone | Whole !Text | AtRead !Text deriving (Eq,Show)
data Checked = Checked
  { primary :: !Text, triggers :: ![Trigger], normalized :: !Body
  , alignmentMode :: !Alignment, defaults :: !Cells, method :: !Method, windows :: !(S.Set Natural)
  , limits :: !(S.Set W.Query)
  } deriving (Eq,Show)

markets :: Checked -> [Text]
markets p = primary p : case alignmentMode p of
  Alone -> []
  Whole y -> [y]
  AtRead y -> [y]

primaryHistory :: Checked -> Bool
primaryHistory p = case alignmentMode p of
  Whole _ -> False
  _ -> True

ttl :: Checked -> Maybe Natural
ttl program = case method program of
  Graph (Timed lifetime _) _ _ -> Just lifetime
  _ -> Nothing

-- Freshness for an either-market judgment never installs an expiry timer.
freshness :: Checked -> Maybe Natural
freshness c = case method c of
  Paired age _ -> Just age
  _ -> Nothing

data Template = Maker !Ports !Integer !Natural !Natural !Natural !(Maybe Natural)
              | Position !Integer !Natural | Pair !Ports !Integer !Natural !Natural
              deriving (Eq,Show)

-- Exact compatibility, with no folding, reassociation or substitution of a
-- different minimum, scope or lot count. Legacy validation still applies.
legacy :: Checked -> Maybe Template
legacy c
  | [m] <- markets c
  , OnClose (Choose (Binary "ge@1" (Read key) (Ticks cutoff)) (Lots n) (Lots 0)) <- normalized c
  , key == m<>".close", n>0
  = Just (Position cutoff (fromInteger n))
  | [x,y] <- markets c
  , OnEither "buy" lifetime (Choose guard yes Unchanged) <- normalized c
  , Binary "ge@1" (Binary "subtractTicks@1" lhs rhs) (Ticks cutoff) <- guard
  , Just fields <- fieldsFor x lhs, fieldsFor y rhs==Just fields
  , PartialBid "buy" (Read px) (Lots n) <- yes, px==x<>".bid", n>0
  = Just (Pair fields cutoff (fromInteger n) lifetime)
  | [m] <- markets c
  , Body "buy" [] (Choose condition yes Empty) _ _ Separate [] <- normalized c
  , Bid "buy" (Read px) (Lots n) <- yes
  , Binary "and@1" (Binary "and@1" a b) cap <- condition
  , Binary "ge@1" edge (Ticks floor') <- a, Just fields <- fieldsFor m edge
  , Binary "le@1" (Width (Read bars) 60) (Ticks limit) <- b
  , Binary "le@1" (Binary "add@1" (Read owned) (Lots add)) (Lots ceiling') <- cap
  , [bars,owned,px] == map (m<>) [".minute",".inventory",".bid"]
  , n==add, n>0, ceiling'>=n, limit>=0
  , triggers c == if ttl c==Nothing then [OnQuote] else [OnQuote,OnFill,OnTimer]
  = Just (Maker fields floor' (fromInteger limit) (fromInteger ceiling') (fromInteger n) (ttl c))
  | otherwise = Nothing
  where
    fieldsFor m (Binary "subtractTicks@1" (Read l) (Read r)) = do
      a <- T.stripPrefix (m<>".") l
      b <- T.stripPrefix (m<>".") r
      either (const Nothing) Just (ports [("lhs",a),("rhs",b)])
    fieldsFor _ _ = Nothing

deny :: Text -> Text -> Either Refusal a
deny code = Left . Refusal code

identifier :: Text -> Bool
identifier key = validName key && T.take 1 key `notElem` ["_","-"]

signature :: Text -> [(Text,a)] -> Signature -> Either Refusal a
signature at kinds (name,version,shape,n) = do
  case T.splitOn "." name of
    [a,b] | identifier a && identifier b -> pure ()
    _ -> deny "invalid_port" "operation"
  kind <- maybe (deny "type_mismatch" at) pure (lookup shape kinds)
  mapM_ (\(value,key) -> unless (value>0 && bounded value==Right value) (deny "invalid_size" key))
    [(version,"version"),(n,"parameter")]
  pure kind

data Sources = Quotes | SameTime | PerInput | LatestPair | FinalBar deriving (Eq, Show)

-- A pair's freshness never admits a fill or timer trigger. The old
-- alignment checks occurrence equality and only the primary triggers.
scope :: [Text] -> [Text] -> Body -> Either Refusal (Sources,Text,Maybe Text,[Trigger])
scope names events declaration = do
  (kind,allowed) <- case declaration of
    OnClose {} -> pure (FinalBar,[("bar",OnBar)])
    OnEither slot age _ -> do
      buy slot
      positive age
      pure (LatestPair,[("quote",OnQuote)])
    Handle slot _ _ _ _ -> buy slot >> pure (Quotes,[("quote",OnQuote)])
    Body slot _ _ expiry alignment _ _ -> do
      buy slot
      kind <- case alignment of
        Nothing -> pure Quotes
        Just "same_time" -> pure SameTime
        Just "same_time_inputs" -> pure PerInput
        _ -> deny "unsupported_alignment" "markets"
      case expiry of
        Expiry (Just (t,["invalidate","withdraw"])) _ | "timer" `elem` events -> positive t
        Expiry Nothing Nothing | "timer" `notElem` events -> pure ()
        _ -> deny "unsupported_trigger" "expiry"
      let extra = [("fill",OnFill) | "fill" `elem` events] ++ [("timer",OnTimer) | "timer" `elem` events]
      pure (kind,("quote",OnQuote):extra)
  unless (sort events == sort (map fst allowed)) (deny "unsupported_trigger" "triggers")
  case (kind `elem` [SameTime,PerInput,LatestPair], names) of
    (False,[x]) | identifier x -> pure (kind,x,Nothing,map snd allowed)
    (True,[x,y]) | identifier x && identifier y && x/=y -> pure (kind,x,Just y,map snd allowed)
    _ -> deny "unsupported_alignment" "markets"
  where
    buy slot = unless (slot=="buy") (deny "unauthorized_effect" slot)
    positive age = unless (age>0 && age<=9223372036854775807) (deny "invalid_size" "ttl_ms")

-- Compile the requested names to their owned initial values once. A timer
-- can only restore this subset and never evaluates the ordinary writes.
validity :: Cells -> Expiry -> Either Refusal (Validity,Expiry)
validity _ e@(Expiry Nothing Nothing) = pure (Indefinite,e)
validity _ (Expiry Nothing _) = deny "unsupported_trigger" "expiry"
validity cells (Expiry schedule@(Just (ttlMs,_)) names) = do
  resets <- case names of
    Nothing -> pure M.empty
    Just [] -> deny "invalid_port" "reset_on_expiry"
    Just keys -> foldlM include M.empty keys
  pure (Timed ttlMs resets,Expiry schedule (M.keys resets <$ names))
  where
    include seen k
      | M.member k seen = deny "conflicting_write" k
      | Just value <- M.lookup k cells = pure (M.insert k value seen)
      | otherwise = deny "foreign_state" k

-- Number repeated call trees once at preparation. Identity includes the
-- complete ordered argument, even if distinct arguments yield equal ticks.
callSlots :: Body -> [Term] -> Either Refusal (M.Map Term Int)
callSlots (Body _ _ _ _ _ Identical _) terms = do
  let uses = M.fromListWith (+) [(t,1::Int) | t@Invoke{} <- terms]
  when (M.null uses) (deny "missing_port" "edge")
  let repeated = M.keys (M.filter (>1) uses)
  pure (M.fromDistinctAscList (zip repeated [0..]))
callSlots _ _ = pure M.empty

check :: [Text] -> [Text] -> [Port] -> Body -> Either Refusal Checked
check names events refs declaration = do
  (sources,market,other,eventsToRun) <- scope names events declaration
  let (slots,roots) = case declaration of
        Body _ changes result _ _ _ outputs ->
          ([(k,b) | (k,b,_) <- changes],result : [t | (_,_,t)<-changes] ++ [t | (_,_,t)<-outputs])
        Handle _ _ (k,v) ok px -> ([(k,Flag v)],[ok,px])
        OnClose target -> ([],[target])
        OnEither _ _ result -> ([],[result])
  when (length slots>32) (deny "buffer_limit" "updates")
  cells <- foldlM addCell M.empty slots
  inputs <- foldlM (bind sources market other) M.empty refs
  let terms = map nodes roots
  when (any ((>8192) . length) terms) (deny "buffer_limit" "expression")
  sharing <- callSlots declaration (concat terms)
  let infer = lower eventsToRun cells inputs sharing
      scalar destination k unit expr = do
        value <- infer k expr
        checked <- case unit of
          Logical -> SaveFlag <$> truth k value
          InTicks -> SavePrice <$> price k value
          InLots -> SaveSize <$> size k value
        pure (destination k,checked)
      needed = S.fromList [k | Read k <- concat terms]
      uses m = any (T.isPrefixOf (m<>".")) needed
      ranges = S.fromList [fromInteger n | Width _ n <- concat terms]
  (body,action) <- case declaration of
    Body slot changes result life paired policy outputs -> do
      when (length outputs>32) (deny "buffer_limit" "outputs")
      let ordered = sortOn (\(k,_,_) -> k) changes
          ports' = sortOn (\(k,_,_) -> k) outputs
          named seen (k,_,_) = do
            unless (identifier k) (deny "invalid_port" k)
            when (S.member k seen) (deny "conflicting_write" k)
            pure (S.insert k seen)
      _ <- foldlM named (S.singleton slot) outputs
      (life',schedule) <- validity cells life
      setters <- traverse (\(k,v,t) -> scalar Write k (cellUnit v) t) ordered
      reports <- traverse (\(k,u,t) -> scalar Report k u t) ports'
      choice <- infer slot result >>= desire slot
      pure (Body slot ordered result schedule paired policy ports',Graph life' (setters++reports) choice)
    Handle _ spec (key,_) ok px -> do
      presence <- signature "handler" [("confirm_bid",Required),("confirm_observed",Observed)] spec
      eligible <- infer "eligible" ok >>= truth "eligible"
      value <- infer "price" px >>= price "price"
      pure (declaration,Handler spec presence key eligible value)
    OnClose target -> do
      quantity <- infer "target" target >>= size "target"
      checkSize 0 "target" target
      unless (uses market) (deny "missing_port" (market<>".close"))
      pure (declaration,Closing quantity)
    OnEither slot age result -> do
      output <- infer slot result >>= patch slot
      unless (uses market) (deny "unsupported_alignment" "markets")
      pure (declaration,Paired age output)
  case other of
    Just y -> unless (eventsToRun==[OnQuote] && uses y &&
                      (sources==PerInput || S.notMember (market<>".minute") needed))
                     (deny "unsupported_alignment" "markets")
    Nothing -> pure ()
  case S.lookupMin (M.keysSet inputs S.\\ needed) of
    Just field -> deny "invalid_port" field
    Nothing ->
      let requests = S.fromList [spec | LimitedWidth _ spec <- concat terms]
          link = maybe Alone (if sources==PerInput then AtRead else Whole) other
      in pure (Checked market eventsToRun body link cells action ranges requests)
  where
    addCell seen (k,v) = do
      unless (identifier k) (deny "invalid_port" k)
      when (M.member k seen) (deny "conflicting_write" k)
      pure (M.insert k v seen)

bind :: Sources -> Text -> Maybe Text -> M.Map Text Some -> Port -> Either Refusal (M.Map Text Some)
bind sources market other table (name,source,unit) = do
  when (M.member name table) (deny "duplicate_port" name)
  let pricesFor m =
        [(m<>".ask","quote.ask","ticks", PriceValue (Price m True))
        ,(m<>".bid","quote.bid","ticks", PriceValue (Price m False))]
      pricesOnly = pricesFor market ++ maybe [] pricesFor other
      schema = case sources of
        FinalBar -> [(market<>".close","bar.close","ticks", PriceValue Close)]
        LatestPair -> pricesOnly
        _ -> pricesOnly ++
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
  LimitedWidth t _ -> nodes t
  Invoke _ arg -> nodes arg
  Binary _ a b -> nodes a ++ nodes b
  Choose c y n -> nodes c ++ nodes y ++ nodes n
  Bid _ p n -> nodes p ++ nodes n
  PartialBid _ p n -> nodes p ++ nodes n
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
patch :: Text -> Some -> Either Refusal (Expr Patch)
patch _ (Adjustment x) = pure x
patch field _ = deny "type_mismatch" field

checkSize :: Integer -> Text -> Term -> Either Refusal ()
checkSize minimumSize key term = case term of
  Lots n | n < minimumSize -> deny "invalid_size" key
  Choose _ y n -> checkSize minimumSize key y >> checkSize minimumSize key n
  _ -> pure ()

lower :: [Trigger] -> Cells -> M.Map Text Some -> M.Map Term Int
      -> Text -> Term -> Either Refusal Some
lower events slots inputs sharing = go
  where
    go at term = case term of
      Read k
        | "label." `T.isPrefixOf` k -> deny "noncausal_input" at
        | Just x <- M.lookup k inputs -> pure x
        | ".inventory" `T.isSuffixOf` k -> deny "foreign_state" "inventory"
        | otherwise -> deny "invalid_port" k
      Previous k unit -> case M.lookup k slots of
        Nothing -> deny "foreign_state" k
        Just seed | cellUnit seed /= unit -> deny "type_mismatch" k
                  | otherwise -> pure $ case unit of
                      Logical -> Test (Prior k)
                      InTicks -> PriceValue (PriorPrice k)
                      InLots -> SizeValue (PriorSize k)
      IsFill | OnFill `elem` events -> pure (Test FromFill)
             | otherwise -> deny "unsupported_trigger" "fill"
      Next k -> deny "cycle" k
      Ticks n -> PriceValue . Literal . Amount <$> checked at n
      Lots n -> SizeValue . Literal . Amount <$> checked at n
      Boolean b -> pure (Test (Literal b))
      Width port count -> do
        series port
        unless (count>=1 && count<=512) (deny "invalid_size" "count")
        pure (PriceValue (Range (fromInteger count)))
      LimitedWidth port spec -> do
        series port
        pure (PriceValue (WithLimit spec))
      InvalidParameter reason name -> deny reason name
      Invoke spec arg -> do
        signature "edge" [("floor_div",())] spec
        calculation <- Apply spec <$> money "edge" arg
        pure (PriceValue (maybe calculation (\i -> Once i calculation) (M.lookup term sharing)))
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
          Adjustment v -> Adjustment . Select c v <$> patch "choose.no" n
          Bars -> deny "type_mismatch" "choose.yes"
      Empty -> pure (Output (Literal Clear))
      Bid who p n -> Output <$> order Post who p n
      PartialBid who p n -> Adjustment <$> order Modify who p n
      Unchanged -> pure (Adjustment (Literal Leave))
      Command who -> deny "unauthorized_effect" who
      Unknown name -> deny "unsupported_operation" name
    order :: (Expr (Amount Tick) -> Expr (Amount Lot) -> Expr a) -> Text -> Term -> Term -> Either Refusal (Expr a)
    order constructor who p n = do
      unless (who=="buy") (deny "unauthorized_effect" who)
      result <- constructor <$> money "buy.price" p <*> lots "buy.lots" n
      checkSize 1 "buy.lots" n
      pure result
    series port = do
      source <- go "range.bars" port
      case source of
        Bars -> pure ()
        _ -> deny "type_mismatch" "range.bars"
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
data Private = Private !Natural !Cells deriving (Eq, Show)
data Outcome = Unready !Text !(Maybe Integer) | Proposed !Request
             | Requoted !Patch deriving (Eq,Show)
type Missing = (Text,Maybe Integer)
type Named = M.Map Text (Either Missing Cell)
data Transition = Transition !Private !Outcome !(Maybe Integer) !(Maybe Integer) ![Call] !Evidence !Named
type Metrics = (First Integer,First Integer,[Call])
-- In the pair rule the left and right spreads are inputs to the gap.
data Edge = FirstSpread | OuterGap
data Observed = Prices !Cause !Edge !Alignment !(M.Map Text (Integer,Integer)) | Final !Integer
data Observations = Observations
  { observed :: !Observed, held :: Natural
  , window :: Natural -> Either Integer Integer, limited :: Maybe (W.Query -> W.Report)
  , prior :: Cells
  }

initial :: Checked -> Private
initial = Private 0 . defaults

snapshot :: Private -> (Natural,Cells)
snapshot (Private version values) = (version,values)

-- Applicative composition demands both operands, even for false AND.
-- The outer Either aborts a faulty event. A missing input holds only the
-- writes that depend on it and still contributes observation evidence.
-- The cache belongs to one frozen event. A hit replays observations
-- (including missing inputs) but leaves all calls at their first demand.
type Evidence = M.Map W.Query W.Report
data Answers = Answers
  { shared :: !(IM.IntMap (First Integer, First Integer, Either Missing (Amount Tick)))
  , inspected :: !Evidence
  }

emptyAnswers :: Answers
emptyAnswers = Answers IM.empty M.empty

newtype Eval a = Eval
  { atEvent :: Answers -> Either Text (Answers,Metrics,Either Missing a) }

runEval :: Eval a -> Either Text (Evidence,Metrics,Either Missing a)
runEval evaluation = do
  (answers,notes,result) <- atEvent evaluation emptyAnswers
  pure (inspected answers,notes,result)

instance Functor Eval where
  fmap f (Eval x) = Eval $ \answers -> do
    (later,notes,value) <- x answers
    pure (later,notes,f <$> value)

instance Applicative Eval where
  pure x = Eval (\answers -> Right (answers,mempty,Right x))
  Eval f <*> Eval x = Eval $ \answers -> do
    (firstPass,e,fn) <- f answers
    (later,e',arg) <- x firstPass
    pure (later,e<>e',fn <*> arg)

-- Lift only an absent closed bar, preserving the window report and
-- prior calls. Failures and missing required ports still stop the handler.
eligibility :: Presence -> Eval Bool -> Eval Eligibility
eligibility Required input = Plain <$> input
eligibility Observed (Eval input) = Eval $ \answers -> do
  (later,notes,value) <- input answers
  let argument = case value of
        Left ("closed.minute",Just end) -> Right (MissingMinute end)
        other -> Ready <$> other
  pure (later,notes,argument)

once :: Int -> Eval (Amount Tick) -> Eval (Amount Tick)
once key (Eval demand) = Eval $ \answers ->
  case IM.lookup key (shared answers) of
    Just (edge,width,reply) -> pure (answers,(edge,width,[]),reply)
    Nothing -> do
      (later,notes@(edge,width,_),reply) <- demand answers
      pure (later {shared=IM.insert key (edge,width,reply) (shared later)},notes,reply)

selected :: Eval a -> (a -> Eval b) -> Eval b
selected = selectWith (<>)

selectWith :: (Metrics -> Metrics -> Metrics) -> Eval a -> (a -> Eval b) -> Eval b
selectWith combine (Eval condition) proceed = Eval $ \answers -> do
  (earlier,notes,result) <- condition answers
  case result of
    Left missing -> pure (earlier,notes,Left missing)
    Right value -> do
      (later,next,answer) <- atEvent (proceed value) earlier
      pure (later,combine notes next,answer)

fault :: Text -> Eval a
fault reason = Eval (const (Left reason))

missingValue :: Text -> Maybe Integer -> Eval a
missingValue k t = Eval $ \answers -> Right (answers,mempty,Left (k,t))

number :: Metrics -> Integer -> Eval (Amount u)
number metric n = Eval $ \answers -> do
  value <- bounded n
  pure (answers,metric,Right (Amount value))

compareValues :: Comparison -> Amount u -> Amount u -> Bool
compareValues AtLeast (Amount x) (Amount y) = x>=y
compareValues AtMost (Amount x) (Amount y) = x<=y

execute :: Observations -> Expr a -> Eval a
execute obs = go
  where
    go :: Expr b -> Eval b
    go (Literal v) = pure v
    go Close = case observed obs of
      Final value -> number mempty value
      Prices {} -> fault "missing_bar"
    go FromFill = case observed obs of
      Prices cause _ _ _ -> pure (cause==AppliedFill)
      Final _ -> fault "unsupported_trigger"
    go (Price m ask) = case observed obs of
      Prices _ _ _ ps | Just (b,a) <- M.lookup m ps -> number mempty (if ask then a else b)
      Prices _ _ (AtRead y) _ | m==y -> missingValue "alignment" Nothing
      _ -> missingValue "quote" Nothing
    go Inventory = number mempty (toInteger (held obs))
    go (Prior k) = case M.lookup k (prior obs) of
      Just (Flag b) -> pure b
      _ -> fault "recovery_required"
    go (PriorPrice k) = case M.lookup k (prior obs) of
      Just (TickCount n) -> pure (Amount (toInteger n))
      _ -> fault "recovery_required"
    go (PriorSize k) = case M.lookup k (prior obs) of
      Just (LotCount n) -> pure (Amount (toInteger n))
      _ -> fault "recovery_required"
    go (SaveFlag x) = Flag <$> go x
    -- Literal and computed amounts have passed the same signed 64-bit bounds.
    go (SavePrice x) = (\(Amount n) -> TickCount (fromInteger n)) <$> go x
    go (SaveSize x) = (\(Amount n) -> LotCount (fromInteger n)) <$> go x
    go (Range count) = measured (window obs count)
    go (WithLimit spec) = Eval $ \answers -> do
      select <- maybe (Left "invalid_port") Right (limited obs)
      let previous = inspected answers
          (report,later) = case M.lookup spec previous of
            Just known -> (known,answers)
            Nothing ->
              let fresh = select spec
              in (fresh,answers {inspected=M.insert spec fresh previous})
      atEvent (measured (W.outcome report)) later
    go (Difference a b) = selectWith priority ((,) <$> go a <*> go b) $
      \(Amount x,Amount y) -> number (First (Just (x-y)),mempty,[]) (x-y)
      where
        -- Only the current metric changes priority. Operands and calls still run left to right.
        priority = case observed obs of
          Prices _ OuterGap _ _ -> flip (<>)
          _ -> (<>)
    go (Once key expression) = once key (go expression)
    go (Apply spec@(_,_,_,divisor) arg) = selected (go arg) $ \(Amount x) ->
      let y = x `div` divisor in number (mempty,mempty,[Unary spec x y]) y
    go (Plus a b) = selected ((,) <$> go a <*> go b) $
      \(Amount x,Amount y) -> number mempty (x+y)
    go (ComparePrice op a b) = compareValues op <$> go a <*> go b
    go (CompareSize op a b) = compareValues op <$> go a <*> go b
    go (Both a b) = (&&) <$> go a <*> go b
    go (Select c y n) = selected (go c) (\b -> go (if b then y else n))
    go (Post p n) = order Want p n
    go (Modify p n) = order Change p n
    measured (Left end) = missingValue "closed.minute" (Just end)
    measured (Right n) = number (mempty,First (Just n),[]) n
    order :: (Integer -> Natural -> b) -> Expr (Amount Tick) -> Expr (Amount Lot) -> Eval b
    order make px qty = selected ((,) <$> go px <*> go qty) $
      \(Amount p,Amount n) -> if n>0 then pure (make p (fromInteger n)) else fault "invalid_size"

-- Bind only the final revision carried by this event. The close cannot
-- observe a later correction or the current state of a live quote.
closeStep :: Checked -> Integer -> Either Text (Natural,[Call])
closeStep program close = case method program of
  Closing target -> do
    let obs = Observations (Final close) 0 (Left . toInteger) Nothing M.empty
    (_,(_,_,calls),result) <- runEval (execute obs target)
    case result of
      Right (Amount n) | n>=0 -> pure (fromInteger n,calls)
                        | otherwise -> Left "invalid_size"
      Left (why,_) -> Left why
  _ -> Left "unsupported_trigger"

evaluateMethod :: Observations -> Method
               -> Either Text (Cells,Named,Evidence,Metrics,Either Missing Outcome)
evaluateMethod obs (Graph _ bindings output) = do
  (answers,applied,reports,invoked) <- foldlM update (emptyAnswers,M.empty,M.empty,[]) bindings
  (final,(edge,width,calls),choice) <- atEvent (execute obs output) answers
  pure (applied,reports,inspected final,(edge,width,concat (reverse invoked)++calls),Proposed <$> choice)
  where
    -- All bindings read prior state. Only pure answers flow between them.
    update (answers,applied,reports,calls) (destination,expression) = do
      (later,(_,_,invoked),choice) <- atEvent (execute obs expression) answers
      let history = if null invoked then calls else invoked:calls
      pure $ case destination of
        Report k -> (later,applied,M.insert k choice reports,history)
        Write k -> (later,either (const applied) (\v -> M.insert k v applied) choice,reports,history)
evaluateMethod obs (Handler spec@(_,_,_,quantity) presence key checkInput quote) = do
  let inputs = (,,) <$> execute obs (Prior key) <*> eligibility presence (execute obs checkInput) <*> execute obs quote
  (evidence,metrics,ready) <- runEval inputs
  case ready of
    Left missing -> pure (M.empty,M.empty,evidence,metrics,Left missing)
    Right (prev,argument,Amount px) ->
      let ok = eligibleValue argument
          request = if prev && ok then Want px (fromInteger quantity) else Clear
          call = Confirm spec prev argument px request
      in pure (M.singleton key (Flag ok),M.empty,evidence,metrics<>(mempty,mempty,[call]),Right (Proposed request))
evaluateMethod obs (Paired _ output) = do
  (evidence,metrics,result) <- runEval (execute obs output)
  pure (M.empty,M.empty,evidence,metrics,Requoted <$> result)
evaluateMethod _ Closing {} = Left "unsupported_trigger"

applyWrites :: Private -> Cells -> Private
applyWrites state@(Private version values) writes
  | M.null writes = state
  | otherwise = Private (version+1) (writes `M.union` values)

expire :: Checked -> Private -> Private
expire program state = case method program of
  Graph (Timed _ resets) _ _ -> applyWrites state resets
  _ -> state

step :: Checked -> Cause -> Private -> M.Map Text (Integer,Integer) -> Natural
     -> (Natural -> Either Integer Integer) -> (W.Query -> W.Report)
     -> Either Text Transition
step program cause state@(Private _ values) quotes inventory range select = do
  unless (M.size values == M.size (defaults program) &&
          M.isSubmapOfBy (\x y -> cellUnit x == cellUnit y) values (defaults program))
    (Left "recovery_required")
  let edgeView = case method program of
        Paired {} -> OuterGap
        _ -> FirstSpread
      mode = alignmentMode program
      obs = Observations (Prices cause edgeView mode quotes) inventory range (Just select) values
  (changed,reports,evidence,(edge,width,calls),choice) <- case mode of
    Whole y | M.notMember y quotes ||
              (freshness program/=Nothing && M.notMember (primary program) quotes) ->
      let reason = ("alignment",Nothing)
          heldOutputs = case method program of
            Graph _ bindings _ -> M.fromDistinctAscList [(k,Left reason) | (Report k,_) <- bindings]
            _ -> M.empty
      in pure (M.empty,heldOutputs,M.empty,mempty,Left reason)
    _ -> evaluateMethod obs (method program)
  let next = applyWrites state changed
      intent = either (uncurry Unready) id choice
  pure (Transition next intent (getFirst edge) (getFirst width) calls evidence reports)
