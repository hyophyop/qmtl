//! Verify the first result against the rows in the same immutable reply.
use super::comparison;
use serde::Deserialize;
use serde_json::{Value, json};

const EXTENSION: [&str; 4] = [
    "first_decision",
    "valid_decisions",
    "first_input_hold",
    "first_command_hold",
];

fn select(record: &Value, keys: &[&str]) -> Value {
    Value::Object(
        keys.iter()
            .filter_map(|&key| record.get(key).map(|field| (key.to_owned(), field.clone())))
            .collect(),
    )
}

fn first(row: &Value, index: usize) -> Option<Value> {
    let mut output = select(
        row,
        &[
            "judged", "intent", "market", "target", "bid", "lots", "partial",
        ],
    );
    if !comparison::position(row) || !comparison::decision(&output) {
        return None;
    }
    output.as_object_mut()?.remove("judged");
    output["row"] = json!(index);
    output["automatic"] = row["automatic"].clone();
    output["event"] = select(&row["event"], &["type", "at", "market", "seq"]);
    Some(output)
}

pub(super) fn original_format(report: &Value) -> bool {
    EXTENSION.iter().all(|k| report.get(*k).is_none())
}

pub(super) fn consistent(report: &Value, progress: &Value) -> bool {
    check(report, progress) == Some(true)
}

fn preparing(positions: &Value) -> Option<bool> {
    let points = positions.as_array()?;
    let mut markets = std::collections::HashSet::new();
    for point in points {
        let [market, sequence] = point.as_array()?.as_slice() else {
            return None;
        };
        if !comparison::name(market)
            || !comparison::positive(sequence)
            || !markets.insert(market.as_str()?)
        {
            return None;
        }
    }
    Some(points.len() == 1)
}

#[derive(Default)]
struct Prefix {
    attempt: Option<usize>,
    interval: Option<[usize; 2]>,
    attempts: usize,
    valid: usize,
    duplicates: usize,
    preparation: Vec<usize>,
    decision: Option<usize>,
    quote: Option<usize>,
    unavailable: Option<usize>,
    blocked: Option<usize>,
}

impl Prefix {
    fn read(rows: &[Value], legacy: bool, recording: bool) -> Option<Self> {
        let mut seen = Self::default();
        for (i, row) in rows.iter().enumerate() {
            let intent = row["intent"].as_str()?;
            if !row["automatic"].as_bool()? {
                // Recorded clocks have already been checked by run_progress.
                if !recording {
                    row["event"]["at"][1].as_i64()?;
                }
                seen.interval.get_or_insert([i; 2])[1] = i;
            }
            let blocked = row.get("blocked");
            if let Some(reason) = blocked {
                reason.as_str().filter(|s| !s.is_empty())?;
            }
            let judged = row["judged"].as_bool()?;
            if judged || (legacy && blocked.is_some()) {
                seen.attempt.get_or_insert(i);
            }
            if !judged {
                seen.duplicates += usize::from(intent == "duplicate");
                continue;
            }
            seen.attempts += 1;
            if intent == "unavailable" {
                if row["reason"] == "alignment" && preparing(&row["positions"])? {
                    seen.preparation.push(i + 1);
                } else {
                    seen.unavailable.get_or_insert(i);
                }
                continue;
            }
            seen.valid += 1;
            seen.decision.get_or_insert(i);
            if blocked.is_some() {
                seen.blocked.get_or_insert(i);
            } else if seen.quote.is_none() && row["event"]["type"] == "quote" {
                seen.quote = Some(i);
            }
        }
        if seen.decision.is_none() && seen.unavailable.is_none() {
            seen.unavailable = seen.preparation.first().map(|row| row - 1);
        }
        Some(seen)
    }
}

fn input_hold(rows: &[Value], index: Option<usize>, progress: &Value) -> Option<Value> {
    if let Some(history) = progress["history"].get("missing")
        && let Some(end) = history.as_array()?.first()
    {
        return Some(json!({"row":null,"reason":"closed.minute","missing_end_ms":end.as_i64()?}));
    }
    let Some(i) = index else {
        return Some(Value::Null);
    };
    let row = &rows[i];
    let fields = select(row, &["judged", "intent", "reason", "missing"]);
    if !comparison::position(row) || !comparison::decision(&fields) {
        return None;
    }
    Some(json!({"row":i+1,"reason":row["reason"],"missing_end_ms":row["missing"]}))
}

