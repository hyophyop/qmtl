//! Immutable strategy terms. Units are static for builders and rechecked on import.
use super::{Decision, Failure, Id, Result, Strategy, decode_message};
use serde_json::{Value, json};
use std::{
    borrow::Cow,
    marker::PhantomData,
    num::NonZeroU64,
    ops::{Add, BitAnd, Sub},
};

mod check;
mod edit;
mod markets;
pub(crate) mod state;
pub use state::{Previous, StateUnit, state};
mod events;
pub use events::{ClosedBar, EitherQuotes, Partial, closed_bar, on_either, partial_bid, unchanged};
mod named;
pub use named::{
    AddV1, AndV1, GeV1, LeV1, NamedOperation, RangeTicksV1, RangeTicksV2, SubtractTicksV1, op,
};
pub(crate) mod operations;
pub use operations::{Full, Handler, Missing, Observed, Operation, Registry, TickOperator, Unary};

pub(super) fn refusal(code: &str, port: &str) -> Failure {
    Failure::at(
        "strategy",
        code,
        "Check the named port, unit and ownership of the declaration.",
    )
    .with(json!({"port":port}))
}

#[derive(Debug, Clone, Copy, Eq, PartialEq)]
pub struct Ticks(pub i64);
#[derive(Debug, Clone, Copy, Eq, PartialEq)]
pub struct Lots(pub i64);

/// Operators only combine inputs of the same unit.
///
/// ```
/// use qmtl::{lots, ticks};
/// let _ = (ticks(5) - ticks(2)).ge(ticks(1));
/// let _ = (lots(1) + lots(2)).le(lots(3));
/// ```
///
/// ```compile_fail,E0308
/// use qmtl::{lots, ticks};
/// let _ = lots(1) + ticks(2);
/// ```
///
/// ```compile_fail,E0308
/// use qmtl::{ticks, lots, bid};
/// let _ = bid("buy", lots(1), ticks(4));
/// ```
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Expr<T>(Value, PhantomData<T>);

impl<T> Expr<T> {
    fn new(raw: Value) -> Self {
        Self(raw, PhantomData)
    }
    fn binary<U>(self, tag: &str, rhs: Self) -> Expr<U> {
        Expr::new(Value::Array(vec![tag.into(), self.0, rhs.0]))
    }
}

macro_rules! arithmetic {
    ($unit:ty) => {
        impl Expr<$unit> {
            pub fn ge(self, rhs: Self) -> Expr<bool> {
                self.binary("ge@1", rhs)
            }
            pub fn le(self, rhs: Self) -> Expr<bool> {
                self.binary("le@1", rhs)
            }
        }
        impl Add for Expr<$unit> {
            type Output = Self;
            fn add(self, rhs: Self) -> Self {
                self.binary("add@1", rhs)
            }
        }
    };
}
arithmetic!(Ticks);
arithmetic!(Lots);

impl Sub for Expr<Ticks> {
    type Output = Self;
    fn sub(self, rhs: Self) -> Self {
        self.binary("subtractTicks@1", rhs)
    }
}
impl BitAnd for Expr<bool> {
    type Output = Self;
    fn bitand(self, rhs: Self) -> Self {
        self.binary("and@1", rhs)
    }
}

pub fn ticks(n: i64) -> Expr<Ticks> {
    Expr::new(json!(["ticks", n]))
}
pub fn lots(n: i64) -> Expr<Lots> {
    Expr::new(json!(["lots", n]))
}
/// True only when a newly posted fill triggered the decision.
pub fn is_fill() -> Expr<bool> {
    Expr::new(json!(["is_fill"]))
}
pub fn boolean(b: bool) -> Expr<bool> {
    Expr::new(json!(["bool", b]))
}
pub fn choose<T>(condition: Expr<bool>, yes: Expr<T>, no: Expr<T>) -> Expr<T> {
    Expr::new(Value::Array(vec![
        "choose".into(),
        condition.0,
        yes.0,
        no.0,
    ]))
}

