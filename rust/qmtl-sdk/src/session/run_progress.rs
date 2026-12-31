//! Check an entire paper observation before exposing any run handle.
mod lifecycle;
mod rechecked;

use super::{Failure, Result, State, authoring::Stage, identifier};
use serde_json::Value;

struct Observation<'a> {
    state: &'a str,
    stage: &'a str,
    complete: bool,
    allowed: bool,
}

fn reserved(s: &str) -> bool {
    Stage::parse(s).is_some()
        || matches!(
            s,
            "held"
                | "candidate"
                | "approved"
                | "evaluation"
                | "complete"
                | "history_ready"
                | "following"
        )
}

impl Observation<'_> {
    fn consistent(&self, progress: &Value, campaign: bool) -> bool {
        let decision = &progress["decision"];
        if !decision.is_null() {
            return campaign
                && progress.get("phase").is_none()
                && self.reviewed(decision, progress);
        }
        if let Some(phase) = progress.get("phase") {
            // On a gateway failure, stage identifies the failure site.
            return phase == "accepted"
                && (self.stage == "accepted" || !reserved(self.stage))
                && !reserved(self.state)
                && !self.complete
                && !self.allowed;
        }
        let Some(stage) = Stage::parse(self.stage) else {
            return false;
        };
        if self.complete {
            return !campaign && self.state == "complete" && stage == Stage::Reconciled;
        }
        if stage == Stage::Reconciled || (campaign && stage != Stage::Accepted) {
            return false;
        }
        if self.state == self.stage {
            return !self.allowed || stage == Stage::Propagated;
        }
        !reserved(self.state) && !self.allowed
    }

    fn reviewed(&self, decision: &Value, progress: &Value) -> bool {
        let (Some(phase), Some(goal), Some(reason), Some(active)) = (
            decision["phase"].as_str(),
            decision.get("goal"),
            decision.get("reason"),
            decision["active"].as_bool(),
        ) else {
            return false;
        };
        let stage = if phase == "held" { "evaluation" } else { phase };
        if self.stage != stage {
            return false;
        }
        if active != self.allowed {
            // An active world decision can outlast a failed recording attempt.
            return active
                && phase == "reconciled"
                && goal == "record"
                && reason.is_null()
                && !self.complete
                && !reserved(self.state)
                && !matches!(
                    self.state,
                    "withdrawn"
                        | "missing_approval"
                        | "connection_failed"
                        | "read_revoked"
                        | "unauthorized"
                        | "outcome_unknown"
                )
                && progress["next"]
                    .as_str()
                    .is_some_and(|s| !s.trim().is_empty());
        }
        let expected = match reason {
            Value::Null => phase,
            Value::String(r) if r == "missing_approval" && phase == "candidate" => "candidate",
            Value::String(r) if r != "missing_approval" && !reserved(r) => r.as_str(),
            _ => return false,
        };
        if self.state != expected {
            return false;
        }
        match phase {
            "held" | "candidate" | "approved" => {
                goal.is_null()
                    && !self.complete
                    && !self.allowed
                    && (phase == "approved" || !reason.is_null())
            }
            "committed" | "propagated" | "reconciled" => {
                let reconciled = phase == "reconciled";
                match goal.as_str() {
                    Some("stop") => {
                        reason == "withdrawn" && !self.allowed && self.complete == reconciled
                    }
                    Some("record") => {
                        reason != "withdrawn"
                            && (!self.complete || reconciled)
                            && self.allowed == (reconciled && reason.is_null())
                    }
                    _ => false,
                }
            }
            _ => false,
        }
    }
}

fn list<'a>(progress: &'a Value, key: &str) -> Option<&'a [Value]> {
    match progress.get(key) {
        None if key != "orders" => Some(&[]),
        Some(Value::Array(xs)) => Some(xs),
        _ => None,
    }
}

fn commands_match(progress: &Value, journal: &str, other: &str) -> bool {
    let (Some(rows), Some(expected), Some([])) = (
        list(progress, "rows"),
        list(progress, journal),
        list(progress, other),
    ) else {
        return false;
    };
    let mut ids = std::collections::HashSet::new();
    for row in rows {
        let Some(cmd) = row.get("command") else {
            return false;
        };
        if cmd.is_null() {
            continue;
        }
        if !super::comparison::command(cmd) || expected.get(ids.len()) != Some(cmd) {
            return false;
        }
        let Some(id) = cmd[0].as_str() else {
            return false;
        };
        if !ids.insert(id) {
            return false;
        }
    }
    ids.len() == expected.len()
}

fn rows_match(receipt: &Value, progress: &Value) -> bool {
    let Some(rows) = list(progress, "rows") else {
        return false;
    };
    rows.iter().all(super::comparison::observation)
        && super::recorded_state::continuous(&receipt["plan"]["strategy"], rows)
}

