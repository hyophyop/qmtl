//! Rebuild a checked declaration at the import boundary. All branches are checked,
//! even those that will not be demanded for a particular recording.
use super::operations::{Operation, Shape};
use super::{Decision, Id, Program, Result, Strategy, fill, refusal, set_events, timer};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Unit {
    Ticks,
    Lots,
    Bars,
    Bool,
    Full,
}
impl Unit {
    fn require(self, want: Unit, at: &str) -> Result<()> {
        if self == want {
            Ok(())
        } else {
            Err(refusal("type_mismatch", at))
        }
    }
}
fn port(name: &str) -> Result<(&str, &str, Unit)> {
    let (m, k) = name
        .split_once('.')
        .ok_or_else(|| refusal("invalid_port", name))?;
    Id::parse(m)?;
    match k {
        "ask" => Ok(("quote.ask", "ticks", Unit::Ticks)),
        "bid" => Ok(("quote.bid", "ticks", Unit::Ticks)),
        "minute" => Ok(("closed.minute", "bars", Unit::Bars)),
        "inventory" => Ok(("self.inventory", "lots", Unit::Lots)),
        _ => Err(refusal("invalid_port", name)),
    }
}

struct Scope<'a> {
    market: &'a str,
    peer: Option<&'a str>,
    keys: BTreeSet<String>,
    inputs: BTreeMap<String, Value>,
    history: usize,
    nodes: usize,
}
impl Scope<'_> {
    fn read(&mut self, key: &str, at: &str) -> Result<Unit> {
        if key.starts_with("label.") {
            return Err(refusal("noncausal_input", at));
        }
        let (source, measure, unit) = port(key)?;
        let other =
            unit == Unit::Ticks && self.peer.is_some_and(|m| key.starts_with(&format!("{m}.")));
        if !key.starts_with(&format!("{}.", self.market)) && !other {
            return Err(if unit == Unit::Lots {
                refusal("foreign_state", "inventory")
            } else {
                refusal("unsupported_alignment", "markets")
            });
        }
        self.inputs
            .entry(key.to_owned())
            .or_insert_with(|| json!([key, source, measure]));
        Ok(unit)
    }
    fn infer(&mut self, node: &Value, at: &str, depth: usize) -> Result<Unit> {
        use Unit::*;
        self.nodes = if depth == 0 { 1 } else { self.nodes + 1 };
        if depth > 32 || self.nodes > 8192 {
            return Err(refusal("buffer_limit", "expression"));
        }
        let items = node
            .as_array()
            .ok_or_else(|| refusal("invalid_input", at))?;
        let tag = items
            .first()
            .and_then(Value::as_str)
            .ok_or_else(|| refusal("invalid_input", at))?;
        let mut child = |v: &Value, site: &str| self.infer(v, site, depth + 1);
        match (tag, &items[1..]) {
            ("op", [spec, arg]) => {
                Operation::check(spec, Shape::Floor)?;
                child(arg, "edge")?.require(Ticks, "edge")?;
                Ok(Ticks)
            }
            ("read", [Value::String(key)]) => self.read(key, at),
            ("previous", [Value::String(key)]) => {
                if !self.keys.contains(key) {
                    return Err(refusal("foreign_state", key));
                }
                Ok(Bool)
            }
            ("next", [Value::String(key)]) => Err(refusal("cycle", key)),
            ("command", [Value::String(key)]) => Err(refusal("unauthorized_effect", key)),
            ("bool", [Value::Bool(_)]) => Ok(Bool),
            ("ticks" | "lots", [n]) => {
                n.as_i64().ok_or_else(|| refusal("overflow", tag))?;
                Ok(if tag == "ticks" { Ticks } else { Lots })
            }
            ("rangeTicks@1", [bars, n]) => {
                child(bars, "range.bars")?.require(Bars, "range.bars")?;
                let n = n
                    .as_u64()
                    .filter(|v| (1..=512).contains(v))
                    .ok_or_else(|| refusal("invalid_size", "count"))?;
                self.history = self.history.max(n as usize);
                Ok(Ticks)
            }
            ("subtractTicks@1", [a, b]) => {
                child(a, "subtract.lhs")?.require(Ticks, "subtract.lhs")?;
                child(b, "subtract.rhs")?.require(Ticks, "subtract.rhs")?;
                Ok(Ticks)
            }
            ("add@1" | "ge@1" | "le@1", [a, b]) => {
                let (lhs, rhs) = if tag == "add@1" {
                    ("add.lhs", "add.rhs")
                } else {
                    ("compare.lhs", "compare.rhs")
                };
                let u = child(a, lhs)?;
                if !matches!(u, Ticks | Lots) {
                    return Err(refusal("type_mismatch", lhs));
                }
                child(b, rhs)?.require(u, rhs)?;
                Ok(if tag == "add@1" { u } else { Bool })
            }
            ("and@1", [a, b]) => {
                child(a, "and.lhs")?.require(Bool, "and.lhs")?;
                child(b, "and.rhs")?.require(Bool, "and.rhs")?;
                Ok(Bool)
            }
            ("choose", [c, y, n]) => {
                child(c, "choose.if")?.require(Bool, "choose.if")?;
                let u = child(y, "choose.yes")?;
                if u == Bars {
                    return Err(refusal("type_mismatch", "choose.yes"));
                }
                child(n, "choose.no")?.require(u, "choose.no")?;
                Ok(u)
            }
            ("bid", [Value::String(slot), p, n]) => {
                if slot != "buy" {
                    return Err(refusal("unauthorized_effect", slot));
                }
                child(p, "buy.price")?.require(Ticks, "buy.price")?;
                child(n, "buy.lots")?.require(Lots, "buy.lots")?;
                if n[0] == "lots" && n[1].as_i64().is_some_and(|x| x <= 0) {
                    return Err(refusal("invalid_size", "buy.lots"));
                }
                Ok(Full)
            }
            ("empty", []) => Ok(Full),
            _ => Err(refusal("unsupported_operation", tag)),
        }
    }

    fn verify(&self, inputs: &Value) -> Result<()> {
        let mut seen = BTreeSet::new();
        let invalid = || refusal("invalid_port", "ports");
        for row in inputs.as_array().ok_or_else(invalid)? {
            let [
                Value::String(name),
                Value::String(source),
                Value::String(unit),
            ] = row.as_array().ok_or_else(invalid)?.as_slice()
            else {
                return Err(invalid());
            };
            if !seen.insert(name) {
                return Err(refusal("duplicate_port", name));
            }
            let (src, kind, _) = port(name)?;
            if source.starts_with("label.") {
                return Err(refusal("noncausal_input", name));
            }
            if source.ends_with(".inventory") && source != "self.inventory" {
                return Err(refusal("foreign_state", "inventory"));
            }
            if src != source {
                return Err(refusal("invalid_port", name));
            }
            if kind != unit {
                return Err(refusal("type_mismatch", name));
            }
        }
        if let Some(key) = seen
            .symmetric_difference(&self.inputs.keys().collect())
            .next()
        {
            return Err(refusal("invalid_port", key));
        }
        Ok(())
    }
}