#[derive(Clone, Debug)]
pub struct Quote(Id);
pub fn quote(market: &str) -> Result<Quote> {
    Ok(Quote(Id::parse(market)?))
}
fn input(id: &Id, name: &str) -> Value {
    json!(["read", format!("{}.{name}", id.as_str())])
}
impl Quote {
    pub fn difference(&self, lhs: crate::Field, rhs: crate::Field) -> Expr<Ticks> {
        let field = |k: crate::Field| Expr::<Ticks>::new(input(&self.0, k.name()));
        field(lhs) - field(rhs)
    }
    pub fn ask(&self) -> Expr<Ticks> {
        Expr::new(input(&self.0, "ask"))
    }
    pub fn bid(&self) -> Expr<Ticks> {
        Expr::new(input(&self.0, "bid"))
    }
}
pub fn inventory(market: &str) -> Result<Expr<Lots>> {
    Ok(Expr::new(input(&Id::parse(market)?, "inventory")))
}
#[derive(Clone, Debug)]
pub struct Minutes(Id);
#[derive(Clone, Debug)]
pub struct Closed(Id, usize);
pub fn minutes(market: &str) -> Result<Minutes> {
    Ok(Minutes(Id::parse(market)?))
}
fn count(n: usize) -> Result<usize> {
    (1..=512)
        .contains(&n)
        .then_some(n)
        .ok_or_else(|| refusal("invalid_size", "count"))
}
impl Minutes {
    pub fn closed(&self, bars: usize) -> Result<Closed> {
        Ok(Closed(self.0.clone(), count(bars)?))
    }
}
/// A consecutive window whose newest bar may be an earlier confirmed close.
#[derive(Clone, Debug)]
pub struct BoundedMinutes(Closed, i64);

impl BoundedMinutes {
    pub fn range_ticks(&self) -> Expr<Ticks> {
        let Self(Closed(market, count), limit) = self;
        Expr::new(json!([
            "rangeTicks@2",
            input(market, "minute"),
            count,
            limit
        ]))
    }
}

impl Closed {
    /// Require an anchor no older than max_age_ms, including equality.
    pub fn allow_previous(&self, max_age_ms: u64) -> Result<BoundedMinutes> {
        let limit = i64::try_from(max_age_ms).map_err(|_| refusal("invalid_size", "max_age_ms"))?;
        Ok(BoundedMinutes(self.clone(), limit))
    }

    pub fn range_ticks(&self) -> Expr<Ticks> {
        Expr::new(json!(["rangeTicks@1", input(&self.0, "minute"), self.1]))
    }
}

#[derive(Clone, Debug)]
pub struct Bid(Value);
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Desired;
fn order(tag: &str, slot: &str, price: Expr<Ticks>, size: Expr<Lots>) -> Result<Value> {
    if slot != "buy" {
        return Err(refusal("unauthorized_effect", slot));
    }
    check::quantity(&size.0, 1, "buy.lots")?;
    Ok(Value::Array(vec![tag.into(), slot.into(), price.0, size.0]))
}
pub fn bid(slot: &str, price: Expr<Ticks>, size: Expr<Lots>) -> Result<Bid> {
    order("bid", slot, price, size).map(Bid)
}
pub trait FullOrders {
    fn output(self) -> Expr<Desired>;
}
impl FullOrders for [Bid; 0] {
    fn output(self) -> Expr<Desired> {
        Expr::new(json!(["empty"]))
    }
}
impl FullOrders for [Bid; 1] {
    fn output(self) -> Expr<Desired> {
        let [bid] = self;
        Expr::new(bid.0)
    }
}
pub fn full<const N: usize>(orders: [Bid; N]) -> Expr<Desired>
where
    [Bid; N]: FullOrders,
{
    orders.output()
}

