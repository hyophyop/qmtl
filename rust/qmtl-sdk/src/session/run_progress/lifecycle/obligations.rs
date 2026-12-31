//! Match each posting to a ledger operation, even when two slots use the same order ID.
use super::{name, natural};
use serde_json::{Value, json};
use std::collections::{HashMap, HashSet};

const OPENING_LOTS: u64 = 1;
const MAX_LOTS: u64 = 12;
const PRICE_SCALE: u64 = 100;
const UNIT_FEE: u64 = 10;

/// Renewals preserve the limit, so one pass checks every grant in the run.
pub(super) fn check_approval(maximum: u64, rows: &Value) -> Option<()> {
    let capacity = maximum.checked_sub(OPENING_LOTS)?;
    let rows = rows.as_array()?;
    (maximum <= MAX_LOTS && !rows.is_empty()).then_some(())?;
    rows.iter().try_for_each(|row| {
        let demand = natural(&row["used"])?.checked_add(natural(&row["reserved"])?)?;
        (demand <= capacity).then_some(())
    })
}

fn positive(value: &Value) -> Option<u64> {
    natural(value).filter(|&n| n > 0)
}

fn row<const N: usize>(value: &Value) -> Option<&[Value; N]> {
    value.as_array()?.as_slice().try_into().ok()
}

fn mark(value: &Value) -> bool {
    matches!(row(value), Some([frame, verb, price]) if verb == "mark"
        && natural(frame).is_some() && positive(price).is_some())
}

struct Reservation<'a> {
    run: &'a str,
    order: &'a str,
    price: u64,
    // Zero lots may still receive a final cancel. None means it has already arrived.
    remaining: Option<u64>,
    filled: u64,
}

impl Reservation<'_> {
    fn pending(&self) -> u64 {
        self.remaining.unwrap_or_default()
    }

    fn fill(&mut self, lots: u64) -> Option<()> {
        let remaining = self.remaining?.checked_sub(lots)?;
        self.filled = self.filled.checked_add(lots)?;
        self.remaining = Some(remaining);
        Some(())
    }

    fn release(&mut self, cumulative: u64) -> Option<()> {
        (self.filled == cumulative).then_some(())?;
        self.remaining.take()?;
        Some(())
    }
}

#[derive(Default)]
struct Ledger<'a> {
    orders: HashMap<&'a str, Reservation<'a>>,
    local: HashMap<&'a str, &'a str>,
    sequence: Vec<&'a str>,
    // A sibling's cancel request has no target in the account until its final notice.
    cancellations: HashMap<(&'a str, &'a str), Option<&'a str>>,
    events: HashSet<&'a str>,
    commands: HashSet<(&'a str, &'a str)>,
    fills: HashSet<(&'a str, &'a str)>,
}

impl<'a> Ledger<'a> {
    fn record(&mut self, link: &'a Value, posted: Option<&'a Value>) -> Option<()> {
        let run = name(&link["run"])?;
        let action = link["action"].as_str()?;
        let id = name(&link["reference"])?;
        if matches!(action, "new" | "amend" | "cancel") {
            self.commands.insert((run, id)).then_some(())?;
        }
        let fields = if let Some(row) = posted {
            let [frame, op, reference, values @ ..] = row.as_array()?.as_slice() else {
                return None;
            };
            (natural(frame)? == natural(&link["frame"])? && op == action && reference == id)
                .then_some(())?;
            Some(values)
        } else {
            None
        };
        let entries = link["entries"].as_array()?;
        for event in entries {
            self.events.insert(name(&event[1])?).then_some(())?;
        }
        match (action, entries.as_slice()) {
            ("new", [reserve]) => {
                let [kind, key, side, owners, price, unit] = row(reserve)?;
                let [owner] = row(owners)?;
                let [slot, lots] = row(owner)?;
                (kind == "reserve"
                    && side == "buy"
                    && slot == &link["slot"]
                    && natural(unit)? == UNIT_FEE)
                    .then_some(())?;
                let (key, price, remaining) = (name(key)?, positive(price)?, positive(lots)?);
                if let Some(values) = fields {
                    let [p, n] = values else { return None };
                    (positive(p)?.checked_mul(PRICE_SCALE)? == price && positive(n)? == remaining)
                        .then_some(())?;
                    self.local.insert(id, key);
                    self.sequence.push(key);
                }
                self.orders.insert(
                    key,
                    Reservation {
                        run,
                        order: id,
                        price,
                        remaining: Some(remaining),
                        filled: 0,
                    },
                );
            }
            ("amend", [amend]) => {
                let [kind, _, key, price] = row(amend)?;
                let order = self.orders.get_mut(name(key)?)?;
                (kind == "amend" && order.run == run && order.pending() > 0).then_some(())?;
                order.price = positive(price)?;
                if let Some(values) = fields {
                    let [target, p] = values else { return None };
                    (target == order.order
                        && positive(p)?.checked_mul(PRICE_SCALE)? == order.price)
                        .then_some(())?;
                }
            }
            ("fill", [fill, settle]) => {
                let [kind, receipt, key, n, price, cost] = row(fill)?;
                let [settlement, _, target] = row(settle)?;
                // A reservation uniquely identifies the order across all runs.
                let key = name(key)?;
                self.fills.insert((key, id)).then_some(())?;
                let order = self.orders.get_mut(key)?;
                let lots = positive(n)?;
                (kind == "fill"
                    && settlement == "settle"
                    && receipt == target
                    && order.run == run
                    && positive(price)? == order.price
                    && natural(cost)? == lots.checked_mul(UNIT_FEE)?)
                .then_some(())?;
                if let Some(values) = fields {
                    let [id, n] = values else { return None };
                    (id == order.order && positive(n)? == lots).then_some(())?;
                }
                order.fill(lots)?;
            }
            ("cancel", []) => {
                let target = if let Some(values) = fields {
                    let [id] = values else { return None };
                    Some(*self.local.get(name(id)?)?)
                } else {
                    None
                };
                self.cancellations.insert((run, id), target);
            }
            ("released", [cancel]) => {
                let [kind, _, reservation, cumulative] = row(cancel)?;
                let key = name(reservation)?;
                let target = self.cancellations.remove(&(run, id))?;
                let order = self.orders.get_mut(key)?;
                (kind == "cancel" && order.run == run).then_some(())?;
                if let Some(values) = fields {
                    let [filled] = values else { return None };
                    (target? == key && natural(filled)? == order.filled).then_some(())?;
                }
                order.release(natural(cumulative)?)?;
            }
            _ => return None,
        }
        Some(())
    }

