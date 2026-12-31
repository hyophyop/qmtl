//! Typed portable recipes. Only the descriptor and deterministic checks go over the wire.
use super::{Expr, Id, Result, Ticks, refusal};
use crate::{Failure, forecast::digest};
use serde_json::{Value, json};
use std::{borrow::Cow, collections::BTreeSet, marker::PhantomData};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Full(Option<(Ticks, i64)>);
impl Full {
    pub fn bid(slot: &str, px: Ticks, size: i64) -> Result<Self> {
        if slot != "buy" {
            return Err(refusal("unauthorized_effect", "buy"));
        }
        if size <= 0 {
            return Err(refusal("invalid_size", "buy.lots"));
        }
        Ok(Self(Some((px, size))))
    }
    pub fn empty() -> Self {
        Self(None)
    }
    fn wire(self) -> Value {
        match self.0 {
            Some((Ticks(p), n)) => json!(["bid", "buy", p, n]),
            None => json!(["empty"]),
        }
    }
}

/// A required bool has no representation for an absent bar. Handlers
/// receiving this type explicitly choose what to return in that case.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Observed<T> {
    Ready(T),
    Missing(Missing),
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Missing {
    ClosedMinute(i64),
}
impl Observed<bool> {
    fn wire(self) -> Value {
        match self {
            Self::Ready(value) => json!(["ready", value]),
            Self::Missing(Missing::ClosedMinute(end)) => json!(["missing", "closed.minute", end]),
        }
    }
    fn qualifies(self) -> bool {
        self == Self::Ready(true)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Port {
    Edge,
    Handler,
}
impl Port {
    fn name(self) -> &'static str {
        match self {
            Self::Edge => "edge",
            Self::Handler => "handler",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Shape {
    Floor,
    Confirm,
    Observed,
}
impl Shape {
    fn label(self) -> &'static str {
        match self {
            Self::Floor => "floor_div",
            Self::Confirm => "confirm_bid",
            Self::Observed => "confirm_observed",
        }
    }
    fn port(self) -> Port {
        match self {
            Self::Floor => Port::Edge,
            Self::Confirm | Self::Observed => Port::Handler,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Operation {
    name: Cow<'static, str>,
    version: i64,
    shape: Shape,
    parameter: i64,
}
impl Operation {
    fn parse(raw: &Value) -> Result<Self> {
        let invalid = || refusal("invalid_input", "operation");
        let [Value::String(name), version, Value::String(kind), n] =
            raw.as_array().ok_or_else(invalid)?.as_slice()
        else {
            return Err(invalid());
        };
        let (namespace, key) = name.split_once('.').ok_or_else(invalid)?;
        Id::parse(namespace)?;
        Id::parse(key)?;
        let positive = |v: &Value, k: &str| {
            v.as_i64()
                .filter(|n| *n > 0)
                .ok_or_else(|| refusal("invalid_size", k))
        };
        let shape = match kind.as_str() {
            "floor_div" => Shape::Floor,
            "confirm_bid" => Shape::Confirm,
            "confirm_observed" => Shape::Observed,
            _ => return Err(refusal("unsupported_operation", "shape")),
        };
        Ok(Self {
            name: Cow::Owned(name.clone()),
            version: positive(version, "version")?,
            shape,
            parameter: positive(n, "parameter")?,
        })
    }
    pub(super) fn check(raw: &Value, want: Port) -> Result<Self> {
        let op = Self::parse(raw)?;
        if op.shape.port() != want {
            return Err(refusal("type_mismatch", want.name()));
        }
        Ok(op)
    }
    pub(crate) fn observes(&self) -> bool {
        self.shape == Shape::Observed
    }
    pub(super) fn wire(&self) -> Value {
        json!([self.name, self.version, self.shape.label(), self.parameter])
    }
    fn vectors(&self) -> Value {
        let mut cases = vec![];
        match self.shape {
            Shape::Floor => {
                for x in [i64::MIN, -3, -1, 0, 1, 3, i64::MAX] {
                    cases.push(json!([[x], x.div_euclid(self.parameter)]));
                }
            }
            Shape::Observed => {
                for previous in [false, true] {
                    for arg in [
                        Observed::Ready(false),
                        Observed::Ready(true),
                        Observed::Missing(Missing::ClosedMinute(-60_000)),
                    ] {
                        let (next, order) =
                            confirm(previous, arg.qualifies(), Ticks(4), self.parameter);
                        cases.push(json!([[previous, arg.wire(), 4], [next, order.wire()]]));
                    }
                }
            }
            Shape::Confirm => {
                for previous in [false, true] {
                    for eligible in [false, true] {
                        let order = confirm(previous, eligible, Ticks(4), self.parameter).1;
                        cases.push(json!([[previous, eligible, 4], [eligible, order.wire()]]));
                    }
                }
            }
        }
        Value::Array(cases)
    }
    pub(crate) fn package(&self) -> Value {
        json!({"semantic":self.wire(),"checks":self.vectors()})
    }
    pub fn binding(&self) -> Value {
        let build = digest(&json!([
            "portable@1",
            self.shape.label(),
            self.parameter,
            self.vectors()
        ]));
        json!({"semantic":self.wire(),"build":build})
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Unary<A, B>(Operation, PhantomData<fn(A) -> B>);
pub trait TickOperator {}
impl TickOperator for Unary<Ticks, Ticks> {}
impl Unary<Ticks, Ticks> {
    #[doc(hidden)]
    pub const fn __floor(name: &'static str, version: i64, parameter: i64) -> Self {
        assert!(version > 0 && parameter > 0);
        Self(
            Operation {
                name: Cow::Borrowed(name),
                version,
                parameter,
                shape: Shape::Floor,
            },
            PhantomData,
        )
    }
    pub fn apply(&self, arg: Expr<Ticks>) -> Expr<Ticks> {
        Expr::new(json!(["op", self.0.wire(), arg.0]))
    }
    pub fn calculate(&self, arg: Ticks) -> Ticks {
        Ticks(arg.0.div_euclid(self.0.parameter))
    }
}
impl From<Unary<Ticks, Ticks>> for Operation {
    fn from(v: Unary<Ticks, Ticks>) -> Self {
        v.0
    }
}
fn confirm(prev: bool, ok: bool, price: Ticks, n: i64) -> (bool, Full) {
    (ok, Full((prev && ok).then_some((price, n))))
}
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Handler<A = bool>(pub(super) Operation, PhantomData<fn(A)>);

impl<A> Handler<A> {
    const fn new(name: &'static str, version: i64, parameter: i64, shape: Shape) -> Self {
        assert!(version > 0 && parameter > 0);
        Self(
            Operation {
                name: Cow::Borrowed(name),
                version,
                parameter,
                shape,
            },
            PhantomData,
        )
    }
}
impl Handler {
    #[doc(hidden)]
    pub const fn __confirm(name: &'static str, version: i64, parameter: i64) -> Self {
        Self::new(name, version, parameter, Shape::Confirm)
    }
    pub fn calculate(&self, previous: bool, eligible: bool, price: Ticks) -> (bool, Full) {
        confirm(previous, eligible, price, self.0.parameter)
    }
}
impl Handler<Observed<bool>> {
    #[doc(hidden)]
    pub const fn __observed(name: &'static str, version: i64, parameter: i64) -> Self {
        Self::new(name, version, parameter, Shape::Observed)
    }
    pub fn calculate(
        &self,
        previous: bool,
        eligible: Observed<bool>,
        price: Ticks,
    ) -> (bool, Full) {
        confirm(previous, eligible.qualifies(), price, self.0.parameter)
    }
}
impl<A> From<Handler<A>> for Operation {
    fn from(h: Handler<A>) -> Self {
        h.0
    }
}
#[derive(Clone, Debug)]
pub struct Registry(Vec<Operation>);
impl Registry {
    pub(crate) fn read(reply: &Value) -> Result<Self> {
        let rows = reply["operations"].as_array().ok_or_else(Failure::broken)?;
        let mut keys = BTreeSet::new();
        let mut items = Vec::with_capacity(rows.len());
        for row in rows {
            let item = Operation::parse(&row["semantic"])?;
            if item.binding() != *row || !keys.insert((item.name.clone(), item.version)) {
                return Err(Failure::broken());
            }
            items.push(item);
        }
        Ok(Self(items))
    }
    fn find(&self, name: &str, version: i64, want: Shape) -> Result<Operation> {
        let op = self
            .0
            .iter()
            .find(|op| op.name == name && op.version == version)
            .ok_or_else(|| refusal("no_artifact", want.port().name()))?;
        if op.shape != want {
            return Err(refusal("type_mismatch", want.port().name()));
        }
        Ok(op.clone())
    }
    pub fn unary<I, O>(&self, name: &str, version: i64) -> Result<Unary<I, O>>
    where
        Unary<I, O>: TickOperator,
    {
        Ok(Unary(self.find(name, version, Shape::Floor)?, PhantomData))
    }
    pub fn handler(&self, name: &str, version: i64) -> Result<Handler> {
        Ok(Handler(
            self.find(name, version, Shape::Confirm)?,
            PhantomData,
        ))
    }
    pub fn observed_handler(&self, name: &str, version: i64) -> Result<Handler<Observed<bool>>> {
        Ok(Handler(
            self.find(name, version, Shape::Observed)?,
            PhantomData,
        ))
    }
}

pub(crate) fn verify_bindings(plan: &Value) -> Result<()> {
    fn visit(node: &Value, ops: &mut Vec<Operation>) -> Result<()> {
        if let Some(items) = node.as_array() {
            if items.first().is_some_and(|v| v == "op") {
                let spec = Operation::check(&node[1], Port::Edge)?;
                if !ops.contains(&spec) {
                    ops.push(spec)
                }
                return visit(&node[2], ops);
            }
            for item in items {
                visit(item, ops)?
            }
        }
        Ok(())
    }
    let d = &plan["strategy"]["decision"];
    let mut ops = vec![];
    if d["op"] == "handle@1" {
        visit(&d["inputs"], &mut ops)?;
        ops.push(Operation::check(&d["handler"], Port::Handler)?);
    } else if plan["strategy"]["ir"] == 3 {
        if d["op"] == "compose@1" {
            for group in std::iter::once(&d["updates"]).chain(d.get("outputs")) {
                for row in group.as_array().ok_or_else(Failure::broken)? {
                    let [_, _, expression] = row.as_array().ok_or_else(Failure::broken)?.as_slice()
                    else {
                        return Err(Failure::broken());
                    };
                    visit(expression, &mut ops)?;
                }
            }
        }
        visit(&d["output"], &mut ops)?;
    }
    let expected = if ops.is_empty() {
        Value::Null
    } else {
        Value::Array(ops.iter().map(Operation::binding).collect())
    };
    if plan["operations"] != expected {
        return Err(Failure::broken());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bindings_follow_first_use_across_writes_named_values_and_buy() {
        let op = |name: &str| json!([name, 1, "floor_div", 2]);
        let call = |name: &str| json!(["op", op(name), ["ticks", 7]]);
        let binding = |name: &str| Operation::parse(&op(name)).unwrap().binding();
        let (a, b, c) = ("desk.state", "desk.value", "desk.price");
        let mut plan = json!({
            "strategy":{"ir":3, "decision":{"op":"compose@1",
                "updates":[["s",["ticks",0],call(a)]],
                "outputs":[["op","ticks",["choose",["bool",true],call(a),call(b)]]],
                "output":["bid","buy",call(c),["lots",1]]
            }},
            "operations":[binding(a),binding(b),binding(c)]
        });
        verify_bindings(&plan).unwrap();
        for entries in [
            vec![a, c],
            vec![a, c, b],
            vec![a, a, b, c],
            vec![b, c],
            vec![a, b],
        ] {
            plan["operations"] = Value::Array(entries.into_iter().map(binding).collect());
            assert_eq!(
                verify_bindings(&plan).unwrap_err().error,
                "invalid_response"
            );
        }
    }
}