#[derive(Clone, Debug)]
pub enum Event {
    Fill(Id),
    Timer(NonZeroU64),
}
pub fn fill(market: &str) -> Result<Event> {
    Ok(Event::Fill(Id::parse(market)?))
}
pub fn timer(ttl_ms: u64) -> Result<Event> {
    Ok(Event::Timer(
        super::lots(ttl_ms).map_err(|_| refusal("invalid_size", "ttl_ms"))?,
    ))
}

#[derive(Clone, Debug)]
pub struct Rule {
    market: Id,
    peer: Option<(Id, Alignment)>,
    outputs: Vec<Value>,
    updates: Vec<Value>,
    events: Vec<Event>,
}
#[derive(Clone, Copy, Debug)]
enum Alignment {
    Whole,
    PerInput,
}

pub fn on(source: &Quote) -> Rule {
    Rule {
        market: source.0.clone(),
        peer: None,
        outputs: vec![],
        updates: vec![],
        events: vec![],
    }
}
impl Rule {
    pub fn aligned(self, peer: &Quote) -> Result<Self> {
        self.with_peer(peer, Alignment::Whole)
    }
    /// A missing matching peer holds only expressions reading its prices.
    pub fn aligned_inputs(self, peer: &Quote) -> Result<Self> {
        self.with_peer(peer, Alignment::PerInput)
    }
    fn with_peer(mut self, peer: &Quote, mode: Alignment) -> Result<Self> {
        if self.peer.is_some() || self.market == peer.0 {
            return Err(refusal("unsupported_alignment", "markets"));
        }
        self.peer = Some((peer.0.clone(), mode));
        Ok(self)
    }
    pub fn handle<A>(
        self,
        f: Handler<A>,
        state: &Previous,
        inputs: (&Expr<bool>, Expr<Ticks>),
        slots: [&str; 1],
    ) -> Result<Strategy> {
        if slots != ["buy"] {
            return Err(refusal("unauthorized_effect", "buy"));
        }
        if !self.outputs.is_empty() {
            return Err(refusal("invalid_port", "outputs"));
        }
        if !self.updates.is_empty() {
            return Err(refusal("conflicting_write", state.name()));
        }
        if !self.events.is_empty() || self.peer.is_some() {
            return Err(refusal("unsupported_trigger", "triggers"));
        }
        let d = json!({"op":"handle@1","slot":"buy","handler":f.0.wire(),"state":[state.name(),state.initial()],"inputs":[inputs.0.0,inputs.1.0]});
        check::declared(self.market, None, d, json!(["quote"]), None)
    }
    pub fn update<T: StateUnit>(mut self, slot: &Previous<T>, value: &Expr<T>) -> Self {
        self.updates.push(slot.assignment(value.clone()));
        self
    }
    /// Report a scalar alongside the managed buy decision without any account effect.
    pub fn observe<T: StateUnit>(mut self, name: &str, value: &Expr<T>) -> Self {
        self.outputs.push(json!([name, T::UNIT, value.0]));
        self
    }
    pub fn events(mut self, events: impl IntoIterator<Item = Event>) -> Self {
        self.events.extend(events);
        self
    }
    pub fn choose(
        self,
        guard: Expr<bool>,
        yes: Expr<Desired>,
        no: Expr<Desired>,
    ) -> Result<Strategy> {
        self.emit(choose(guard, yes, no))
    }
    pub fn emit(self, value: Expr<Desired>) -> Result<Strategy> {
        let mut rule = json!({"op":"compose@1", "slot":"buy"});
        rule["output"] = value.0;
        rule["updates"] = Value::Array(self.updates);
        let triggers = set_events(&self.market, &mut rule, self.events)?;
        if !self.outputs.is_empty() {
            rule["outputs"] = Value::Array(self.outputs);
        }
        let peer = self.peer.map(|(id, mode)| {
            rule["alignment"] = match mode {
                Alignment::Whole => "same_time",
                Alignment::PerInput => "same_time_inputs",
            }
            .into();
            id
        });
        check::declared(self.market, peer, rule, triggers, None)
    }
}
fn set_events(
    market: &Id,
    rule: &mut Value,
    events: impl IntoIterator<Item = Event>,
) -> Result<Value> {
    let mut fill = false;
    let mut ttl = None;
    for event in events {
        match event {
            Event::Fill(id) if id != *market => return Err(refusal("foreign_state", "inventory")),
            Event::Fill(_) if !fill => fill = true,
            Event::Timer(t) if ttl.is_none() && t.get() <= i64::MAX as u64 => ttl = Some(t),
            _ => return Err(refusal("unsupported_trigger", "triggers")),
        }
    }
    let mut tags = vec!["quote"];
    if fill {
        tags.push("fill");
    }
    if let Some(t) = ttl {
        tags.push("timer");
        rule["ttl_ms"] = json!(t);
        rule["expiry"] = json!(["invalidate", "withdraw"]);
    } else if let Some(d) = rule.as_object_mut() {
        d.remove("ttl_ms");
        d.remove("expiry");
    }
    Ok(json!(tags))
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub(super) struct Program {
    pub(super) wire: Value,
    history: usize,
}

fn replace_ranges(term: &mut Value, n: usize) {
    if matches!(term[0].as_str(), Some("rangeTicks@1" | "rangeTicks@2")) {
        term[2] = json!(n)
    } else if let Some(args) = term.as_array_mut() {
        for arg in args.iter_mut().skip(1) {
            if arg.is_array() {
                replace_ranges(arg, n)
            }
        }
    }
}
impl Strategy {
    pub fn read(payload: &[u8]) -> Result<Self> {
        check::read(decode_message(payload)?)
    }
    pub fn export(&self) -> Result<Vec<u8>> {
        match &self.decision {
            Decision::Composed(program) => serde_json::to_vec(&program.wire),
            _ => serde_json::to_vec(&self.wire()),
        }
        .map_err(|_| Failure::invalid())
    }

    fn expanded_wire(&self) -> Result<Value> {
        match self.expand()?.decision {
            Decision::Composed(program) => Ok(program.wire),
            _ => Err(Failure::invalid()),
        }
    }
    /// Readers only need to own the subtree handed to the caller.
    fn form(&self, op: &str, site: &str) -> Result<Cow<'_, Value>> {
        let wire = match &self.decision {
            Decision::Composed(p) => Cow::Borrowed(&p.wire),
            _ => Cow::Owned(self.expanded_wire()?),
        };
        if wire["decision"]["op"] != op {
            return Err(refusal("invalid_port", site));
        }
        Ok(wire)
    }

    // An edit infers ports from its new reads. Keep only the decision and triggers.
    fn edit_parts(&self) -> Result<(Value, Value)> {
        if let Decision::Composed(p) = &self.decision {
            return Ok((p.wire["decision"].clone(), p.wire["triggers"].clone()));
        }
        let mut wire = self.expanded_wire()?;
        Ok((wire["decision"].take(), wire["triggers"].take()))
    }

    fn revised(&self, change: impl FnOnce(&mut Value) -> Result<()>) -> Result<Self> {
        let (mut d, triggers) = self.edit_parts()?;
        change(&mut d)?;
        let peer = self.markets().1.map(Id::parse).transpose()?;
        check::declared(self.market.clone(), peer, d, triggers, None)
    }

    pub(crate) fn history(&self) -> usize {
        match &self.decision {
            Decision::Composed(p) => p.history,
            Decision::Quotes { .. } => 60,
            _ => 0,
        }
    }
    pub fn expand(&self) -> Result<Self> {
        let market = self.market.as_str();
        match &self.decision {
            Decision::Composed(_) => Ok(self.clone()),
            Decision::Target { threshold, lots: n } => {
                let bar = closed_bar(market)?;
                bar.target(choose(
                    bar.close().ge(ticks(*threshold)),
                    lots(n.get() as i64),
                    lots(0),
                ))
            }
            Decision::Cross {
                minimum,
                lots: n,
                right,
                ttl,
                prices: [l, r],
            } => {
                let x = quote(market)?;
                let y = quote(right.as_str())?;
                let diff = x.difference(*l, *r) - y.difference(*l, *r);
                on_either(&x, &y, ttl.get())?.choose(
                    diff.ge(ticks(*minimum)),
                    partial_bid("buy", x.bid(), lots(n.get() as i64))?,
                    unchanged(),
                )
            }
            Decision::Quotes {
                minimum,
                maximum,
                ceiling,
                lots: size,
                ttl,
                operation,
                prices,
            } => {
                if operation.is_some() {
                    return Err(refusal("unsupported_operation", "filter"));
                }
                let q = quote(market)?;
                let width = minutes(market)?.closed(60)?.range_ticks();
                let n = size.get() as i64;
                let ok = q.difference(prices[0], prices[1]).ge(ticks(*minimum))
                    & width.le(ticks(*maximum as i64))
                    & (inventory(market)? + lots(n)).le(lots(ceiling.get() as i64));
                let rule = match ttl {
                    Some(t) => on(&q).events([fill(market)?, timer(t.get())?]),
                    None => on(&q),
                };
                rule.choose(ok, full([bid("buy", q.bid(), lots(n))?]), full([]))
            }
        }
    }
    pub fn window(&self, bars: usize) -> Result<Self> {
        if self.history() == 0 {
            return Err(refusal("missing_port", "range.bars"));
        }
        let n = count(bars)?;
        let mut wire = self.expanded_wire()?;
        if wire["decision"]["op"] == "handle@1" {
            for expr in wire["decision"]["inputs"]
                .as_array_mut()
                .ok_or_else(Failure::invalid)?
            {
                replace_ranges(expr, n);
            }
        } else {
            for key in ["updates", "outputs"] {
                if let Some(rows) = wire["decision"].get_mut(key) {
                    for row in rows.as_array_mut().ok_or_else(Failure::invalid)? {
                        replace_ranges(&mut row[2], n);
                    }
                }
            }
            replace_ranges(&mut wire["decision"]["output"], n);
        }
        check::read(wire)
    }
    /// Evaluate an identical registered expression once per frozen event.
    pub fn share_calls(&self) -> Result<Self> {
        let mut wire = self.expanded_wire()?;
        wire["decision"]["share_calls"] = "identical@1".into();
        check::read(wire)
    }
    /// Restore independent calls for each occurrence of an expression.
    pub fn separate_calls(&self) -> Result<Self> {
        let mut wire = self.expanded_wire()?;
        wire["decision"]
            .as_object_mut()
            .ok_or_else(Failure::invalid)?
            .remove("share_calls");
        check::read(wire)
    }

    /// Replace the subset of private slots restored on an active expiry.
    pub fn reset_on_expiry<'a>(&self, names: impl IntoIterator<Item = &'a str>) -> Result<Self> {
        let mut updated = self.expand()?;
        let Decision::Composed(program) = &mut updated.decision else {
            return Err(refusal("unsupported_trigger", "expiry"));
        };
        // Only the reset subset changes. Expressions, triggers, ports and
        // history are still those of the checked immutable program.
        let decision = &mut program.wire["decision"];
        decision["reset_on_expiry"] = Value::Array(names.into_iter().map(Value::from).collect());
        check::check_resets(decision)?;
        Ok(updated)
    }
    pub fn with_events(&self, events: impl IntoIterator<Item = Event>) -> Result<Self> {
        let mut wire = self.expanded_wire()?;
        if matches!(
            wire["decision"]["op"].as_str(),
            Some("on_close@1" | "on_either@1")
        ) {
            return Err(refusal("unsupported_trigger", "triggers"));
        }
        wire["triggers"] = set_events(&self.market, &mut wire["decision"], events)?;
        check::read(wire)
    }
}
