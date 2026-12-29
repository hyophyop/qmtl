//! Rebuild a checked declaration at the import boundary. All branches are checked,
//! even those that will not be demanded for a particular recording.
use super::operations::{Operation, Port};
use super::state::Seed;
use super::{Decision, Id, Program, Result, Strategy, fill, refusal, set_events, timer};
use crate::strategy::legacy;
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Unit {
    Ticks,
    Lots,
    Bars,
    Bool,
    Full,
    Partial,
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
#[derive(Clone, Copy, PartialEq)]
enum Feeds {
    Regular,
    Close,
    Pair,
}

pub(super) fn quantity(node: &Value, minimum: i64, site: &str) -> Result<()> {
    if node[0] == "lots" && node[1].as_i64().is_some_and(|n| n < minimum) {
        return Err(refusal("invalid_size", site));
    }
    if node[0] == "choose" {
        quantity(&node[2], minimum, site)?;
        quantity(&node[3], minimum, site)?;
    }
    Ok(())
}

struct Scope<'a> {
    feeds: Feeds,
    on_fill: bool,
    per_input: bool,
    market: &'a str,
    peer: Option<&'a str>,
    keys: BTreeMap<String, Unit>,
    inputs: BTreeMap<String, Value>,
    history: usize,
    nodes: usize,
    has_call: bool,
}
impl Scope<'_> {
    fn read(&mut self, key: &str, at: &str) -> Result<Unit> {
        if key.starts_with("label.") {
            return Err(refusal("noncausal_input", at));
        }
        let (market, field) = key
            .split_once('.')
            .ok_or_else(|| refusal("invalid_port", key))?;
        Id::validate(market)?;
        let (source, measure, unit) = match field {
            "ask" => ("quote.ask", "ticks", Unit::Ticks),
            "bid" => ("quote.bid", "ticks", Unit::Ticks),
            "close" => ("bar.close", "ticks", Unit::Ticks),
            "minute" => ("closed.minute", "bars", Unit::Bars),
            "inventory" => ("self.inventory", "lots", Unit::Lots),
            _ => return Err(refusal("invalid_port", key)),
        };
        let primary = market == self.market;
        let peer = self.peer == Some(market);
        match self.feeds {
            Feeds::Close if primary && field == "close" => {}
            Feeds::Pair if (primary || peer) && matches!(field, "bid" | "ask") => {}
            Feeds::Regular if self.per_input && !primary && unit == Unit::Bars => {
                return Err(refusal("invalid_port", key));
            }
            Feeds::Regular if field != "close" => {
                if !primary && !(peer && unit == Unit::Ticks) {
                    return Err(if unit == Unit::Lots {
                        refusal("foreign_state", "inventory")
                    } else {
                        refusal("unsupported_alignment", "markets")
                    });
                }
            }
            _ => return Err(refusal("invalid_port", key)),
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
                Operation::check(spec, Port::Edge)?;
                child(arg, "edge")?.require(Ticks, "edge")?;
                self.has_call = true;
                Ok(Ticks)
            }
            ("read", [Value::String(key)]) => self.read(key, at),
            ("is_fill", []) => {
                if self.on_fill {
                    Ok(Bool)
                } else {
                    Err(refusal("unsupported_trigger", "fill"))
                }
            }
            ("previous", [Value::String(key), rest @ ..]) => {
                let kind = match rest {
                    [] => Bool,
                    [tag] if tag == "ticks" => Ticks,
                    [tag] if tag == "lots" => Lots,
                    _ => return Err(refusal("type_mismatch", key)),
                };
                self.keys
                    .get(key)
                    .ok_or_else(|| refusal("foreign_state", key))?
                    .require(kind, key)?;
                Ok(kind)
            }
            ("next", [Value::String(key)]) => Err(refusal("cycle", key)),
            ("command", [Value::String(key)]) => Err(refusal("unauthorized_effect", key)),
            ("bool", [Value::Bool(_)]) => Ok(Bool),
            ("ticks" | "lots", [n]) => {
                n.as_i64().ok_or_else(|| refusal("overflow", tag))?;
                Ok(if tag == "ticks" { Ticks } else { Lots })
            }
            ("rangeTicks@2", [_, _]) => Err(refusal("missing_port", "max_age_ms")),
            ("rangeTicks@1", [bars, n]) | ("rangeTicks@2", [bars, n, _]) => {
                child(bars, "range.bars")?.require(Bars, "range.bars")?;
                let n = n
                    .as_u64()
                    .filter(|v| (1..=512).contains(v))
                    .ok_or_else(|| refusal("invalid_size", "count"))?;
                if tag == "rangeTicks@2" && node[3].as_i64().is_none_or(|limit| limit < 0) {
                    return Err(refusal("invalid_size", "max_age_ms"));
                }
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
            ("bid" | "partial_bid", [Value::String(slot), p, n]) => {
                if slot != "buy" {
                    return Err(refusal("unauthorized_effect", slot));
                }
                child(p, "buy.price")?.require(Ticks, "buy.price")?;
                child(n, "buy.lots")?.require(Lots, "buy.lots")?;
                quantity(n, 1, "buy.lots")?;
                Ok(if tag == "bid" { Full } else { Partial })
            }
            ("unchanged", []) => Ok(Partial),
            ("empty", []) => Ok(Full),
            _ => Err(refusal("unsupported_operation", tag)),
        }
    }

    fn verify(&self, inputs: &Value) -> Result<()> {
        let mut provided = legacy::sources(inputs)?;
        for (name, row) in &self.inputs {
            let (source, unit) = provided
                .remove(name.as_str())
                .ok_or_else(|| refusal("invalid_port", name))?;
            if row[1] != source {
                return Err(refusal("invalid_port", name));
            }
            if row[2] != unit {
                return Err(refusal("type_mismatch", name));
            }
        }
        if let Some(key) = provided.keys().next() {
            return Err(refusal("invalid_port", key));
        }
        Ok(())
    }
}

