//! Check the projection of a campaign against this observation's postings and account.
use super::{
    comparison::{command, name},
    identifier,
};
use serde::Deserialize;
use serde_json::Value;
use std::collections::HashSet;

fn simulation_matches(simulation: &Value, rows: &[Value], record: &Value) -> Option<bool> {
    let commands = record.get("simulated_commands")?;
    let fills = record.get("simulated_fills")?;
    if simulation.is_null() {
        return Some(rows.is_empty() && commands.is_null() && fills.is_null());
    }
    let orders = simulation["orders"].as_array()?;
    let mut seen = HashSet::new();
    let mut trades = std::collections::HashMap::new();
    for row in rows {
        let item = row.get("command")?;
        if !item.is_null()
            && (orders.get(seen.len())? != item
                || !command(item)
                || !seen.insert(item[0].as_str()?))
        {
            return None;
        }
        let event = &row["event"];
        if event.get("type")? == "fill" {
            let key = (&event["order"], &event["id"]);
            let lots = event["lots"].as_u64()?;
            if !name(key.0) || !name(key.1) || lots == 0 {
                return None;
            }
            let previous = trades.insert((key.0.as_str()?, key.1.as_str()?), lots);
            let duplicate = row.get("intent")? == "duplicate";
            if previous.is_some() != duplicate || previous.is_some_and(|n| n != lots) {
                return None;
            }
        }
    }
    Some(
        seen.len() == orders.len()
            && commands == orders.len()
            && simulation["new_fills"] == trades.len()
            && fills == trades.len(),
    )
}

fn effects_match(posted: &[Value], rows: &[Value], record: &Value) -> Option<bool> {
    // Request IDs and row indices are already checked against the ordered journal.
    let mut orders = HashSet::new();
    let mut cancellations = HashSet::new();
    let mut fills = HashSet::new();
    let mut released = HashSet::new();
    for post in posted {
        let [index, op, key, fields @ ..] = post.as_array()?.as_slice() else {
            return None;
        };
        match op.as_str()? {
            "new" => {
                orders.insert(key.as_str()?);
            }
            "cancel" => {
                if !orders.contains(fields.first()?.as_str()?) {
                    return None;
                }
                cancellations.insert(key.as_str()?);
            }
            "fill" | "released" => {
                let row = rows.get(usize::try_from(index.as_u64()?).ok()?.checked_sub(1)?)?;
                let event = &row["event"];
                if !name(key) || key != &event["id"] || row.get("intent")? == "duplicate" {
                    return None;
                }
                match fields {
                    [order, size]
                        if op == "fill"
                            && event["type"] == "fill"
                            && orders.contains(order.as_str()?)
                            && order == &event["order"]
                            && size.as_u64()? > 0
                            && size == &event["lots"]
                            && fills.insert((order.as_str()?, key.as_str()?)) => {}
                    [total]
                        if op == "released"
                            && event["type"] == "cancel_final"
                            && cancellations.contains(key.as_str()?)
                            && total.is_u64()
                            && total == &event["cumulative"]
                            && released.insert(key.as_str()?) => {}
                    _ => return None,
                }
            }
            "amend" if orders.contains(fields.first()?.as_str()?) => {}
            "mark" => {}
            _ => return None,
        }
    }
    Some(
        record["recorded_fills"] == fills.len()
            && record["cancel_requests"] == cancellations.len()
            && record["cancel_confirmations"] == released.len(),
    )
}

fn assigned(progress: &Value, members: &[Value]) -> Option<bool> {
    let mut runs = HashSet::new();
    let mut slots = HashSet::new();
    let binding = &progress["binding"];
    let run = binding["run"].as_str()?;
    for member in members {
        let id = member["run"].as_str().filter(|s| identifier(s))?;
        let slot = member["slot"].as_str().filter(|s| identifier(s))?;
        if !runs.insert(id) || !slots.insert(slot) {
            return None;
        }
        if id == run
            && (binding["slot"] != slot || member.get("proof")? != progress.get("proof")?)
        {
            return None;
        }
    }
    Some(runs.contains(run))
}

fn account_matches(progress: &Value, posted: &[Value], record: &Value) -> Option<bool> {
    let account = &progress["account"];
    let ledger = &account["ledger"];
    let reserved = ledger["book"][2].as_u64()?;
    let sell = ledger["book"][3].as_u64()?;
    let reconciled = ledger["reconciled"].as_bool()?;
    let pending = ledger["outstanding"].as_object()?;
    let total = pending.values().try_fold(0_u64, |sum, n| {
        sum.checked_add(n.as_u64().filter(|q| *q > 0)?)
    })?;
    if ledger["book"].as_array()?.len() != 8
        || account["summary"].as_array()?.len() != 8
        || record["account_reserved_lots"] != reserved
        || account["summary"][2] != reserved
        || total != reserved.checked_add(sell)?
        || (reconciled && (total > 0 || ledger["book"][4] != 0 || ledger["book"][5] != 0))
    {
        return None;
    }
    let present = assigned(progress, account["members"].as_array()?)?;
    let complete = progress["complete"].as_bool()?;
    if !present && progress["stage"] == "reconciled" && !posted.is_empty() {
        return None;
    }
    let net = record.get("confirmed_slot_net")?;
    if !(present && complete && reconciled) {
        return Some(net.is_null());
    }
    let slot = progress["binding"]["slot"].as_str()?;
    let [_, _, realized, unrealized, cost, attributed] =
        <[i64; 6]>::deserialize(&ledger["by_owner"][slot]).ok()?;
    let expected = i128::from(realized) + i128::from(unrealized) - i128::from(cost);
    Some(
        expected == i128::from(attributed)
            && net == attributed
            && account["summary"][6].as_i64()? == ledger["world"][5].as_i64()?,
    )
}

fn check(progress: &Value, report: &Value) -> Option<bool> {
    if report["action"] != "campaign" {
        return Some(report.get("recording").is_none());
    }
    if let Some(next) = progress.get("next").filter(|v| !v.is_null())
        && (next.as_str()?.is_empty() || report["next"] != *next)
    {
        return None;
    }
    let Some(posted) = progress.get("posted") else {
        return Some(report.get("recording").is_none() && progress.get("account").is_none());
    };
    if progress["decision"].is_null() {
        return None;
    }
    // The first-result extension is either complete or absent on this path.
    let Some(record) = report.get("recording") else {
        return Some(report.get("first_decision").is_none());
    };
    let rows = progress["rows"].as_array()?;
    let journal = posted.as_array()?;
    Some(
        simulation_matches(progress.get("simulation")?, rows, record)?
            && effects_match(journal, rows, record)?
            && account_matches(progress, journal, record)?
            && record.get("exclusion_estimate")?.is_null()
            && record.get("venue_responses")?.is_null(),
    )
}

pub(super) fn consistent(progress: &Value, report: &Value) -> bool {
    check(progress, report) == Some(true)
}