    fn position(self, p: &Value, slot: &str) -> Option<Value> {
        let account = &p["account"];
        let ledger = &account["ledger"];
        let pending = ledger["outstanding"].as_object()?;
        let mut count = 0;
        for (key, order) in &self.orders {
            if order.pending() > 0 {
                (natural(pending.get(*key)?)? == order.pending()).then_some(())?;
                count += 1;
            }
        }
        (count == pending.len()).then_some(())?;
        let mut owned = OPENING_LOTS;
        let closing: HashSet<_> = self.cancellations.into_values().flatten().collect();
        let mut orders = Vec::new();
        let mut reserved = 0u64;
        for key in self.sequence {
            let order = self.orders.get(key)?;
            owned = owned.checked_add(order.filled)?;
            if order.pending() > 0 {
                reserved = reserved.checked_add(order.pending())?;
                orders.push((order.order, order.pending(), closing.contains(key)));
            }
        }
        if let Some(positions) = ledger.get("by_owner") {
            (natural(&positions[slot][0])? == owned).then_some(())?;
        }
        let used = owned.checked_add(reserved)?;
        let decision = &p["decision"];
        let charged = natural(&account["allocation"]["by_slot"][slot])?;
        let expected = if decision["goal"] == "stop" && decision["phase"] == "reconciled" {
            used
        } else {
            natural(&decision["maximum"])?
        };
        (charged >= used && charged == expected).then_some(())?;
        Some(json!({"charged":charged,"owned":owned,"orders":orders}))
    }
}

pub(super) fn obligations(p: &Value) -> Option<Value> {
    let run = name(&p["binding"]["run"])?;
    let slot = name(&p["binding"]["slot"])?;
    let account = &p["account"];
    let mut members = HashMap::new();
    let mut slots = HashSet::new();
    for member in account["members"].as_array()? {
        let owner = name(&member["slot"])?;
        slots.insert(owner).then_some(())?;
        members
            .insert(name(&member["run"])?, owner)
            .is_none()
            .then_some(())?;
    }
    let allocation = &account["allocation"];
    let charges = allocation["by_slot"].as_object()?;
    let total = slots.iter().try_fold(0u64, |sum, slot| {
        sum.checked_add(natural(charges.get(*slot)?)?)
    })?;
    (slots.len() == charges.len()
        && total == natural(&allocation["charged"])?
        && total.checked_add(natural(&allocation["available"])?)? == MAX_LOTS)
        .then_some(())?;
    for item in account["opening"].as_array()? {
        let [owner, lots, basis] = row(item)?;
        (slots.remove(name(owner)?) && natural(lots)? == OPENING_LOTS && positive(basis).is_some())
            .then_some(())?;
    }
    slots.is_empty().then_some(())?;
    let posted = p["posted"].as_array()?;
    let Some(&assigned) = members.get(run) else {
        return posted.is_empty().then_some(Value::Null);
    };
    (assigned == slot).then_some(())?;
    let mut records = posted.iter().filter(|row| !mark(row));
    let mut ledger = Ledger::default();
    for link in account["links"].as_array()? {
        let owner = name(&link["run"])?;
        (link["slot"] == *members.get(owner)?).then_some(())?;
        let row = if owner == run {
            Some(records.next()?)
        } else {
            None
        };
        ledger.record(link, row)?;
    }
    records.next().is_none().then_some(())?;
    ledger.position(p, slot)
}
