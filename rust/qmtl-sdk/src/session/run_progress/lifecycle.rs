//! Accept a lifecycle only when the rest of the same reply explains it.
mod evidence;

use super::identifier;
use evidence::{Evidence, Observation, Repair};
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

struct Approval<'a> {
    revision: u64,
    actor: &'a str,
    maximum: u64,
    expires: u64,
}

enum Delivery {
    Committed,
    Applied(u64),
    Reconciled(u64, u64),
}

enum Target<'a> {
    Recording { generation: &'a str },
    Withdrawal { scope: &'a str },
}

struct Commitment<'a> {
    revision: u64,
    target: Target<'a>,
    delivery: Delivery,
}

impl Commitment<'_> {
    fn withdrawing(&self) -> bool {
        matches!(self.target, Target::Withdrawal { .. })
    }

    fn report(self) -> (&'static str, Application) {
        let (phase, applied, reconciled) = match self.delivery {
            Delivery::Committed => ("committed", None, None),
            Delivery::Applied(n) => ("propagated", Some(n), None),
            Delivery::Reconciled(n, m) => ("reconciled", Some(n), Some(m)),
        };
        (
            phase,
            Application {
                goal: match self.target {
                    Target::Recording { .. } => "record",
                    Target::Withdrawal { .. } => "stop",
                },
                committed: self.revision,
                applied,
                reconciled,
            },
        )
    }
}

fn review_scope(p: &Value) -> Option<&str> {
    let review = &p["review_scope"];
    let approver = name(review.get("approver")?)?;
    if approver != "operator"
        || review["author_role"] != "author"
        || review["approver_role"] != "operator"
        || p["binding"]
            .as_object()?
            .iter()
            .any(|(key, v)| review.get(key) != Some(v))
        || review.get("maximum")? != p["decision"].get("maximum")?
        || review.get("expires")? != p["decision"].get("expires")?
    {
        return None;
    }
    Some(approver)
}

fn natural(v: &Value) -> Option<u64> {
    v.as_i64()?.try_into().ok()
}

const REVIEW_LIMIT: usize = 1024;