pub(super) fn check(progress: &Value, receipt: &Value) -> Result<State> {
    let observed = Observation {
        state: progress["state"]
            .as_str()
            .filter(|s| identifier(s))
            .ok_or_else(Failure::broken)?,
        stage: progress["stage"]
            .as_str()
            .filter(|s| !s.is_empty())
            .ok_or_else(Failure::broken)?,
        complete: progress["complete"].as_bool().ok_or_else(Failure::broken)?,
        allowed: progress["allowed"].as_bool().ok_or_else(Failure::broken)?,
    };
    let campaign = receipt["action"] == "campaign";
    let matching = match receipt["action"].as_str() {
        Some("evaluate") => {
            rows_match(receipt, progress) && commands_match(progress, "hypothetical", "orders")
        }
        Some("simulate") => {
            rows_match(receipt, progress) && commands_match(progress, "orders", "hypothetical")
        }
        _ => true,
    };
    if !observed.consistent(progress, campaign) || !matching {
        return Err(Failure::broken());
    }
    if !campaign {
        return Ok(if observed.complete {
            State::Complete
        } else {
            State::Held(observed.state.to_owned())
        });
    }
    if !lifecycle::matches(progress) {
        return Err(Failure::broken());
    }
    let decision = &progress["decision"];
    let binding = &progress["binding"];
    if decision.is_null() {
        if progress["orders"]
            .as_array()
            .is_none_or(|xs| !xs.is_empty())
        {
            return Err(Failure::broken());
        }
    } else if progress["trade"] != false
        || !progress["orders"].is_array()
        || decision["trade"] != false
        || !progress["proof"].as_str().is_some_and(identifier)
        || decision["revision"].as_u64().is_none_or(|v| v == 0)
        || ["run", "graph", "world", "project", "artifact"]
            .iter()
            .any(|k| binding[*k] != receipt[*k] || !binding[*k].is_string())
        || [
            "account",
            "slot",
            "policy",
            "placement",
            "execution",
            "load",
        ]
        .iter()
        .any(|k| binding[*k] != receipt["plan"][*k] || binding[*k].is_null())
        || (decision["active"] == true && binding["execution"] != "paper")
    {
        return Err(Failure::broken());
    }
    Ok(State::Campaign {
        status: observed.state.to_owned(),
        active: observed.allowed,
        complete: observed.complete,
    })
}

