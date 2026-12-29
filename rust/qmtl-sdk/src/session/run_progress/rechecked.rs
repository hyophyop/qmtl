//! Earlier journal entries can survive a new instruction for the same review.
use super::super::comparison::command;
use serde_json::Value;
use std::collections::HashSet;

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

fn matches_journal(rows: &[Value], posted: &[Value], orders: &[Value]) -> bool {
    let mut seen = HashSet::new();
    let mut last = 0;
    for entry in posted {
        let Some([index, op, key, fields @ ..]) = entry.as_array().map(Vec::as_slice) else {
            return false;
        };
        let Some(i) = index.as_u64().and_then(|n| usize::try_from(n).ok()) else {
            return false;
        };
        if i == 0 || i > rows.len() {
            return false;
        }
        // A mark can share a row with a request. A fill is not another request.
        if matches!(op.as_str(), Some("mark" | "fill" | "released")) {
            continue;
        }
        let Some(item) = orders.get(seen.len()) else {
            return false;
        };
        let Some(id) = key.as_str() else {
            return false;
        };
        if i <= last
            || !seen.insert(id)
            || item[0] != *key
            || item[1] != *op
            || rows[i - 1]["command"] != *item
            || !command(item)
        {
            return false;
        }
        let offset = if op == "new" { 3 } else { 2 };
        if item.as_array().and_then(|v| v.get(offset..)) != Some(fields) {
            return false;
        }
        last = i;
    }
    seen.len() == orders.len()
}

pub(super) fn retained(progress: &Value) -> bool {
    let Some(orders) = progress["orders"].as_array() else {
        return false;
    };
    // Even when the summary says zero, a posted request cannot disappear.
    let posted = progress.get("posted");
    if let Some(journal) = posted {
        let Some(entries) = journal.as_array() else {
            return false;
        };
        if entries.is_empty() {
            return orders.is_empty();
        }
        let Some(rows) = progress["rows"].as_array() else {
            return false;
        };
        if !matches_journal(rows, entries, orders) {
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
