{-# LANGUAGE OverloadedStrings #-}
-- | PORTFOLIO-CONTRIBUTION. The broker's records and the recording
-- adapter are disjoint input domains. Never settle by replaying an order.
module Qmtl.Portfolio.Book
  ( Origin(..), Event(..), Snapshot(..), Difference(..), Book, start, apply
  , view, confirmed, ready, canReserve, cashAvailable, pending, audit, differences
  , Charge(..), charges
  , snapshot, balances, netAssets, inventory, held, valuation
  ) where

import Control.Monad (unless,when)
import Data.Foldable (foldlM)
import qualified Data.Map.Strict as M
import qualified Data.Set as S
import Data.Text (Text)
import Numeric.Natural (Natural)
import qualified Qmtl.Portfolio.Allocation as A
import Qmtl.Portfolio.Positions
import Qmtl.Strategy.Definition (validName)

data Origin = Recording | Imported deriving (Eq,Show)
data Snapshot = Snapshot !Integer !Integer !Integer !Integer !Integer deriving (Eq,Show)
data Difference = Difference !Text !Text !Snapshot deriving (Eq,Show)
data Event
  = Transfer !Text !Integer
  | Reserve !Text !Side ![(Text,Natural)] !Integer !Natural
  | Offset !Text !(Text,Natural,Maybe Text) !(Text,Natural,Maybe Text) !Integer !Natural
  | Orphan !Text !Side !Natural !Integer !Natural
  | ForeignOrder !Text !Side !Natural !Integer
  | Fill !Text !Text !Natural !Integer !Natural
  | ObservedFill !Text !Text !Natural !Integer !Natural
  | Amend !Text !Text !Integer
  | Cancel !Text !Text !Natural
  | Settle !Text !Text
  | Common !Text !Natural
  | Mark !Text !Integer
  | Statement !Text !Text !Snapshot
  | Correction !Text !Text !Text !Text !Natural !Integer !Natural
  deriving (Eq,Show)

data Order = Local !Side !A.Allocation !Integer !Natural
           | External !Side !Natural !Natural !Integer deriving (Eq,Show)
data Economic = Economic
  { cash :: !Integer, ceilings :: !Natural, transferred :: !Integer
  , positions :: !(M.Map Text Position), orders :: !(M.Map Text Order)
  , unsettled :: !(M.Map Text Integer), bid :: !(Maybe Integer)
  , isolated :: !Bool
  } deriving (Eq,Show)
-- At most the latest outstanding notice can be corrected mechanically.
-- Later dependent executions need a new operational reconciliation.
data Basis = Basis !Economic !Text !Text !Bool deriving (Eq,Show)
data Book = Book
  { domain :: !Origin, initial :: !Integer, economy :: !Economic
  , journal :: !(M.Map Text Event), entries :: ![Event]
  , basis :: !(Maybe Basis), checks :: ![Difference], matched :: !Bool
  } deriving (Eq,Show)

sideOf :: Order -> Side
sideOf (Local side _ _ _) = side
sideOf (External side _ _ _) = side

remaining :: Order -> Natural
remaining (Local _ a _ _) = A.pending a
remaining (External _ q _ _) = q

pending :: Book -> M.Map Text Natural
pending = M.filter (>0) . fmap remaining . orders . economy

held :: Side -> Book -> Natural
held side b = sum [remaining o | o<-M.elems (orders (economy b)),sideOf o==side]

valuation :: Book -> Maybe Integer
valuation = bid . economy

inventory :: Book -> Integer
inventory = sum . fmap owned . positions . economy

payable, receivable, cashAvailable :: Book -> Integer
payable = sum . fmap (max 0 . negate) . unsettled . economy
receivable = sum . fmap (max 0) . unsettled . economy
cashAvailable b = cash (economy b)-payable b-sum (map hold (M.elems (orders (economy b))))
  where
    hold (Local Buy allocation price unit) = toInteger (A.pending allocation)*(price+toInteger unit)
    hold (External Buy q _ price) = toInteger q*price
    hold _ = 0

-- Reconstruction of an imported balance never grants authority to
-- originate a reservation, including after an exact statement match.
canReserve :: Book -> Bool
canReserve b = domain b==Recording && ready b

-- A committed limit covers existing holdings and outstanding buy orders.
-- A stop releases the excess only after its delivery has been reconciled.
data Charge = Committed !Natural | Returned !Natural deriving (Eq,Show)

charges :: Book -> [(Text,Charge)] -> Either Text (M.Map Text Natural,Natural,Natural)
charges b limits = do
  unless (domain b==Recording) (Left "wrong_domain")
  let expected = M.fromList limits
      balancesByName = fmap owned (positions s)
      positive = M.keysSet (M.filter (/=0) balancesByName)
      reserved = M.unionsWith (+) [A.reservations a | Local Buy a _ _ <- M.elems (orders s)]
      covered = positive `S.union` M.keysSet reserved
      charge name cap = do
        let ceilingLots = case cap of Committed n -> n; Returned n -> n
            actual = M.findWithDefault 0 name balancesByName + toInteger (M.findWithDefault 0 name reserved)
        unless (clientName name && ceilingLots>0 && actual>=0 && actual<=toInteger ceilingLots)
          (Left "outside_approval")
        pure (case cap of Committed n -> n; Returned _ -> fromInteger actual)
  unless (M.size expected==length limits && covered `S.isSubsetOf` M.keysSet expected)
    (Left "outside_approval")
  byName <- M.traverseWithKey charge expected
  let charged=sum byName
  when (charged>ceilings s) (Left "insufficient_capacity")
  pure (byName,charged,ceilings s-charged)
  where s=economy b

ready :: Book -> Bool
ready b = permitted b && cashAvailable b>=0 && (domain b==Recording || matched b)

-- Imported books rebuild *past* reservations before the first external
-- statement. They have no grant to originate new orders. Statements can
-- freeze that reconstruction at the first unreconciled event.
permitted :: Book -> Bool
permitted b = not (isolated (economy b)) && case checks b of
  Difference _ _ delta:_ -> delta==Snapshot 0 0 0 0 0
  [] -> True

confirmed :: Book -> Bool
confirmed b = ready b && M.null (pending b) && M.null (unsettled (economy b))
              && (all ((==0) . owned) (positions (economy b)) || valuation b/=Nothing)

audit :: Book -> [Event]
audit = reverse . entries

differences :: Book -> [Difference]
differences = reverse . checks

snapshot :: Book -> Snapshot
snapshot b = Snapshot (cash s) (inventory b) (sum [fees (figures 0 p) | p<-M.elems (positions s)])
                      (receivable b) (payable b)
  where s=economy b

view :: Book -> [Integer]
view b = [amount,lots',toInteger (held Buy b),toInteger (held Sell b),due,debt,cost,transferred (economy b)]
  where Snapshot amount lots' cost due debt=snapshot b

balances :: Book -> Either Text (M.Map Text Figures)
balances b = do
  mark <- case valuation b of
    Just price -> pure price
    Nothing | all ((==0) . owned) (positions (economy b)) -> pure 0
            | otherwise -> Left "missing_mark"
  pure (fmap (figures mark) (positions (economy b)))

netAssets :: Book -> Either Text Integer
netAssets b = do
  rows <- balances b
  let atMarket = maybe 0 (*inventory b) (valuation b)
      wealth = cash (economy b) + receivable b - payable b + atMarket
  unless (wealth-initial b-transferred (economy b)==net (total (M.elems rows)))
    (Left "unreconciled")
  pure wealth

clientName :: Text -> Bool
clientName who = validName who && who/="common" && who/="unassigned"

start :: Origin -> Natural -> Natural -> [(Text,Natural,Integer)] -> Either Text Book
start kind amount limit initialLots = do
  let names=[who | (who,_,_)<-initialLots]
  unless (all clientName names && S.size (S.fromList names)==length names) (Left "invalid_scope")
  owners <- M.fromList <$> mapM (\(who,q,p)-> (,) who <$> opening q p) initialLots
  when (sum (map owned (M.elems owners))>toInteger limit) (Left "insufficient_limit")
  let initialCash=toInteger amount
      ledger=Economic initialCash limit 0 owners M.empty M.empty Nothing False
  pure (Book kind (initialCash+sum (map nominal (M.elems owners))) ledger M.empty [] Nothing [] False)

key :: Event -> Text
key e = case e of
  Transfer k _ -> k
  Reserve k _ _ _ _ -> k
  Offset k _ _ _ _ -> k
  Orphan k _ _ _ _ -> k
  ForeignOrder k _ _ _ -> k
  Fill k _ _ _ _ -> k
  ObservedFill k _ _ _ _ -> k
  Amend k _ _ -> k
  Cancel k _ _ -> k
  Settle k _ -> k
  Common k _ -> k
  Mark k _ -> k
  Statement k _ _ -> k
  Correction k _ _ _ _ _ _ -> k

apply :: Book -> Event -> Either Text Book
apply b event
  | not (validName ident) = Left "invalid_scope"
  | Just old <- M.lookup ident (journal b) =
      if old==event then Right b else Left "request_conflict"
  | otherwise = do
      next <- step b event
      pure next {journal=M.insert ident event (journal b),entries=event:entries b}
  where ident=key event

difference :: Snapshot -> Snapshot -> Snapshot
difference (Snapshot a b c d e) (Snapshot u v w x y) = Snapshot (a-u) (b-v) (c-w) (d-x) (e-y)

step :: Book -> Event -> Either Text Book
step b event = case event of
  Transfer _ change -> do
    -- A reported transfer is already effective. Only simulated outflows
    -- require permission to spend free funds. Neither changes profit.
    let overdraft=domain b==Recording && change<0 && negate change>cashAvailable b
    when (change==0 || overdraft) (Left "insufficient_cash")
    update s { cash=cash s+change, transferred=transferred s+change }
  Reserve ident side requested price unit -> do
    unless (permitted b) (Left "unreconciled")
    unless (price>0 && all (clientName . fst) requested) (Left "invalid_reservation")
    a <- A.allocate 1 requested
    case side of
      Buy -> do
        when (inventory b+toInteger (held Buy b+A.pending a)>toInteger (ceilings s))
          (Left "insufficient_limit")
        when (cashAvailable b<toInteger (A.pending a)*(price+toInteger unit)) (Left "insufficient_cash")
      Sell -> mapM_ (canSell s) requested
    update s {orders=M.insert ident (Local side a price unit) (orders s)}
  -- The rehearsed consent covers both intents at one price with zero
  -- internal fees. Either both entries AND the outside reservation can
  -- be constructed together, or none of them changes the book.
  Offset ident (buyer,want,buyGrant) (seller,offer,sellGrant) price unit -> do
    unless (domain b==Recording) (Left "wrong_domain")
    unless (ready b && clientName buyer && clientName seller && buyer/=seller &&
            want>0 && offer>0 && price>0) (Left "invalid_reservation")
    unless (all (maybe False validName) [buyGrant,sellGrant] && buyGrant/=sellGrant)
      (Left "missing_approval")
    canSell s (seller,offer)
    let cross=min want offer
        old who=M.findWithDefault flat who (positions s)
    plus <- post Buy cross price 0 (old buyer)
    minus <- post Sell cross price 0 (old seller)
    inside <- update s {positions=M.insert buyer plus (M.insert seller minus (positions s))}
    case compare want offer of
      GT -> step inside (Reserve ident Buy [(buyer,want-cross)] price unit)
      LT -> step inside (Reserve ident Sell [(seller,offer-cross)] price unit)
      EQ -> pure inside
  -- An unseen execution has a side and a fill id but no known order to
  -- release. Its full effect remains quarantined. No local capacity is freed.
  Orphan ident side size price cost -> do
    imported
    let before=s {orders=M.insert ident (External side 0 0 price) (orders s),isolated=True}
    execute (b {economy=before}) True ident ident size price cost
  ForeignOrder ident side size price -> do
    imported
    unless (size>0 && price>0) (Left "invalid_order")
    update s {orders=M.insert ident (External side size 0 price) (orders s),isolated=True}
  Fill ident target size price cost -> execute b False ident target size price cost
  ObservedFill ident target size price cost -> do
    imported
    execute b True ident target size price cost
  Settle _ ident -> do
    amount <- maybe (Left "unknown_fill") Right (M.lookup ident (unsettled s))
    update s {cash=cash s+amount,unsettled=M.delete ident (unsettled s)}
  -- A simulated confirmation changes only the remaining bid's limit.
  -- The original allocation still owns past fills and the unconsumed shares.
  Amend _ ident price -> do
    unless (domain b==Recording) (Left "wrong_domain")
    unless (permitted b) (Left "unreconciled")
    unless (price>0) (Left "invalid_reservation")
    case M.lookup ident (orders s) of
      Just (Local Buy allocation old unit) | A.pending allocation>0 -> do
        let extra=toInteger (A.pending allocation)*(price-old)
        when (extra>0 && extra>cashAvailable b) (Left "insufficient_cash")
        update s {orders=M.insert ident (Local Buy allocation price unit) (orders s)}
      _ -> Left "invalid_order"
  Cancel _ ident cumulative -> do
    order <- maybe (Left "invalid_order") Right (M.lookup ident (orders s))
    let filled = case order of
          Local _ a _ _ -> A.consumed a
          External _ _ count _ -> count
    unless (filled==cumulative) (Left "unreconciled")
    update s {orders=M.delete ident (orders s)}
  Common _ amount -> do
    -- Actual expenses are facts, even when they consume reserved funds.
    -- The deficit remains visible and prevents confirmation until resolved.
    when (domain b==Recording && toInteger amount>cashAvailable b) (Left "insufficient_cash")
    let common=expense amount (M.findWithDefault flat "common" (positions s))
    update s {cash=cash s-toInteger amount,positions=M.insert "common" common (positions s)}
  Mark _ price -> do
    when (price<=0) (Left "invalid_price")
    pure b {economy=s {bid=Just price}}
  Statement ident source observed -> do
    imported
    unless (validName source) (Left "invalid_scope")
    let delta=difference observed (snapshot b)
    pure b {checks=Difference ident source delta:checks b,matched=observed==snapshot b}
  Correction _ original who reason size price cost -> do
    imported
    unless (validName who && validName reason) (Left "invalid_scope")
    case basis b of
      Just (Basis previous ident target external) | original==ident -> do
        let before=previous {bid=bid s}
        if size==0
          then do
            -- A reversal restores this fill's basis, including earlier fills.
            -- It no longer has a payable or a basis for further correction.
            unless (cost==0 && price>=0) (Left "invalid_fill")
            update before
          else execute (b {economy=before}) external original target size price cost
      _ -> Left "correction_requires_reconciliation"
  where
    s=economy b
    update next=pure b {economy=next,basis=Nothing,matched=False}
    imported=unless (domain b==Imported) (Left "wrong_domain")

canSell :: Economic -> (Text,Natural) -> Either Text ()
canSell s (who,size) = do
  let free=owned (M.findWithDefault flat who (positions s))
      other=sum [M.findWithDefault 0 who (A.reservations a) | Local Sell a _ _ <- M.elems (orders s)]
  when (toInteger (other+size)>free) (Left "insufficient_inventory")

-- A known order cannot consume a different order's obligations. External
-- overflow is a separate charge with its own inventory and no strategy owner.
execute :: Book -> Bool -> Text -> Text -> Natural -> Integer -> Natural -> Either Text Book
execute b external ident target size price cost = do
  let s=economy b
  unless (size>0 && price>0) (Left "invalid_fill")
  order <- maybe (Left "invalid_order") Right (M.lookup target (orders s))
  let side=sideOf order
  (next,shares,quarantine) <- case order of
    External direction left filled p -> do
      unless external (Left "wrong_scope")
      pure (External direction (left-min size left) (filled+size) p,M.singleton "unassigned" size,True)
    Local direction allocation limit unit -> do
      let known=min size (A.pending allocation)
          overflow=size-known
          terms=case direction of Buy -> price<=limit; Sell -> price>=limit
      when (external || not terms || cost/=size*unit) (Left "invalid_fill")
      when (overflow>0 && domain b/=Imported) (Left "unallocated")
      (after,delta) <- if known==0 then pure (allocation,M.empty) else A.advance known allocation
      let debits=if overflow==0 then delta else M.insert "unassigned" overflow delta
      pure (Local direction after limit unit,debits,overflow>0)
  let charge who amount = case order of
        Local _ _ _ unit -> amount*unit
        External {} -> if who=="unassigned" then cost else 0
      allocate owners (who,q) = do
        position <- post side q price (charge who q) (M.findWithDefault flat who owners)
        pure (M.insert who position owners)
  unless (sum shares==size && sum (M.mapWithKey charge shares)==cost) (Left "unreconciled")
  owners <- foldlM allocate (positions s) (M.toList shares)
  let due=grossFlow side size price-toInteger cost
      after=s {positions=owners,orders=M.insert target next (orders s),
               unsettled=M.insert ident due (unsettled s),isolated=isolated s||quarantine}
  pure b {economy=after,basis=Just (Basis s ident target external),matched=False}
