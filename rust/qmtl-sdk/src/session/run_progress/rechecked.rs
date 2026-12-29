//! Earlier journal entries can survive a new instruction for the same review.
use super::super::comparison::{command, name};
use serde_json::Value;
use std::collections::{HashMap, HashSet};

enum Phase {
    Candidate,
    Approved,
    Committed,
    Propagated,
    Reconciled,
}

fn after_recheck(events: &[Value], proof: &Value, decision: &Value) -> bool {
    use Phase::*;
    if decision["revision"].as_u64() != Some(events.len() as u64 + 1) {
        return false;
    }
    let mut phase = Candidate;
    let mut reconciled = false;
    let mut target = None;
    for (i, event) in events.iter().enumerate() {
        let revision = i as u64 + 1;
        if event["proof"] != *proof || event["revision"].as_u64() != Some(revision) {
            return false;
        }
        let Some(action) = event["action"].as_array() else {
            return false;
        };
        let verb = action.first().and_then(Value::as_str);
        phase = match (phase, verb, action.len()) {
            (Candidate, Some("approve"), 5) => Approved,
            (Approved, Some("activate"), 2) => Committed,
            (Committed, Some("apply"), 1) => Propagated,
            (Propagated, Some("reconcile"), 1) => {
                reconciled = true;
                Reconciled
            }
            (Committed | Propagated | Reconciled, Some("recheck"), 2) => {
                target = Some(revision + 1);
                Committed
            }
            _ => return false,
        };
    }
    reconciled
        && target.is_some()
        && target == decision["target_version"].as_u64()
        && matches!(
            (phase, decision["phase"].as_str()),
            (Committed, Some("committed")) | (Propagated, Some("propagated"))
        )
}

/// Request IDs span a run, whereas a fill ID is local to its order.
enum Notice<'a> {
    Fill(&'a str, &'a str),
    Released(&'a str),
}

fn notice<'a>(
    entry: &'a [Value],
    row: &Value,
    requests: &HashMap<&str, &str>,
) -> Option<Notice<'a>> {
    let [_, op, key, fields @ ..] = entry else {
        return None;
    };
    let event = &row["event"];
    if !name(key) || key != &event["id"] || row.get("intent")? == "duplicate" {
        return None;
    }
    let id = key.as_str()?;
    match fields {
        [order, size]
            if op == "fill"
                && event["type"] == "fill"
                && requests.get(order.as_str()?) == Some(&"new")
                && order == &event["order"]
                && size.as_u64()? > 0
                && size == &event["lots"] =>
        {
            Some(Notice::Fill(order.as_str()?, id))
        }
        [total]
            if op == "released"
                && event["type"] == "cancel_final"
                && requests.get(id) == Some(&"cancel")
                && total.is_u64()
                && total == &event["cumulative"] =>
        {
            Some(Notice::Released(id))
        }
        _ => None,
    }
}

fn matches_journal(
    rows: &[Value],
    posted: &[Value],
    orders: &[Value],
    record: Option<&Value>,
) -> Option<bool> {
    let mut requests = HashMap::new();
    let mut fills = HashSet::new();
    let mut released = HashSet::new();
    let mut cancels = 0_usize;
    let mut last = 0;
    for entry in posted {
        let data = entry.as_array()?.as_slice();
        let [index, op, key, fields @ ..] = data else {
            return None;
        };
        let i = usize::try_from(index.as_u64()?).ok()?;
        let row = rows.get(i.checked_sub(1)?)?;
        let kind = op.as_str()?;
        match kind {
            "mark" => continue,
            "fill" | "released" => {
                if record.is_some() {
                    let unique = match notice(data, row, &requests)? {
                        Notice::Fill(order, id) => fills.insert((order, id)),
                        Notice::Released(id) => released.insert(id),
                    };
                    if !unique {
                        return None;
                    }
                }
                continue;
            }
            _ => {}
        }
        let item = orders.get(requests.len())?;
        if i <= last
            || item[0] != *key
            || item[1] != *op
            || row["command"] != *item
            || !command(item)
        {
            return None;
        }
        let offset = if kind == "new" { 3 } else { 2 };
        if item.as_array()?.get(offset..)? != fields
            || (record.is_some()
                && kind != "new"
                && requests.get(item[2].as_str()?) != Some(&"new"))
            || requests.insert(key.as_str()?, kind).is_some()
        {
            return None;
        }
        cancels += usize::from(kind == "cancel");
        last = i;
    }
    Some(
        requests.len() == orders.len()
            && record.is_none_or(|r| {
                r["recorded_fills"] == fills.len()
                    && r["cancel_requests"] == cancels
                    && r["cancel_confirmations"] == released.len()
            }),
    )
}

pub(super) fn retained(progress: &Value, record: Option<&Value>) -> bool {
    let Some(orders) = progress["orders"].as_array() else {
        return false;
    };
    // Even when the summary says zero, a posted request cannot disappear.
    let posted = progress.get("posted");
    if let Some(journal) = posted {
        let Some(entries) = journal.as_array() else {
            return false;
        };
        let rows = match progress.get("rows") {
            Some(Value::Array(rows)) => rows.as_slice(),
            _ if entries.is_empty() => &[],
            _ => return false,
        };
        if matches_journal(rows, entries, orders, record) != Some(true) {
            return false;
        }
    }
    let decision = &progress["decision"];
    if orders.is_empty() || progress["stage"] == "reconciled" || decision["goal"] == "stop" {
        return true;
    }
    posted.is_some()
        && matches!(progress["stage"].as_str(), Some("committed" | "propagated"))
        && progress["trace"]["events"]
            .as_array()
            .is_some_and(|events| after_recheck(events, &progress["proof"], decision))
}

#[cfg(test)]
mod tests {
    use super::super::evidence_matches;
    use serde_json::json;

    #[test]
    fn a_zero_count_does_not_hide_a_posted_request() {
        let action = json!("campaign");
        let counts = json!({"commands":0,"rows":2,"hypothetical":0});
        for (stage, goal) in [
            ("committed", "record"),
            ("propagated", "record"),
            ("reconciled", "record"),
            ("committed", "stop"),
            ("reconciled", "stop"),
        ] {
            let mut progress = json!({
                "stage":stage,"decision":{"goal":goal},"orders":[],
                "rows":[{"command":null},{"command":["O8","new","X",4,1]}],
                "posted":[[1,"mark",4]]
            });
            assert!(evidence_matches(&action, &progress, &counts));
            progress["posted"] = json!([[1, "mark", 4], [2, "new", "O8", 4, 1]]);
            assert!(!evidence_matches(&action, &progress, &counts));
            progress["posted"] = json!(null);
            assert!(!evidence_matches(&action, &progress, &counts));
        }
    }
}