/// Compare exact list lengths with unsigned counts. Earlier reports may omit
/// rows or hypothetical commands on an empty prefix.
pub(super) fn evidence_matches(action: &Value, progress: &Value, summary: &Value) -> bool {
    let length = |key: &str| list(progress, key).map(|xs| xs.len() as u64);
    let (Some(orders), Some(rows), Some(proposed)) =
        (length("orders"), length("rows"), length("hypothetical"))
    else {
        return false;
    };
    if summary["commands"].as_u64() != Some(orders)
        || summary["rows"].as_u64() != Some(rows)
        || summary["hypothetical"].as_u64() != Some(proposed)
    {
        return false;
    }
    let stage = &progress["stage"];
    let before_recording = action == "withdraw"
        || progress.get("phase").is_some()
        || stage == "accepted"
        || (action != "campaign" && stage == "committed");
    if before_recording && (rows > 0 || orders > 0 || proposed > 0) {
        return false;
    }
    if proposed > 0 && action != "evaluate" {
        return false;
    }
    if action == "campaign" {
        if stage == "reconciled"
            && progress["allowed"] == false
            && progress["decision"]["active"] == true
            && summary["next"] != progress["next"]
        {
            return false;
        }
        return rechecked::retained(progress, summary.get("recording"));
    }
    orders == 0 || action == "simulate"
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn pending_receipts_check_output_declarations_before_lending_a_handle() {
        let progress = json!({"state":"accepted","stage":"accepted","allowed":false,
                             "complete":false,"orders":[]});
        let outputs = json!([["basis", "ticks", ["ticks", 1]]]);
        for action in ["evaluate", "simulate"] {
            let read = |strategy: Value| {
                check(
                    &progress,
                    &json!({"action":action,"plan":{"strategy":strategy}}),
                )
            };
            let composed = |ir: Value, op: &str| {
                json!({"ir":ir,
                    "decision":{"op":op,"outputs":outputs}
                })
            };
            assert!(read(composed(json!(3), "compose@1")).is_ok());
            assert!(read(json!({"ir":2})).is_ok());
            for bad in [
                json!({"ir":3,"decision":{"op":"compose@1","outputs":[]}}),
                composed(json!(2), "compose@1"),
                composed(json!("3"), "compose@1"),
                composed(json!(3), "handle@1"),
            ] {
                assert_eq!(read(bad).unwrap_err().error, "invalid_response");
            }
        }
    }

    #[test]
    fn a_matching_summary_cannot_promote_acceptance() {
        let receipt = json!({"action":"evaluate"});
        let mut status = json!({"state":"accepted","stage":"accepted","allowed":false,"complete":false,"orders":[]});
        assert!(check(&status, &receipt).is_ok());
        status["stage"] = json!("reconciled");
        assert_eq!(
            check(&status, &receipt).unwrap_err().error,
            "invalid_response"
        );
        status["state"] = json!("complete");
        status["complete"] = json!(true);
        assert_eq!(check(&status, &receipt), Ok(State::Complete));
    }

    #[test]
    fn distinct_commands_can_refer_to_one_target_but_must_match_exactly() {
        let orders = json!([["M9", "amend", "P7", 5], ["C10", "cancel", "P7"]]);
        let mut data = json!({
            "orders": orders, "rows":[
                {"command":null},{"command":orders[0]},{"command":orders[1]}
            ]
        });
        let valid = |reply: &Value| commands_match(reply, "orders", "hypothetical");
        assert!(valid(&data));
        assert!(valid(&json!({"orders":[]})));
        assert!(!valid(&json!({})));
        for wrong in [json!(true), json!(5.0), json!(null)] {
            data["orders"][0][3] = wrong;
            assert!(!valid(&data));
        }
        data["orders"] = orders;
        data["rows"][2]["command"][0] = json!("M9");
        data["orders"][1][0] = json!("M9");
        assert!(!valid(&data));
        assert!(!valid(&json!({"rows":[{}],"orders":[]})));
    }

    #[test]
    fn commands_respect_identifier_tick_and_size_limits_in_both_projections() {
        let accepts = |item: &Value| {
            let reply = json!({"orders":[],"hypothetical":[item],"rows":[{"command":item}]});
            commands_match(&reply, "hypothetical", "orders")
        };
        for tick in [i64::MIN, i64::MAX] {
            let item = json!(["X".repeat(80), "new", "_Y-0", tick, u64::MAX]);
            assert!(accepts(&item));
            for (index, wrong) in [
                (0, json!("X".repeat(81))),
                (2, json!("M.")),
                (3, json!(1u64 << 63)),
                (4, json!(0)),
            ] {
                let mut edited = item.clone();
                edited[index] = wrong;
                assert!(!accepts(&edited));
            }
        }
    }

    #[test]
    fn a_stop_can_retain_recorded_orders_but_withdrawal_cannot_claim_them() {
        let recorded = json!({"stage":"committed","decision":{"goal":"stop"},"orders":[["old"]]});
        let counts = json!({"commands":1,"rows":0,"hypothetical":0});
        assert!(evidence_matches(&json!("campaign"), &recorded, &counts));
        assert!(!evidence_matches(&json!("withdraw"), &recorded, &counts));
        let mut wrong = counts;
        wrong["rows"] = false.into();
        assert!(!evidence_matches(&json!("campaign"), &recorded, &wrong));
    }

    #[test]
    fn a_failed_attempt_can_keep_an_active_record_goal_but_never_grants_progress() {
        let campaign = json!("campaign");
        let mut p = json!({
            "stage":"reconciled","state":"different_result","orders":[],
            "allowed":false,"complete":false,"next":"Reconcile.",
            "decision":{"phase":"reconciled","goal":"record","reason":null,"active":true}
        });
        let summary = json!({"commands":0,"rows":0,"hypothetical":0,"next":"Reconcile."});
        let held = Observation {
            state: "different_result",
            stage: "reconciled",
            complete: false,
            allowed: false,
        };
        assert!(held.consistent(&p, true));
        assert!(evidence_matches(&campaign, &p, &summary));
        p["next"] = json!("Retry.");
        assert!(!evidence_matches(&campaign, &p, &summary));
        p["next"] = json!("  ");
        assert!(!held.consistent(&p, true));
    }

    #[test]
    fn nullable_review_fields_are_still_required() {
        let approved = Observation {
            state: "approved",
            stage: "approved",
            complete: false,
            allowed: false,
        };
        let valid = json!({"phase":"approved","goal":null,"reason":null,"active":false});
        assert!(approved.reviewed(&valid, &Value::Null));
        for field in ["phase", "goal", "reason", "active"] {
            let mut invalid = valid.clone();
            invalid.as_object_mut().unwrap().remove(field);
            assert!(!approved.reviewed(&invalid, &Value::Null));
        }
    }

    #[test]
    fn recording_can_be_incomplete_after_reconciliation_but_a_stop_cannot() {
        let record = json!({"phase":"reconciled","goal":"record","reason":null,"active":true});
        let stop = json!({"phase":"reconciled","goal":"stop","reason":"withdrawn","active":false});
        for complete in [false, true] {
            let recording = Observation {
                state: "reconciled",
                stage: "reconciled",
                complete,
                allowed: true,
            };
            let stopping = Observation {
                state: "withdrawn",
                stage: "reconciled",
                complete,
                allowed: false,
            };
            assert!(recording.reviewed(&record, &Value::Null));
            assert_eq!(stopping.reviewed(&stop, &Value::Null), complete);
        }
    }
}