pub(super) fn declared(
    market: Id,
    peer: Option<Id>,
    mut d: Value,
    triggers: Value,
    ports: Option<&Value>,
) -> Result<Strategy> {
    let mut scope = Scope {
        market: market.as_str(),
        peer: peer.as_ref().map(Id::as_str),
        keys: BTreeSet::new(),
        inputs: BTreeMap::new(),
        history: 0,
        nodes: 0,
    };
    if d["op"] == "handle@1" {
        if triggers != json!(["quote"]) || peer.is_some() {
            return Err(refusal("unsupported_trigger", "triggers"));
        }
        Operation::check(&d["handler"], Shape::Confirm)?;
        let invalid = || refusal("invalid_input", "handler");
        let [Value::String(key), Value::Bool(_)] =
            d["state"].as_array().ok_or_else(invalid)?.as_slice()
        else {
            return Err(invalid());
        };
        Id::parse(key)?;
        scope.keys.insert(key.clone());
        let [ok, price] = d["inputs"].as_array().ok_or_else(invalid)?.as_slice() else {
            return Err(invalid());
        };
        scope
            .infer(ok, "eligible", 0)?
            .require(Unit::Bool, "eligible")?;
        scope
            .infer(price, "price", 0)?
            .require(Unit::Ticks, "price")?;
    } else {
        let updates = d["updates"]
            .as_array_mut()
            .filter(|v| v.len() <= 32)
            .ok_or_else(|| refusal("buffer_limit", "updates"))?;
        for row in updates.iter() {
            let invalid = || refusal("invalid_input", "updates");
            let [Value::String(k), Value::Bool(_), _] =
                row.as_array().ok_or_else(invalid)?.as_slice()
            else {
                return Err(invalid());
            };
            Id::parse(k)?;
            if !scope.keys.insert(k.clone()) {
                return Err(refusal("conflicting_write", k));
            }
        }
        for row in updates.iter() {
            let key = row[0]
                .as_str()
                .ok_or_else(|| refusal("invalid_input", "updates"))?;
            scope.infer(&row[2], key, 0)?.require(Unit::Bool, key)?;
        }
        updates.sort_by(|a, b| a[0].as_str().cmp(&b[0].as_str()));
        scope
            .infer(&d["output"], "buy", 0)?
            .require(Unit::Full, "buy")?;
    }
    let mut markets = vec![market.as_str()];
    if let Some(other) = &peer {
        let prefix = format!("{}.", other.as_str());
        if other == &market
            || d["alignment"] != "same_time"
            || scope.history != 0
            || !scope.inputs.keys().any(|k| k.starts_with(&prefix))
            || triggers != json!(["quote"])
        {
            return Err(refusal("unsupported_alignment", "markets"));
        }
        markets.push(other.as_str());
    } else if d.get("alignment").is_some() {
        return Err(refusal("unsupported_alignment", "markets"));
    }
    if let Some(inputs) = ports {
        scope.verify(inputs)?
    }
    let ports: Vec<_> = scope.inputs.into_values().collect();
    let wire = json!({"ir":3,"markets":markets,"triggers":triggers,"ports":ports,"decision":d});
    let p = Program {
        wire,
        history: scope.history,
    };
    Ok(Strategy {
        market,
        decision: Decision::Composed(p),
    })
}

