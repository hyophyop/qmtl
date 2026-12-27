//! Verify the first result against the rows in the same immutable reply.
use super::comparison;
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

pub(super) fn consistent(report: &Value, progress: &Value) -> bool {
    // Earlier authoring@1 responses have none of the extension, never a subset.
    EXTENSION.iter().all(|k| report.get(*k).is_none()) || check(report, progress) == Some(true)
}

fn check(report: &Value, progress: &Value) -> Option<bool> {
    let rows = match progress.get("rows") {
        Some(v) => v.as_array()?.as_slice(),
        None => &[],
    };
    let mut input = Value::Null;
    if let Some(history) = progress["history"].get("missing")
        && let Some(end) = history.as_array()?.first()
    {
        input = json!({"row":null,"reason":"closed.minute","missing_end_ms":end.as_i64()?});
    }
    let mut command = Value::Null;
    let mut decision = Value::Null;
    let mut preparation = vec![];
    let mut attempts = 0;
    let mut valid = 0;
    let mut duplicates = 0;
    let mut quote = Value::Null;
    for (i, row) in rows.iter().enumerate() {
        let at = i + 1;
        let intent = row["intent"].as_str()?;
        row["automatic"].as_bool()?;
        if !row["judged"].as_bool()? {
            duplicates += usize::from(intent == "duplicate");
            continue;
        }
        attempts += 1;
        if intent == "unavailable" {
            let why = row["reason"].as_str()?;
            if why == "alignment" && row["positions"].as_array()?.len() == 1 {
                preparation.push(at);
            } else if input.is_null() {
                if !comparison::position(row)
                    || !comparison::decision(&select(
                        row,
                        &["judged", "intent", "reason", "missing"],
                    ))
                {
                    return None;
                }
                input = json!({"row":at,"reason":why,"missing_end_ms":row["missing"]});
            }
            continue;
        }
        valid += 1;
        if decision.is_null() {
            decision = first(row, at)?;
        }
        if let Some(reason) = row.get("blocked") {
            if command.is_null() {
                command = json!({"row":at,"reason":reason.as_str().filter(|s|!s.is_empty())?});
            }
        } else if quote.is_null() && row["event"]["type"] == "quote" {
            quote = json!([row["event"]["market"], row["event"]["seq"], at]);
        }
    }
    if valid == 0
        && input.is_null()
        && let Some(row) = preparation.first()
    {
        input = json!({"row":row,"reason":"alignment","missing_end_ms":null});
    }
    let ready = if !input.is_null() {
        Value::Bool(false)
    } else if attempts > 0 {
        Value::Bool(true)
    } else {
        Value::Null
    };
    let hold = if input.is_null()
        || (!command.is_null() && command["row"].as_u64()? < input["row"].as_u64().unwrap_or(0))
    {
        &command
    } else {
        &input
    };
    Some(
        report.get("first_decision")? == &decision
            && report.get("first_input_hold")? == &input
            && report.get("first_command_hold")? == &command
            && report.get("input_ready")? == &ready
            && report["valid_decisions"] == valid
            && report["decisions"] == attempts
            && report["duplicates"] == duplicates
            && report["preparation"] == json!(preparation)
            && report.get("first_valid")? == &quote
            && report.get("hold_row")? == &hold["row"]
            && report.get("hold")? == &hold["reason"]
            && report.get("missing_end_ms")? == &hold["missing_end_ms"],
    )
}