fn check(report: &Value, progress: &Value) -> Option<bool> {
    let rows = match progress.get("rows") {
        Some(v) => v.as_array()?.as_slice(),
        None => &[],
    };
    // Earlier authoring@1 responses have none of the extension, never a subset.
    let legacy = original_format(report);
    let recording = matches!(report["action"].as_str(), Some("evaluate" | "simulate"));
    let seen = Prefix::read(rows, legacy, recording)?;
    let interval = match seen.interval {
        Some([a, b]) => Some([
            rows[a]["event"]["at"][1].as_i64()?,
            rows[b]["event"]["at"][1].as_i64()?,
        ]),
        None => None,
    };
    let attempt = seen.attempt.map(|i| &rows[i]).unwrap_or(&Value::Null);
    let width = &attempt["width"];
    if !(width.is_null() || width.is_u64())
        || report.get("seq")? != &attempt["event"]["seq"]
        || report.get("intent")? != &attempt["intent"]
        || report.get("width_ticks")? != width
        || Option::<[i64; 2]>::deserialize(report.get("interval_ms")?).ok()? != interval
        || report["decisions"] != seen.attempts
        || report["duplicates"] != seen.duplicates
    {
        return None;
    }
    if legacy {
        return Some(true);
    }
    let decision = match seen.decision {
        Some(i) => first(&rows[i], i + 1)?,
        None => Value::Null,
    };
    let quote = seen
        .quote
        .map(|i| {
            let event = &rows[i]["event"];
            json!([event["market"], event["seq"], i + 1])
        })
        .unwrap_or_default();
    let input = input_hold(rows, seen.unavailable, progress)?;
    let command = match seen.blocked {
        Some(i) => {
            if seen.decision != Some(i) {
                first(&rows[i], i + 1)?;
            }
            json!({"row":i+1,"reason":rows[i]["blocked"]})
        }
        None => Value::Null,
    };
    let ready = (!input.is_null() || seen.attempts > 0).then(|| input.is_null());
    let hold = match (input["row"].as_u64(), command["row"].as_u64()) {
        (Some(a), Some(b)) if b < a => &command,
        _ if input.is_null() => &command,
        _ => &input,
    };
    Some(
        report.get("first_decision")? == &decision
            && report.get("first_input_hold")? == &input
            && report.get("first_command_hold")? == &command
            && report.get("input_ready")? == &json!(ready)
            && report["valid_decisions"] == seen.valid
            && report["preparation"] == json!(seen.preparation)
            && report.get("first_valid")? == &quote
            && report.get("hold_row")? == &hold["row"]
            && report.get("hold")? == &hold["reason"]
            && report.get("missing_end_ms")? == &hold["missing_end_ms"],
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_valid_target_and_an_unavailable_input_have_distinct_positions() {
        let bar =
            json!({"type":"bar","at":[0,0,0],"market":"X","revision":1,"final":true,"hlc":[9,9,9]});
        let result = json!({"rows":[
            {"event":bar,"automatic":false,"intent":"target","market":"X","target":8,"judged":true,"blocked":"quote"},
            {"event":bar,"automatic":false,"intent":"unavailable","reason":"signal","missing":null,"judged":true,"blocked":"signal"}
        ]});
        let expected = json!({
            "seq":null,"intent":"target","interval_ms":[0,0],"width_ticks":null,
            "decisions":2,"valid_decisions":1,"duplicates":0,"preparation":[],"first_valid":null,
            "first_decision":{"row":1,"event":{"type":"bar","at":[0,0,0],"market":"X"},
                "automatic":false,"intent":"target","market":"X","target":8},
            "first_input_hold":{"row":2,"reason":"signal","missing_end_ms":null},
            "first_command_hold":{"row":1,"reason":"quote"},"input_ready":false,
            "hold_row":1,"hold":"quote","missing_end_ms":null
        });
        assert!(consistent(&expected, &result));
        for (path, value) in [
            ("/seq", json!(0)),
            ("/interval_ms/0", json!(false)),
            ("/intent", json!("unavailable")),
            ("/width_ticks", json!(true)),
            ("/first_input_hold/row", json!(1)),
            ("/first_command_hold/reason", json!("signal")),
            ("/first_decision/automatic", json!(true)),
            ("/first_decision/row", json!(true)),
            ("/first_decision/target", json!(9)),
            ("/valid_decisions", json!(2)),
            ("/input_ready", json!(true)),
            ("/hold", json!("signal")),
        ] {
            let mut bad = expected.clone();
            *bad.pointer_mut(path).unwrap() = value;
            assert!(!consistent(&bad, &result), "{path}");
        }
        let mut prior = expected;
        for (i, k) in EXTENSION.iter().enumerate() {
            prior.as_object_mut().unwrap().remove(*k);
            assert_eq!(consistent(&prior, &result), i == EXTENSION.len() - 1);
        }
    }

    #[test]
    fn first_held_row_and_only_automatic_events_in_a_legacy_report() {
        let status = json!({"rows":[
            {"event":{"type":"timer","at":[80,81,82]},"intent":"superseded","automatic":true,
             "judged":false,"blocked":"held","width":u64::MAX},
            {"event":{"type":"timer","at":[90,91,92]},"intent":"withdraw","market":"X",
             "automatic":true,"judged":true}
        ]});
        let mut prior = json!({"intent":"superseded","seq":null,"width_ticks":u64::MAX,
                               "interval_ms":null,"decisions":1,"duplicates":0});
        assert!(consistent(&prior, &status));
        prior["interval_ms"] = json!([81, 91]);
        assert!(!consistent(&prior, &status));
        prior["interval_ms"] = Value::Null;
        prior["intent"] = json!("withdraw");
        assert!(!consistent(&prior, &status));
    }

    #[test]
    fn position_counts_do_not_hide_bad_market_names_or_sequence_types() {
        assert_eq!(preparing(&json!([])), Some(false));
        assert_eq!(preparing(&json!([["X", u64::MAX]])), Some(true));
        assert_eq!(preparing(&json!([["X", 1], ["Y", 1]])), Some(false));
        for invalid in [
            json!(null),
            json!(["X", 1]),
            json!([["X", true]]),
            json!([["X", 1.0]]),
            json!([["X", 0]]),
            json!([["X", 1], ["X", 2]]),
            json!([["X#", 1]]),
        ] {
            assert_eq!(preparing(&invalid), None);
        }
    }
}
