//! Check the declared state units and successive snapshots in one observed prefix.
use super::identifier;
use crate::strategy::composition::state::Seed;
use serde_json::Value;
use std::collections::BTreeMap;

type Slots<'a> = BTreeMap<&'a str, Seed>;

fn seeds(strategy: &Value) -> Option<Slots<'_>> {
    let decision = &strategy["decision"];
    let mut slots = Slots::new();
    if decision["op"].as_str()? == "handle@1" {
        let [name, initial] = decision["state"].as_array()?.as_slice() else {
            return None;
        };
        slots.insert(name.as_str()?, Seed::Flag(initial.as_bool()?));
    } else if let Some(updates) = decision.get("updates") {
        for update in updates.as_array()? {
            let [key, initial, _] = update.as_array()?.as_slice() else {
                return None;
            };
            let name = key.as_str()?;
            if slots
                .insert(name, Seed::read(name, initial).ok()?)
                .is_some()
            {
                return None;
            }
        }
    }
    slots.keys().all(|name| identifier(name)).then_some(slots)
}

fn consistent(slots: &mut Slots<'_>, current: &Value, write: bool) -> Option<()> {
    let values = current["values"].as_object()?;
    if values.len() != slots.len() {
        return None;
    }
    for (name, previous) in slots {
        let next = Seed::read(name, values.get(*name)?).ok()?;
        if std::mem::discriminant(previous) != std::mem::discriminant(&next)
            || (!write && *previous != next)
        {
            return None;
        }
        *previous = next;
    }
    Some(())
}

pub(super) fn slots_match(value: &Value, receipt: &Value) -> bool {
    let Some(mut slots) = seeds(&receipt["plan"]["strategy"]) else {
        return false;
    };
    if value.is_null() {
        return slots.is_empty();
    }
    consistent(&mut slots, value, true).is_some()
}

fn history(strategy: &Value, rows: &[Value]) -> Option<()> {
    let mut slots = seeds(strategy)?;
    let mut version = 0;
    for row in rows {
        let state = &row["private"];
        let number = state["version"].as_u64()?;
        let write = number != version;
        if state.as_object()?.len() != 2 || (write && (slots.is_empty() || number != version + 1)) {
            return None;
        }
        consistent(&mut slots, state, write)?;
        version = number;
    }
    Some(())
}

pub(super) fn continuous(strategy: &Value, rows: &[Value]) -> bool {
    match strategy["ir"].as_u64() {
        Some(2) => rows.iter().all(|r| r.get("private").is_none()),
        Some(3) => history(strategy, rows).is_some(),
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn state(version: u64, values: Value) -> Value {
        json!({"private":{"version":version, "values":values}})
    }

    #[test]
    fn initial_hold_same_value_write_and_repeated_version() {
        let flag = json!({"ir":3, "decision":{"op":"handle@1","state":["ready",false]}});
        let snapshot = |v, x| state(v, json!({"ready":x}));
        assert!(continuous(
            &flag,
            &[
                snapshot(0, false),
                snapshot(1, true),
                snapshot(2, true),
                snapshot(2, true),
            ]
        ));
        for wrong in [
            snapshot(0, true),
            snapshot(2, false),
            state(1, json!({"ready":1})),
            state(1, json!({"ready":["ticks",1]})),
            state(0, json!({"foreign":false})),
            json!({"private":null}),
            json!({}),
        ] {
            assert!(!continuous(&flag, &[wrong]));
        }
        let empty = json!({"ir":3, "decision":{"op":"rule@1", "updates":[]}});
        assert!(continuous(
            &empty,
            &[state(0, json!({})), state(0, json!({}))]
        ));
        assert!(!continuous(&empty, &[state(1, json!({}))]));
        assert!(!continuous(&json!({"ir":2}), &[state(0, json!({}))]));
    }

    #[test]
    fn comparisons_project_empty_state_to_null_but_rows_retain_it() {
        let receipt = |op, ir| json!({"plan":{"strategy":{"ir":ir,"decision":{"op":op}}}});
        let empty = receipt("compose@1", 3);
        assert!(slots_match(&Value::Null, &empty));
        assert!(slots_match(&Value::Null, &receipt("cross@1", 2)));
        assert!(!continuous(
            &empty["plan"]["strategy"],
            &[json!({"private":null})]
        ));
        let with_state = json!({"plan":{"strategy":{"ir":3,"decision":{
            "op":"handle@1","state":["ready",false]}}}});
        assert!(!slots_match(&Value::Null, &with_state));
        assert!(slots_match(
            &json!({"version":1,"values":{"ready":true}}),
            &with_state
        ));
    }

    #[test]
    fn parse_declared_units_and_refuse_duplicate_or_incomplete_writes() {
        let cell = json!(["clip", ["lots", 1], []]);
        let snapshot = state(0, json!({"clip":["lots",1]}));
        let valid = |updates: Value| {
            continuous(
                &json!({"ir":3,"decision":{"op":"rule@1", "updates":updates}}),
                std::slice::from_ref(&snapshot),
            )
        };
        assert!(valid(json!([cell])));
        assert!(!valid(json!([cell, cell])));
        assert!(!valid(json!([["clip", ["lots", 1]]])));
        assert!(!valid(json!([["clip", ["ticks", 1], []]])));
        assert!(!valid(json!([["clip", ["lots", 1.0], []]])));
        assert!(!valid(json!([["clip", ["lots", i64::MAX as u64 + 1], []]])));
        assert!(!valid(Value::Null));
    }
}