fn reviews(p: &Value) -> Option<(Option<u64>, Option<Application>)> {
    let approver = review_scope(p)?;
    let events = p["trace"]["events"].as_array()?;
    let decision = &p["decision"];
    if events.len() > REVIEW_LIMIT + 3 || decision["revision"].as_u64()? != events.len() as u64 + 1
    {
        return None;
    }
    let held = !decision.get("candidate_hold")?.is_null();
    let mut approval: Option<Approval> = None;
    let mut current: Option<Commitment> = None;
    let (mut at, mut cut) = (0, 0);
    let mut repair = Repair::Clear;
    for (revision, event) in (2u64..).zip(events) {
        if event["revision"].as_u64()? != revision - 1 || event.get("proof")? != p.get("proof")? {
            return None;
        }
        let (kind, args) = event["action"].as_array()?.split_first()?;
        let kind = kind.as_str()?;
        let evidence = Evidence::read(&event["env"], at)?;
        at = evidence.at;
        let withdrawn = current.as_ref().is_some_and(Commitment::withdrawing);
        if (revision > REVIEW_LIMIT as u64 + 1 && !withdrawn && kind != "stop")
            || (withdrawn && !matches!(kind, "apply" | "reconcile"))
        {
            return None;
        }
        match (kind, args) {
            ("approve", [actor, account, cap, end])
                if !held && actor == approver && account == p["binding"].get("account")? =>
            {
                let required = if approval.is_some() {
                    Repair::Renew
                } else {
                    Repair::Clear
                };
                if repair != required {
                    return None;
                }
                let maximum = natural(cap)?;
                if approval
                    .as_ref()
                    .is_some_and(|previous| previous.maximum != maximum)
                {
                    return None;
                }
                approval = Some(Approval {
                    revision,
                    actor: approver,
                    maximum,
                    expires: natural(end)?,
                });
                current = None;
                repair = Repair::Clear;
            }
            ("activate" | "recheck", [actor])
                if actor == approval.as_ref()?.actor
                    && (kind == "activate") == current.is_none() =>
            {
                if repair != Repair::Clear && !(kind == "recheck" && repair == Repair::Recheck) {
                    return None;
                }
                repair = Repair::Clear;
                current = Some(Commitment {
                    revision,
                    target: Target::Recording {
                        generation: evidence.generation,
                    },
                    delivery: Delivery::Committed,
                });
            }
            ("stop", [actor, scope])
                if actor == approver
                    && matches!(scope.as_str()?, "strategy" | "account" | "world") =>
            {
                current = Some(Commitment {
                    revision,
                    target: Target::Withdrawal {
                        scope: scope.as_str()?,
                    },
                    delivery: Delivery::Committed,
                });
            }
            ("apply", []) => {
                let delivery = &mut current.as_mut()?.delivery;
                if !matches!(delivery, Delivery::Committed) {
                    return None;
                }
                *delivery = Delivery::Applied(revision);
            }
            ("reconcile", []) => {
                let delivery = &mut current.as_mut()?.delivery;
                let Delivery::Applied(n) = *delivery else {
                    return None;
                };
                *delivery = Delivery::Reconciled(n, revision);
            }
            ("tick", [actor, fields @ ..]) if actor == approver => {
                let tick = Observation::read(fields, &p["review_scope"], cut)?;
                cut = tick.cut;
                repair = tick.after(
                    repair,
                    approval.as_ref().map(|g| g.expires),
                    at,
                    current.is_some(),
                );
                continue;
            }
            _ => return None,
        }
        // Only recording needs a current grant. Stops can drain after expiry.
        if !current.as_ref().is_some_and(Commitment::withdrawing) {
            if at >= approval.as_ref()?.expires || !evidence.qualified {
                return None;
            }
            if let Some(Target::Recording { generation }) = current.as_ref().map(|c| &c.target)
                && (*generation != evidence.generation || repair != Repair::Clear)
            {
                return None;
            }
        }
    }
    // Newer evidence can restrict the recording further, never clear a recorded hold.
    if (events.len() >= REVIEW_LIMIT || repair != Repair::Clear)
        && (decision.get("reason")?.is_null() || decision.get("active")? != false)
    {
        return None;
    }
    let reviewer = decision.get("reviewer")?;
    let maximum = decision.get("maximum")?;
    let expires = decision.get("expires")?;
    match &approval {
        Some(g) if reviewer == g.actor && maximum == g.maximum && expires == g.expires => (),
        None if reviewer.is_null() && maximum.is_null() && expires.is_null() => (),
        _ => return None,
    }
    let scope = decision.get("scope")?;
    let goal = decision.get("goal")?;
    let target = decision.get("target_version")?;
    let (phase, application) = if let Some(c) = current {
        match c.target {
            Target::Withdrawal { scope: level } if scope == level => (),
            Target::Recording { .. } if scope.is_null() => (),
            _ => return None,
        }
        let (phase, report) = c.report();
        if goal != report.goal || target != report.committed {
            return None;
        }
        (phase, Some(report))
    } else {
        if !scope.is_null() || !goal.is_null() || !target.is_null() {
            return None;
        }
        let phase = if approval.is_some() {
            "approved"
        } else if held {
            "held"
        } else {
            "candidate"
        };
        (phase, None)
    };
    if decision["phase"] != phase
        || decision["unacknowledged"] != matches!(phase, "committed" | "propagated")
    {
        return None;
    }
    Some((approval.map(|grant| grant.revision), application))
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

fn assessment(p: &Value, hold: &Value) -> Option<(&'static str, &'static str)> {
    let history = &p["history"];
    let missing = !history["missing"].as_array()?.is_empty();
    let simulated = !p.get("simulation")?.is_null();
    let outcome = name(&p["evaluation"])?;
    if outcome != "candidate" && hold != outcome && hold != "artifact_mismatch" {
        return None;
    }
    if hold.is_null()
        && (outcome != "candidate"
            || p["binding"]["execution"] != "paper"
            || !p["support"].get("finding")?.is_null())
    {
        return None;
    }
    let difference = p.get("first_difference")?;
    if !difference.is_null() && (outcome != "different_result" || difference.as_i64()? < 1) {
        return None;
    }
    if missing {
        return (outcome == "missing_history" && !simulated).then_some(("missing", "unconfirmed"));
    }
    let ready = match history.get("cut") {
        None => false,
        Some(cut) => {
            cut.as_i64()?;
            true
        }
    };
    match outcome {
        "candidate" | "replay_only" => (simulated && ready).then_some(("ready", "passed")),
        "evaluation_failed" | "different_result" => {
            (ready && simulated == (outcome == "evaluation_failed")).then_some(("ready", "failed"))
        }
        "missing_history" => None,
        _ if !simulated => Some((if ready { "ready" } else { "unconfirmed" }, "unconfirmed")),
        _ => None,
    }
}

fn project(p: &Value) -> Option<Value> {
    let finding = p["decision"].get("candidate_hold")?;
    let (data, evaluation) = assessment(p, finding)?;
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