pub(super) fn read(mut raw: Value) -> Result<Strategy> {
    match raw["ir"].as_u64() {
        Some(2) => return legacy(raw),
        Some(3) => (),
        _ => return Err(refusal("unsupported_schema", "ir")),
    }
    if raw.as_object().is_none_or(|o| o.len() != 5) {
        return Err(refusal("invalid_input", "strategy"));
    }
    let markets = raw["markets"]
        .as_array()
        .filter(|v| matches!(v.len(), 1 | 2))
        .ok_or_else(|| refusal("unsupported_alignment", "markets"))?;
    let market = Id::parse(
        markets[0]
            .as_str()
            .ok_or_else(|| refusal("invalid_input", "markets"))?,
    )?;
    let peer = markets
        .get(1)
        .map(|v| {
            Id::parse(
                v.as_str()
                    .ok_or_else(|| refusal("invalid_input", "markets"))?,
            )
        })
        .transpose()?;
    let mut d = raw["decision"].take();
    let allowed: &[&str] = match d["op"].as_str() {
        Some("compose@1") => &[
            "op",
            "slot",
            "updates",
            "output",
            "expiry",
            "ttl_ms",
            "alignment",
        ],
        Some("handle@1") => &["op", "slot", "handler", "state", "inputs"],
        Some("target@1" | "quotes@1" | "cross@1") => {
            return Err(refusal("unsupported_schema", "ir"));
        }
        _ => return Err(refusal("unsupported_operation", "decision")),
    };
    if d.as_object()
        .is_none_or(|o| o.keys().any(|k| !allowed.contains(&k.as_str())))
    {
        return Err(refusal("invalid_input", "decision"));
    }
    if d["slot"] != "buy" {
        return Err(refusal("unauthorized_effect", "buy"));
    }
    let mut ts = raw["triggers"]
        .as_array()
        .ok_or_else(|| refusal("unsupported_trigger", "triggers"))?
        .clone();
    let mut events = vec![];
    if ts.iter().any(|x| x == "fill") {
        events.push(fill(market.as_str())?)
    }
    if d.get("expiry").is_some() || d.get("ttl_ms").is_some() {
        if d["expiry"] != json!(["invalidate", "withdraw"]) {
            return Err(refusal("unsupported_trigger", "expiry"));
        }
        events.push(timer(
            d["ttl_ms"]
                .as_u64()
                .ok_or_else(|| refusal("unsupported_trigger", "expiry"))?,
        )?);
    }
    let triggers = set_events(&market, &mut d, events)?;
    ts.sort_by_key(|x| match x.as_str() {
        Some("quote") => 0,
        Some("fill") => 1,
        _ => 2,
    });
    if Value::Array(ts) != triggers {
        return Err(refusal("unsupported_trigger", "triggers"));
    }
    declared(market, peer, d, triggers, Some(&raw["ports"]))
}

fn legacy(mut raw: Value) -> Result<Strategy> {
    let d = &raw["decision"];
    let bad = || refusal("invalid_input", "decision");
    let market = raw["markets"][0].as_str().ok_or_else(bad)?;
    let size = d["lots"].as_u64().ok_or_else(bad)?;
    let ttl = d
        .get("ttl_ms")
        .map(|t| t.as_u64().ok_or_else(bad))
        .transpose()?;
    let minimum = || d["minimum"].as_i64().ok_or_else(bad);
    let original = match d["op"].as_str() {
        Some("quotes@1") if d.get("filter").is_some() => {
            return Err(refusal("unsupported_operation", "filter"));
        }
        Some("quotes@1") => Strategy::quotes(
            market,
            minimum()?,
            d["maximum"].as_u64().ok_or_else(bad)?,
            d["ceiling"].as_u64().ok_or_else(bad)?,
            size,
            ttl,
        )?,
        Some("target@1") => {
            Strategy::target(market, d["threshold"].as_i64().ok_or_else(bad)?, size)?
        }
        Some("cross@1") => Strategy::cross(
            market,
            raw["markets"][1].as_str().ok_or_else(bad)?,
            minimum()?,
            size,
            ttl.ok_or_else(bad)?,
        )?,
        _ => return Err(refusal("unsupported_operation", "decision")),
    };
    let mut wire = original.wire();
    for v in [&mut wire, &mut raw] {
        for k in ["triggers", "ports"] {
            v[k].as_array_mut()
                .ok_or_else(bad)?
                .sort_by_cached_key(|v| v.to_string());
        }
    }
    if wire != raw {
        return Err(bad());
    }
    Ok(original)
}
