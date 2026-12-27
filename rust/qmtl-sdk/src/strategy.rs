//! Recording declarations are values. They hold no session, key or callback.
use crate::{Failure, Field, Id, decode_message};
use serde_json::{Value, json};
use std::num::NonZeroU64;

pub(crate) mod campaign;
pub mod composition;
mod legacy;

type Result<T> = std::result::Result<T, Failure>;

fn lots(value: u64) -> Result<NonZeroU64> {
    NonZeroU64::new(value)
        .filter(|n| n.get() <= i64::MAX as u64)
        .ok_or_else(|| {
            Failure::at(
                "strategy",
                "invalid_size",
                "Use positive sizes within signed 64-bit limits.",
            )
        })
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Expression {
    Spread,
    Signal,
    Constant(i64),
    Binary(Primitive, Box<Self>, Box<Self>),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Primitive {
    Add,
    Subtract,
    Min,
    Max,
}

impl Expression {
    pub fn combine(self, op: Primitive, other: Self) -> Self {
        Self::Binary(op, Box::new(self), Box::new(other))
    }
    fn shallow(&self, depth: usize) -> bool {
        match self {
            Self::Binary(_, a, b) => depth < 8 && a.shallow(depth + 1) && b.shallow(depth + 1),
            _ => true,
        }
    }
    fn wire(&self) -> Value {
        match self {
            Self::Spread => json!(["spread"]),
            Self::Signal => json!(["signal"]),
            Self::Constant(n) => json!(["constant", n]),
            Self::Binary(op, a, b) => {
                let key = match op {
                    Primitive::Add => "add",
                    Primitive::Subtract => "subtract",
                    Primitive::Min => "min",
                    Primitive::Max => "max",
                };
                json!([key, a.wire(), b.wire()])
            }
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Registration {
    name: Id,
    ticks: Expression,
}
impl Registration {
    /// Version one is the only executable expression grammar.
    pub fn v1(name: &str, ticks: Expression) -> Result<Self> {
        if !ticks.shallow(0) {
            return Err(Failure::at(
                "registration",
                "unsupported_operation",
                "Limit expression depth to eight.",
            ));
        }
        Ok(Self {
            name: Id::parse(name)?,
            ticks,
        })
    }
    pub fn name(&self) -> &str {
        self.name.as_str()
    }
    pub fn ticks(&self) -> &Expression {
        &self.ticks
    }
    fn wire(&self) -> Value {
        json!({"name":self.name.as_str(),"revision":1,"ticks":self.ticks.wire()})
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
enum Decision {
    Composed(composition::Program),
    Target {
        lots: NonZeroU64,
        threshold: i64,
    },
    Quotes {
        prices: [Field; 2],
        lots: NonZeroU64,
        minimum: i64,
        maximum: u64,
        ceiling: NonZeroU64,
        ttl: Option<NonZeroU64>,
        operation: Option<Registration>,
    },
    Cross {
        prices: [Field; 2],
        lots: NonZeroU64,
        right: Id,
        minimum: i64,
        ttl: NonZeroU64,
    },
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Strategy {
    market: Id,
    decision: Decision,
}

impl Strategy {
    pub fn target(market: &str, threshold: i64, size: u64) -> Result<Self> {
        Ok(Self {
            market: Id::parse(market)?,
            decision: Decision::Target {
                lots: lots(size)?,
                threshold,
            },
        })
    }
    pub fn quotes(
        market: &str,
        minimum: i64,
        maximum: u64,
        ceiling: u64,
        size: u64,
        ttl_ms: Option<u64>,
    ) -> Result<Self> {
        if size > ceiling {
            return Err(Failure::at(
                "strategy",
                "invalid_size",
                "Use a lot size within the ceiling.",
            ));
        }
        if maximum > i64::MAX as u64 {
            return Err(Failure::at(
                "strategy",
                "overflow",
                "Use a signed tick range.",
            ));
        }
        Ok(Self {
            market: Id::parse(market)?,
            decision: Decision::Quotes {
                prices: [Field::Ask, Field::Bid],
                lots: lots(size)?,
                minimum,
                maximum,
                ceiling: lots(ceiling)?,
                ttl: ttl_ms.map(lots).transpose()?,
                operation: None,
            },
        })
    }
    pub fn with_operation(mut self, registered: Registration) -> Result<Self> {
        match &mut self.decision {
            Decision::Quotes { operation, .. } if operation.is_none() => {
                *operation = Some(registered);
                Ok(self)
            }
            _ => Err(Failure::at(
                "strategy",
                "invalid_port",
                "Bind one operation to a quote strategy.",
            )),
        }
    }
    pub fn registration(&self) -> Option<&Registration> {
        if let Decision::Quotes { operation, .. } = &self.decision {
            operation.as_ref()
        } else {
            None
        }
    }

    /// Replace the calculation while preserving the binding name and revision.
    pub fn with_filter(mut self, expression: Expression) -> Result<Self> {
        let Decision::Quotes {
            operation: Some(current),
            ..
        } = &mut self.decision
        else {
            return Err(composition::refusal("missing_port", "filter"));
        };
        *current = Registration::v1(current.name(), expression)?;
        Ok(self)
    }

    pub fn with_prices(mut self, lhs: Field, rhs: Field) -> Result<Self> {
        match &mut self.decision {
            Decision::Quotes { prices, .. } | Decision::Cross { prices, .. } => {
                *prices = [lhs, rhs];
                Ok(self)
            }
            _ => Err(composition::refusal("invalid_port", "spread")),
        }
    }

    pub fn cross(left: &str, right: &str, minimum: i64, size: u64, ttl_ms: u64) -> Result<Self> {
        if left == right {
            return Err(Failure::at(
                "strategy",
                "unsupported_alignment",
                "Select two distinct markets.",
            ));
        }
        Ok(Self {
            market: Id::parse(left)?,
            decision: Decision::Cross {
                prices: [Field::Ask, Field::Bid],
                lots: lots(size)?,
                right: Id::parse(right)?,
                minimum,
                ttl: lots(ttl_ms)?,
            },
        })
    }
    pub fn wire(&self) -> Value {
        let mut markets = vec![self.market.as_str()];
        let mut ports = Vec::new();
        if let Decision::Quotes { prices, .. } | Decision::Cross { prices, .. } = &self.decision {
            ports.extend(
                ["lhs", "rhs"]
                    .into_iter()
                    .zip(prices)
                    .map(|(key, field)| [key, field.source(), "ticks"]),
            );
        }
        let mut triggers = vec!["quote"];
        let decision = match &self.decision {
            Decision::Composed(program) => return program.wire.clone(),
            Decision::Target { lots, threshold } => {
                triggers = vec!["bar"];
                ports = vec![["close", "bar.close", "ticks"]];
                json!({"op":"target@1","threshold":threshold,"lots":lots})
            }
            Decision::Quotes {
                lots,
                minimum,
                maximum,
                ceiling,
                ttl,
                operation,
                ..
            } => {
                ports.extend([
                    ["bars", "closed.minute", "bars"],
                    ["owned", "self.inventory", "lots"],
                ]);
                let mut rule = json!({"op":"quotes@1","spread":"subtractTicks@1","width":"rangeTicks@1",
                               "minimum":minimum,"maximum":maximum,"ceiling":ceiling,"lots":lots});
                if let Some(t) = ttl {
                    triggers.extend(["fill", "timer"]);
                    rule["ttl_ms"] = json!(t);
                }
                if let Some(r) = operation {
                    ports.push(["signal", "observed.signal", "ticks"]);
                    rule["filter"] = r.wire();
                }
                rule
            }
            Decision::Cross {
                lots,
                right,
                minimum,
                ttl,
                ..
            } => {
                markets.push(right.as_str());
                json!({"op":"cross@1","spread":"subtractTicks@1","minimum":minimum,"lots":lots,"ttl_ms":ttl})
            }
        };
        json!({"ir":2,"markets":markets,"ports":ports,"triggers":triggers,"decision":decision})
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Recording(Value);
impl Recording {
    pub(crate) fn wire(&self) -> Value {
        self.0.clone()
    }
    /// Validate the input envelope. The kernel verifies causal and market semantics.
    pub fn read(bytes: &[u8]) -> Result<Self> {
        if bytes.len() > 512 * 1024 {
            return Err(Failure::at(
                "recording",
                "buffer_limit",
                "Supply a smaller recording.",
            ));
        }
        let value = decode_message(bytes)?;
        if value["schema"] != 1 {
            return Err(Failure::at(
                "recording",
                "unsupported_state_version",
                "Use recording schema 1.",
            ));
        }
        if value.as_object().is_none_or(|o| o.len() != 4)
            || value["config"].as_object().is_none_or(|o| {
                o.len() != 6
                    || [
                        "cut",
                        "inventory",
                        "capacity",
                        "first_order",
                        "max_age",
                        "policy_end",
                    ]
                    .iter()
                    .any(|key| !o.contains_key(*key))
            })
        {
            return Err(Failure::invalid());
        }
        for (key, max) in [("events", 1024), ("history", 512)] {
            let rows = value[key].as_array().ok_or_else(Failure::invalid)?;
            if rows.len() > max {
                return Err(Failure::at(
                    "recording",
                    "buffer_limit",
                    "Supply fewer observations.",
                ));
            }
            if rows.iter().any(|v| !v.is_object()) {
                return Err(Failure::invalid());
            }
        }
        Ok(Self(value))
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum TrialKind {
    Evaluate,
    Simulate,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Placement {
    Local,
    Worker,
}

#[derive(Clone, Debug)]
pub struct Trial {
    strategy: Strategy,
    recording: Recording,
    kind: TrialKind,
    placement: Placement,
    required: bool,
    artifact: Option<Id>,
}
impl Placement {
    pub(crate) fn name(self) -> &'static str {
        match self {
            Self::Local => "local",
            Self::Worker => "worker",
        }
    }
}

impl Trial {
    pub fn new(
        strategy: Strategy,
        recording: Recording,
        kind: TrialKind,
        placement: Placement,
    ) -> Self {
        Self {
            strategy,
            recording,
            kind,
            placement,
            required: false,
            artifact: None,
        }
    }
    pub fn require_latency(mut self) -> Self {
        self.required = true;
        self
    }
    pub fn bind(mut self, artifact: Id) -> Self {
        self.artifact = Some(artifact);
        self
    }
    pub fn wire(&self) -> Value {
        let placement = self.placement.name();
        let kind = match self.kind {
            TrialKind::Evaluate => "evaluate",
            TrialKind::Simulate => "simulate",
        };
        let latency = if self.required {
            "required"
        } else {
            "exploratory"
        };
        json!({"kind":kind,"placement":placement,"artifact":self.artifact.as_ref().map_or("current",Id::as_str),
               "latency":latency,"recording":self.recording.0,"strategy":self.strategy.wire()})
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn typed_invariants() {
        assert!(Strategy::quotes("X", 5, 12, 1, 2, None).is_err());
        assert!(Strategy::cross("X", "X", 2, 1, 100).is_err());
        assert!(Strategy::quotes("X", 5, 12, 2, 1, Some(0)).is_err());
        let deep = (0..9).fold(Expression::Spread, |e, _| {
            e.combine(Primitive::Min, Expression::Signal)
        });
        assert!(Registration::v1("edge", deep).is_err());
        assert!(Recording::read(br#"{"schema":0}"#).is_err());
    }
}