// Import validates and sorts unique writes before checking resets. Edits keep that order.
pub(super) fn position(updates: &[Value], name: &str) -> Result<usize> {
    updates
        .binary_search_by(|row| row[0].as_str().cmp(&Some(name)))
        .map_err(|_| refusal("foreign_state", name))
}

pub(super) fn check_resets(d: &mut Value) -> Result<()> {
    let Some(raw) = d.get("reset_on_expiry") else {
        return Ok(());
    };
    if d["op"] != "compose@1" || d.get("ttl_ms").is_none() {
        return Err(refusal("unsupported_trigger", "expiry"));
    }
    let invalid = || refusal("invalid_port", "reset_on_expiry");
    let names = raw
        .as_array()
        .filter(|items| !items.is_empty())
        .ok_or_else(invalid)?;
    let updates = d["updates"].as_array().ok_or_else(super::Failure::broken)?;
    let mut selected = BTreeSet::new();
    for value in names {
        let name = value.as_str().ok_or_else(invalid)?;
        position(updates, name)?;
        if !selected.insert(name) {
            return Err(refusal("conflicting_write", name));
        }
    }
    d["reset_on_expiry"] = json!(selected);
    Ok(())
}

fn check_outputs(scope: &mut Scope<'_>, value: &mut Value) -> Result<()> {
    let invalid = || refusal("invalid_port", "outputs");
    let rows = value
        .as_array_mut()
        .filter(|a| !a.is_empty())
        .ok_or_else(invalid)?;
    if rows.len() > 32 {
        return Err(refusal("buffer_limit", "outputs"));
    }
    let mut names = BTreeSet::from(["buy"]);
    for row in rows.iter() {
        let [Value::String(k), unit, expr] = row.as_array().ok_or_else(invalid)?.as_slice() else {
            return Err(invalid());
        };
        Id::validate(k).map_err(|_| refusal("invalid_port", k))?;
        if !names.insert(k.as_str()) {
            return Err(refusal("conflicting_write", k));
        }
        let want = match unit.as_str() {
            Some("ticks") => Unit::Ticks,
            Some("lots") => Unit::Lots,
            Some("bool") => Unit::Bool,
            _ => return Err(refusal("type_mismatch", k)),
        };
        scope.infer(expr, k, 0)?.require(want, k)?;
    }
    rows.sort_by(|a, b| a[0].as_str().cmp(&b[0].as_str()));
    Ok(())
}

