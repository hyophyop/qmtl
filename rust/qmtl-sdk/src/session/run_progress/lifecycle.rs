//! Accept a lifecycle only when the rest of the same reply explains it.
use super::identifier;
use serde::Serialize;
use serde_json::{Value, json};
use std::collections::{HashMap, HashSet};

fn name(value: &Value) -> Option<&str> {
    value.as_str().filter(|s| identifier(s))
}

#[derive(Serialize)]
struct Application {
    goal: &'static str,
    committed: u64,
    applied: Option<u64>,
    reconciled: Option<u64>,
}

fn reviews(p: &Value) -> Option<(Option<u64>, Option<Application>)> {
    let events = p["trace"]["events"].as_array()?;
    if p["decision"]["revision"].as_u64()? != events.len() as u64 + 1 {
        return None;
    }
    let mut approval = None;
    let mut application = None;
    for (revision, event) in (2u64..).zip(events) {
        if event["revision"].as_u64()? != revision - 1 || event.get("proof")? != p.get("proof")? {
            return None;
        }
        match event["action"][0].as_str()? {
            "approve" => {
                approval = Some(revision);
                application = None;
            }
            kind @ ("activate" | "recheck" | "stop") => {
                application = Some(Application {
                    goal: if kind == "stop" { "stop" } else { "record" },
                    committed: revision,
                    applied: None,
                    reconciled: None,
                });
            }
            "apply" => application.as_mut()?.applied = Some(revision),
            "reconcile" => application.as_mut()?.reconciled = Some(revision),
            "tick" => (),
            _ => return None,
        }
    }
    let decision = &p["decision"];
    let target = decision.get("target_version")?;
    let goal = decision.get("goal")?;
    match &application {
        None if target.is_null() && goal.is_null() => {}
        Some(delivery)
            if target == delivery.committed
                && goal == delivery.goal
                && delivery.applied.is_none() == (decision["phase"] == "committed")
                && delivery.reconciled.is_some() == (decision["phase"] == "reconciled") => {}
        _ => return None,
    }
    Some((approval, application))
}

fn obligations(p: &Value) -> Option<Value> {
    let run = name(&p["binding"]["run"])?;
    let slot = name(&p["binding"]["slot"])?;
    let book = &p["account"];
    if !book["members"]
        .as_array()?
        .iter()
        .any(|m| m["run"] == run && m["slot"] == slot)
    {
        return Some(Value::Null);
    }
    let mut opening = book["opening"]
        .as_array()?
        .iter()
        .filter(|row| row[0] == slot);
    let mut owned = opening.next()?[1].as_u64()?;
    if opening.next().is_some() {
        return None;
    }
    let charged = book["allocation"]["by_slot"][slot].as_u64()?;
    let pending = book["ledger"]["outstanding"].as_object()?;
    let mut refs = HashMap::new();
    for row in book["links"].as_array()? {
        if row["run"] == run && row["action"] == "new" {
            refs.insert(name(&row["reference"])?, name(&row["entries"][0][1])?);
        }
    }
    let mut orders = vec![];
    let mut cancellations = HashMap::new();
    for row in p["posted"].as_array()? {
        match row[1].as_str()? {
            "new" => {
                let order = name(&row[2])?;
                if let Some(n) = pending.get(*refs.get(order)?) {
                    let remaining = n.as_u64()?;
                    if remaining > 0 {
                        orders.push((order, remaining));
                    }
                }
            }
            "fill" => owned = owned.checked_add(row[4].as_u64()?)?,
            "cancel" => {
                cancellations.insert(name(&row[2])?, name(&row[3])?);
            }
            "released" => {
                cancellations.remove(name(&row[2])?)?;
            }
            _ => (),
        }
    }
    let closing: HashSet<_> = cancellations.into_values().collect();
    let orders: Vec<_> = orders
        .into_iter()
        .map(|(key, n)| (key, n, closing.contains(key)))
        .collect();
    Some(json!({"charged":charged,"owned":owned,"orders":orders}))
}

fn project(p: &Value) -> Option<Value> {
    let data = if !p["history"]["missing"].as_array()?.is_empty() {
        "missing"
    } else if p["history"].get("cut").is_some() {
        "ready"
    } else {
        "unconfirmed"
    };
    let evaluation = match name(&p["evaluation"])? {
        "candidate" | "replay_only" => "passed",
        "evaluation_failed" | "different_result" => "failed",
        _ => "unconfirmed",
    };
    let finding = p["decision"].get("candidate_hold")?;
    let reason = if finding.is_null() {
        "eligible"
    } else {
        name(finding)?
    };
    let simulation = match p.get("simulation")? {
        Value::Null => Value::Null,
        sim => json!({
            "commands":sim["orders"].as_array()?.len(),
            "assumed_fills":sim["new_fills"].as_u64()?,
        }),
    };
    let (approval, application) = reviews(p)?;
    Some(json!({
        "result":name(&p["binding"]["assessment"])?,
        "data":data, "evaluation":evaluation,
        "nomination":{"selected":finding.is_null(),"reason":reason},
        "simulation":simulation,"approval":approval,"application":application,
        "obligations":obligations(p)?,
    }))
}

pub(super) fn matches(progress: &Value) -> bool {
    progress.get("lifecycle").is_none_or(|trail| {
        !progress["decision"].is_null() && project(progress).as_ref() == Some(trail)
    })
}
