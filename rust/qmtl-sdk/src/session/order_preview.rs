//! Validate a proposal and its binding. Sizing stays in the kernel.
use crate::forecast::digest;
use serde_json::{Value, json};

fn size(value: &Value) -> bool {
    value.as_i64().is_some_and(|n| n > 0)
}

fn changes(rows: &Value, snapshot: &Value) -> bool {
    let (Some(rows), Some(slots), Some(open)) = (
        rows.as_array(),
        snapshot["slots"].as_array(),
        snapshot["open"].as_array(),
    ) else {
        return false;
    };
    if !(1..=64).contains(&rows.len()) {
        return false;
    }
    let mut last = "";
    for row in rows {
        let Some(slot) = row["slot"].as_str() else {
            return false;
        };
        if slot <= last
            || !slots.contains(&row["slot"])
            || !row.as_object().is_some_and(|o| o.len() == 3)
        {
            return false;
        }
        last = slot;
        match row["kind"].as_str() {
            Some("open" | "supplement") if size(&row["lots"]) => {}
            Some("cancel") => {
                let mut expected = open
                    .iter()
                    .filter(|o| o["slot"] == slot)
                    .filter_map(|o| o["id"].as_str())
                    .collect::<Vec<_>>();
                expected.sort_unstable();
                if expected.is_empty() || row["orders"] != json!(expected) {
                    return false;
                }
            }
            _ => return false,
        }
    }
    true
}

pub(super) fn matches(
    reply: &Value,
    snapshot: &Value,
    intent: &Value,
    previous: Option<&str>,
) -> bool {
    let Some(plan) = reply["plan"].as_object() else {
        return false;
    };
    let Some(binding) = reply["binding"].as_str() else {
        return false;
    };
    if !reply
        .as_object()
        .is_some_and(|o| o.len() == 3 && o.contains_key("target"))
        || binding != digest(&json!([snapshot, intent]))
        || previous.is_some_and(|old| old != binding)
    {
        return false;
    }
    let target = &reply["target"];
    let kind = intent["kind"].as_str();
    let valid = match kind {
        Some("target" | "weight") => {
            target.as_i64().is_some_and(|t| t != i64::MIN)
                && (kind != Some("target") || target == &intent["lots"])
        }
        Some("limit" | "quotes") => target.is_null(),
        _ => false,
    };
    let proposed = &reply["plan"];
    valid
        && match proposed["kind"].as_str() {
            Some("keep") => plan.len() == 1,
            Some("reconcile") => {
                plan.len() == 2
                    && matches!(
                        proposed["reason"].as_str(),
                        Some(
                            "mixed_fill"
                                | "recovery_required"
                                | "cancel_pending"
                                | "expiry_pending"
                                | "obligation_conflict"
                        )
                    )
            }
            Some("delta") => {
                plan.len() == 3
                    && kind != Some("quotes")
                    && size(&proposed["lots"])
                    && matches!(proposed["side"].as_str(), Some("buy" | "sell"))
            }
            Some("quotes") => {
                plan.len() == 2 && kind == Some("quotes") && changes(&proposed["changes"], snapshot)
            }
            _ => false,
        }
}

#[test]
fn reject_unbound_or_unsafe_edits() {
    let snapshot = json!({"slots":["near"],"open":[{"id":"a","slot":"near"}]});
    let intent = json!({"kind":"quotes","mode":"full","entries":[]});
    let binding = digest(&json!([snapshot, intent]));
    let mut value = json!({"binding": binding, "target":null, "plan":{"kind":"quotes","changes":[{"kind":"cancel","slot":"near","orders":["a"]}]}});
    assert!(matches(&value, &snapshot, &intent, Some(&binding)));
    assert!(!matches(&value, &snapshot, &intent, Some("other")));
    value["plan"]["changes"][0]["orders"] = json!(["b"]);
    assert!(!matches(&value, &snapshot, &intent, None));
    value["plan"]["changes"][0] = json!({"kind":"open","slot":"near","lots":0});
    assert!(!matches(&value, &snapshot, &intent, None));
    value["plan"] = json!({"kind":"keep","issued":true});
    assert!(!matches(&value, &snapshot, &intent, None));
}