pub(super) fn declared(
    market: Id,
    peer: Option<Id>,
    mut d: Value,
    triggers: Value,
    ports: Option<&Value>,
) -> Result<Strategy> {
    let feeds = match d["op"].as_str() {
        Some("on_close@1") => Feeds::Close,
        Some("on_either@1") => Feeds::Pair,
        _ => Feeds::Regular,
    };
    let mut scope = Scope {
        feeds,
        per_input: d["alignment"] == "same_time_inputs",
        on_fill: triggers
            .as_array()
            .is_some_and(|ts| ts.iter().any(|t| t == "fill")),
        market: market.as_str(),
        peer: peer.as_ref().map(Id::as_str),
        keys: BTreeMap::new(),
        inputs: BTreeMap::new(),
        history: 0,
        nodes: 0,
        has_call: false,
    };
    if feeds == Feeds::Close {
        if peer.is_some() {
            return Err(refusal("unsupported_alignment", "markets"));
        }
        if triggers != json!(["bar"]) {
            return Err(refusal("unsupported_trigger", "triggers"));
        }
        scope
            .infer(&d["output"], "target", 0)?
            .require(Unit::Lots, "target")?;
        quantity(&d["output"], 0, "target")?;
        if scope.inputs.is_empty() {
            return Err(refusal(
                "missing_port",
                &format!("{}.close", market.as_str()),
            ));
        }
    } else if feeds == Feeds::Pair {
        if d["ttl_ms"].as_i64().is_none_or(|n| n <= 0) {
            return Err(refusal("invalid_size", "ttl_ms"));
        }
        if triggers != json!(["quote"]) {
            return Err(refusal("unsupported_trigger", "triggers"));
        }
        scope
            .infer(&d["output"], "buy", 0)?
            .require(Unit::Partial, "buy")?;
        let prefix = format!("{}.", market.as_str());
        if peer.is_none() || !scope.inputs.keys().any(|k| k.starts_with(&prefix)) {
            return Err(refusal("unsupported_alignment", "markets"));
        }
    } else if d["op"] == "handle@1" {
        if triggers != json!(["quote"]) || peer.is_some() {
            return Err(refusal("unsupported_trigger", "triggers"));
        }
        Operation::check(&d["handler"], Port::Handler)?;
        let invalid = || refusal("invalid_input", "handler");
        let [Value::String(key), Value::Bool(_)] =
            d["state"].as_array().ok_or_else(invalid)?.as_slice()
        else {
            return Err(invalid());
        };
        Id::validate(key)?;
        scope.keys.insert(key.clone(), Unit::Bool);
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
            let [Value::String(k), initial, _] = row.as_array().ok_or_else(invalid)?.as_slice()
            else {
                return Err(invalid());
            };
            Id::validate(k)?;
            let unit = match Seed::read(k, initial)? {
                Seed::Flag(_) => Unit::Bool,
                Seed::Price(_) => Unit::Ticks,
                Seed::Size(_) => Unit::Lots,
            };
            if scope.keys.insert(k.clone(), unit).is_some() {
                return Err(refusal("conflicting_write", k));
            }
        }
        for row in updates.iter() {
            let key = row[0]
                .as_str()
                .ok_or_else(|| refusal("invalid_input", "updates"))?;
            scope
                .infer(&row[2], key, 0)?
                .require(scope.keys[key], key)?;
        }
        updates.sort_by(|a, b| a[0].as_str().cmp(&b[0].as_str()));
        check_resets(&mut d)?;
        if let Some(outputs) = d.get_mut("outputs") {
            check_outputs(&mut scope, outputs)?;
        }
        scope
            .infer(&d["output"], "buy", 0)?
            .require(Unit::Full, "buy")?;
    }
    if d.get("share_calls").is_some() && !scope.has_call {
        return Err(refusal("missing_port", "edge"));
    }
    let mut markets = vec![market.as_str()];
    if let Some(other) = &peer {
        let prefix = format!("{}.", other.as_str());
        if other == &market
            || (!scope.per_input && feeds != Feeds::Pair && d["alignment"] != "same_time")
            || (!scope.per_input && scope.history != 0)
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
    let mut wire = json!({"ir":3,"markets":markets});
    wire["triggers"] = triggers;
    wire["ports"] = Value::Array(scope.inputs.into_values().collect());
    wire["decision"] = d;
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
    if let Some(version) = raw.as_object_mut().and_then(|m| m.remove("version")) {
        if raw.get("ir").is_some() {
            return Err(refusal("duplicate_field", "ir"));
        }
        if version != 2 {
            return Err(refusal("unsupported_schema", "ir"));
        }
        raw["ir"] = version;
    }
    match raw["ir"].as_u64() {
        Some(2) => return legacy::read(raw),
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
    if let Some(selection) = d.get("share_calls")
        && (d["op"] != "compose@1" || selection != "identical@1")
    {
        return Err(refusal("unsupported_operation", "share_calls"));
    }
    let allowed: &[&str] = match d["op"].as_str() {
        Some("compose@1") => &[
            "op",
            "slot",
            "updates",
            "outputs",
            "output",
            "expiry",
            "reset_on_expiry",
            "share_calls",
            "ttl_ms",
            "alignment",
        ],
        Some("handle@1") => &["op", "slot", "handler", "state", "inputs"],
        Some("on_close@1") => &["op", "output"],
        Some("on_either@1") => &["op", "slot", "ttl_ms", "output"],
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
    if d["op"] != "on_close@1" && d["slot"] != "buy" {
        return Err(refusal(
            "unauthorized_effect",
            d["slot"].as_str().unwrap_or("buy"),
        ));
    }
    if matches!(d["op"].as_str(), Some("on_close@1" | "on_either@1")) {
        return declared(market, peer, d, raw["triggers"].take(), Some(&raw["ports"]));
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
