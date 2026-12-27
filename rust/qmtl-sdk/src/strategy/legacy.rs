//! Interpret the original v2 wire shape without reordering its operands.
//! Reconstruct a typed declaration, then account for every input field.
use super::composition::refusal;
use super::{Expression, Primitive, Registration, Result, Strategy};
use crate::Field;
use serde_json::Value;
use std::collections::BTreeMap;

fn expression(node: &Value, depth: usize) -> Result<Expression> {
    let unsupported = || refusal("unsupported_operation", "filter");
    if depth > 8 {
        return Err(unsupported());
    }
    let items = node.as_array().ok_or_else(unsupported)?;
    match items.as_slice() {
        [tag] if tag == "spread" => Ok(Expression::Spread),
        [tag] if tag == "signal" => Ok(Expression::Signal),
        [tag, n] if tag == "constant" => Ok(Expression::Constant(
            n.as_i64().ok_or_else(|| refusal("overflow", "ticks"))?,
        )),
        [op, x, y] => {
            let prim = match op.as_str() {
                Some("add") => Primitive::Add,
                Some("subtract") => Primitive::Subtract,
                Some("min") => Primitive::Min,
                Some("max") => Primitive::Max,
                _ => return Err(unsupported()),
            };
            Ok(expression(x, depth + 1)?.combine(prim, expression(y, depth + 1)?))
        }
        _ => Err(unsupported()),
    }
}

fn registered(raw: &Value) -> Result<Registration> {
    let invalid = || refusal("no_artifact", "filter");
    if raw["revision"] != 1 || raw.as_object().is_none_or(|m| m.len() != 3) {
        return Err(invalid());
    }
    Registration::v1(
        raw["name"].as_str().ok_or_else(invalid)?,
        expression(&raw["ticks"], 0)?,
    )
}

type Sources<'a> = BTreeMap<&'a str, (&'a str, &'a str)>;
pub(super) fn sources(ports: &Value) -> Result<Sources<'_>> {
    let invalid = || refusal("invalid_port", "ports");
    let mut table = Sources::new();
    for row in ports.as_array().ok_or_else(invalid)? {
        let [
            Value::String(name),
            Value::String(source),
            Value::String(unit),
        ] = row.as_array().ok_or_else(invalid)?.as_slice()
        else {
            return Err(invalid());
        };
        if table.insert(name, (source, unit)).is_some() {
            return Err(refusal("duplicate_port", name));
        }
        if source.starts_with("label.") {
            return Err(refusal("noncausal_input", name));
        }
        if source.ends_with(".inventory") && source != "self.inventory" {
            return Err(refusal("foreign_state", "inventory"));
        }
    }
    Ok(table)
}

fn field(table: &Sources<'_>, key: &str) -> Result<Field> {
    match table.get(key).map(|p| p.0) {
        Some("quote.ask") => Ok(Field::Ask),
        Some("quote.bid") => Ok(Field::Bid),
        None => Err(refusal("missing_port", key)),
        _ => Err(refusal("invalid_port", key)),
    }
}

pub(super) fn read(mut raw: Value) -> Result<Strategy> {
    let d = &raw["decision"];
    let bad = || refusal("invalid_input", "decision");
    let market = raw["markets"][0].as_str().ok_or_else(bad)?;
    let size = d["lots"].as_u64().ok_or_else(bad)?;
    let ttl = d
        .get("ttl_ms")
        .map(|t| t.as_u64().ok_or_else(bad))
        .transpose()?;
    let minimum = || d["minimum"].as_i64().ok_or_else(bad);
    let table = sources(&raw["ports"])?;
    let mut original = match d["op"].as_str() {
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
    if d["op"] != "target@1" {
        original = original.with_prices(field(&table, "lhs")?, field(&table, "rhs")?)?;
    }
    if let Some(filter) = d.get("filter") {
        original = original.with_operation(registered(filter)?)?;
    }
    let mut wire = original.wire();
    for (name, (source, unit)) in sources(&wire["ports"])? {
        let &(src, kind) = table
            .get(name)
            .ok_or_else(|| refusal("missing_port", name))?;
        if source != src {
            return Err(refusal("invalid_port", name));
        }
        if unit != kind {
            return Err(refusal("type_mismatch", name));
        }
    }
    // Each input is unique and checked by name. Compare the remaining
    // fields without serializing the expression tree or sorting port rows.
    if table.len() != wire["ports"].as_array().ok_or_else(bad)?.len() {
        return Err(bad());
    }
    for v in [&mut wire, &mut raw] {
        v["ports"].take();
        v["triggers"]
            .as_array_mut()
            .ok_or_else(bad)?
            .sort_unstable_by(|a, b| a.as_str().cmp(&b.as_str()));
    }
    if wire != raw {
        return Err(bad());
    }
    Ok(original)
}
