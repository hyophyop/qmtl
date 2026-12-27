//! Binance Spot research declarations. No socket is opened by a builder.
use crate::{Failure, forecast::digest};
use serde_json::{Value, json};

mod event;

type Result<T> = std::result::Result<T, Failure>;
const STREAMS: usize = 64;
const SLOTS: usize = 32;

pub struct Binance;
pub struct Symbols(Vec<String>);

impl From<&str> for Symbols {
    fn from(symbol: &str) -> Self {
        Self(vec![symbol.to_owned()])
    }
}
impl From<String> for Symbols {
    fn from(symbol: String) -> Self {
        Self(vec![symbol])
    }
}
impl<const N: usize, T: Into<String>> From<[T; N]> for Symbols {
    fn from(symbols: [T; N]) -> Self {
        Self(symbols.into_iter().map(Into::into).collect())
    }
}
impl<T: Into<String>> From<Vec<T>> for Symbols {
    fn from(symbols: Vec<T>) -> Self {
        Self(symbols.into_iter().map(Into::into).collect())
    }
}

impl Binance {
    pub fn book_ticker(symbols: impl Into<Symbols>) -> BookTicker {
        let mut symbols = symbols.into().0;
        symbols.sort_unstable();
        symbols.dedup();
        BookTicker {
            symbols,
            connections: 1,
            shards: None,
        }
    }
}

#[derive(Clone, Debug)]
pub struct BookTicker {
    symbols: Vec<String>,
    connections: usize,
    shards: Option<usize>,
}

impl BookTicker {
    pub fn connections(mut self, count: usize) -> Result<Self> {
        self.connections = count;
        self.check()?;
        Ok(self)
    }
    pub fn shards(mut self, count: usize) -> Result<Self> {
        self.shards = Some(count);
        self.check()?;
        Ok(self)
    }
    fn check(&self) -> Result<usize> {
        let symbols = &self.symbols;
        let minimum = symbols.len().div_ceil(STREAMS);
        let count = self.shards.unwrap_or(minimum);
        if self.connections == 0
            || count == 0
            || count > symbols.len()
            || symbols.iter().any(|s| !symbol_valid(s))
        {
            return Err(Failure::invalid());
        }
        if count < minimum || self.connections > SLOTS / count {
            return Err(Failure::at(
                "market",
                "capacity_exceeded",
                "Check connection slots and symbol groups.",
            ));
        }
        Ok(count)
    }

    pub fn latest(self, ttl_us: u64, minimum_bps: u64) -> Result<Market> {
        let count = self.check()?;
        if ttl_us == 0 || ttl_us > i64::MAX as u64 || minimum_bps > i64::MAX as u64 {
            return Err(Failure::invalid());
        }
        let groups: Vec<Vec<&String>> = (0..count)
            .map(|i| self.symbols.iter().skip(i).step_by(count).collect())
            .collect();
        let wire = json!({
            "ir":1,"kind":"receive",
            "logical":{
                "source":{"venue":"binance-spot","channel":"bookTicker","symbols":self.symbols},
                "observation":{"policy":"latest_snapshot","ttl_us":ttl_us},
                "decision":{"op":"spreadBps@1","minimum_bps":minimum_bps}
            },
            "reception":{"connections":self.connections,"shards":self.shards}
        });
        let mut plan = wire.clone();
        plan["version"] = json!(1);
        plan["groups"] = json!(groups);
        plan["requested"] = json!(count * self.connections);
        Ok(Market { wire, plan })
    }
}

#[derive(Clone, Debug)]
pub struct Market {
    wire: Value,
    plan: Value,
}
impl Market {
    pub fn wire(&self) -> &Value {
        &self.wire
    }
    pub fn plan(&self) -> &Value {
        &self.plan
    }
    pub fn graph(&self) -> String {
        digest(&self.wire["logical"])
    }
}

fn reconstruct(plan: &Value) -> Option<Market> {
    let logical = &plan["logical"];
    let symbols: Vec<String> = serde_json::from_value(logical["source"]["symbols"].clone()).ok()?;
    let reception = &plan["reception"];
    let mut source = Binance::book_ticker(symbols)
        .connections(serde_json::from_value(reception["connections"].clone()).ok()?)
        .ok()?;
    if !reception["shards"].is_null() {
        source = source
            .shards(serde_json::from_value(reception["shards"].clone()).ok()?)
            .ok()?;
    }
    let market = source
        .latest(
            logical["observation"]["ttl_us"].as_u64()?,
            logical["decision"]["minimum_bps"].as_u64()?,
        )
        .ok()?;
    (market.plan() == plan).then_some(market)
}

pub(crate) fn matches(dag: &Value, receipt: &Value) -> bool {
    reconstruct(&receipt["plan"]).is_some_and(|m| m.wire() == dag)
}

fn group_active(group: &Value, expected: u64, offline: Option<&str>) -> Option<u64> {
    let active = group["active"].as_u64()?;
    if let Some(reason) = offline {
        return (group["shortfall"] == reason && active == 0 && group.get("paths").is_none())
            .then_some(0);
    }
    let paths = group["paths"].as_array()?;
    if group.get("shortfall").is_some() || paths.len() as u64 != expected {
        return None;
    }
    let mut count = 0;
    for (i, path) in paths.iter().enumerate() {
        if path["connection"].as_u64()? != i as u64 + 1 {
            return None;
        }
        match path.get("reason") {
            Some(Value::Null) if path["generation"].as_i64()? > 0 => count += 1,
            Some(Value::String(s)) if crate::Id::parse(s).is_ok() => (),
            _ => return None,
        }
    }
    (count == active).then_some(active)
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Observation {
    Waiting,
    Following,
    Recovery,
}

fn observation(info: &Value, active: u64) -> Option<Observation> {
    use Observation::*;
    let result = match info["state"].as_str()? {
        "wide" | "narrow"
            if active > 0
                && info["position"].as_i64()? >= 0
                && info["decision_count"].as_i64()? > 0
                && info["expires_us"].as_u64()? > 0
                && info["hold"].is_null() =>
        {
            Following
        }
        "source_conflict_market" | "source_session_changed" | "recovery_required" => Recovery,
        "inactive" if active == 0 => Waiting,
        "waiting_input" | "expired" if active > 0 => Waiting,
        "disconnected" | "restart" | "queue_overflow" | "permission_changed" => Waiting,
        _ => return None,
    };
    (info["observable"] == (result == Following)).then_some(result)
}

fn reception(
    groups: &[Value],
    per_group: u64,
    symbols: &serde_json::Map<String, Value>,
) -> Option<(u64, &'static str)> {
    let offline = match groups.first()?.get("shortfall") {
        None => None,
        Some(reason) => Some(match reason.as_str()? {
            "planned" => "planned",
            "resume_required" => "resume_required",
            "complete" => "complete",
            _ => return None,
        }),
    };
    let mut total = 0;
    let mut availability = Observation::Waiting;
    for group in groups {
        let active = group_active(group, per_group, offline)?;
        total += active;
        for name in group["symbols"].as_array()? {
            let info = symbols.get(name.as_str()?)?;
            availability = availability.max(observation(info, active)?);
        }
    }
    let state = match offline {
        Some("complete") => "complete",
        _ if availability == Observation::Recovery => "recovery_required",
        Some(reason) => reason,
        None if total == 0 => "connecting",
        None if availability == Observation::Following => "following",
        None => "waiting_input",
    };
    Some((total, state))
}

pub(crate) fn valid(receipt: &Value, progress: &Value) -> bool {
    let Some(market) = reconstruct(&receipt["plan"]) else {
        return false;
    };
    let groups = &market.plan()["groups"];
    let requested = &market.plan()["requested"];
    let per_group = &market.wire()["reception"]["connections"];
    let Some(live) = progress["groups"].as_array() else {
        return false;
    };
    let Some(names) = market.wire()["logical"]["source"]["symbols"].as_array() else {
        return false;
    };
    let Some(status) = progress["symbols"].as_object() else {
        return false;
    };
    if status.len() != names.len()
        || !groups.as_array().is_some_and(|gs| {
            gs.len() == live.len() && gs.iter().zip(live).all(|(group, g)| *group == g["symbols"])
        })
    {
        return false;
    }
    let Some((total, state)) = per_group.as_u64().and_then(|n| reception(live, n, status)) else {
        return false;
    };
    receipt["graph"] == market.graph()
        && receipt["artifact"].as_str().is_some_and(|s| !s.is_empty())
        && progress["trading"] == false
        && progress["new_exposure_allowed"] == false
        && progress["requested"] == *requested
        && progress["run"] == receipt["run"]
        && progress["graph"] == receipt["graph"]
        && progress["active"] == total
        && progress["state"] == state
        && progress["complete"] == (state == "complete")
}

fn symbol_valid(s: &str) -> bool {
    (1..=32).contains(&s.len())
        && s.bytes()
            .all(|b| b.is_ascii_uppercase() || b.is_ascii_digit())
}

fn seal(v: &Value) -> bool {
    v.as_str().is_some_and(|s| {
        s.len() == 64
            && s.bytes()
                .all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase())
    })
}

pub(crate) fn history_query(symbol: &str, limit: u16, cursor: Option<&Value>) -> Result<Value> {
    if !symbol_valid(symbol) || !(1..=256).contains(&limit) {
        return Err(Failure::invalid());
    }
    if let Some(c) = cursor {
        let valid = c["after"]
            .as_u64()
            .zip(c["through"].as_u64())
            .is_some_and(|(a, t)| 0 < a && a < t && t <= i64::MAX as u64);
        if !valid
            || !seal(&c["previous"])
            || !seal(&c["digest"])
            || c["symbol"] != symbol
            || c.as_object().is_none_or(|o| o.len() != 6)
            || c["run"]
                .as_str()
                .is_none_or(|s| crate::Id::parse(s).is_err())
        {
            return Err(Failure::at(
                "market",
                "invalid_checkpoint",
                "Continue with the cursor for this symbol and run.",
            ));
        }
    }
    Ok(json!({"symbol":symbol,"limit":limit,"cursor":cursor}))
}

fn page_matches(page: &Value, query: &Value, run: &Value, connections: u64) -> bool {
    let cursor = &query["cursor"];
    let after = cursor["after"].as_u64().unwrap_or(0);
    let (Some(through), Some(limit), Some(rows)) = (
        page["through"].as_u64(),
        query["limit"].as_u64(),
        page["rows"].as_array(),
    ) else {
        return false;
    };
    if through > i64::MAX as u64
        || through < after
        || page["symbol"] != query["symbol"]
        || page["after"] != after
        || !seal(&page["digest"])
        || !cursor.is_null()
            && (cursor["run"] != *run
                || cursor["through"] != through
                || cursor["digest"] != page["digest"])
    {
        return false;
    }
    let end = through.min(after + limit);
    if rows.len() as u64 != end - after
        || !rows.iter().enumerate().all(|(index, row)| {
            row["ordinal"] == after + index as u64 + 1
                && seal(&row["digest"])
                && event::valid(row, &query["symbol"], connections)
        })
    {
        return false;
    }
    if end == through {
        return page.get("next") == Some(&Value::Null)
            && rows.last().is_none_or(|v| v["digest"] == page["digest"]);
    }
    rows.last().is_some_and(|row| {
        page["next"]
            == json!({
                "symbol":query["symbol"],"run":run,"after":end,"previous":row["digest"],
                "through":through,"digest":page["digest"]
            })
    })
}

pub(crate) fn valid_trace(reply: &Value, query: Option<&Value>) -> bool {
    let progress = &reply["progress"];
    let info = &progress["trace"];
    let Some(status) = progress["symbols"].as_object() else {
        return false;
    };
    if info["plan_version"] != 1
        || info["policy_version"] != 1
        || info["access_version"] != reply["grant"]["version"]
        || info["observation"] != reply["receipt"]["plan"]["logical"]["observation"]
        || info["clock"] != "utc_us_monotonic_anchor"
        || info["send"] != "research_only"
    {
        return false;
    }
    match query {
        Some(q) => {
            q["symbol"].as_str().is_some_and(|s| status.contains_key(s))
                && reply["receipt"]["plan"]["reception"]["connections"]
                    .as_u64()
                    .is_some_and(|n| page_matches(&info["page"], q, &progress["run"], n))
        }
        None => info["symbols"]
            .as_object()
            .is_some_and(|v| v.len() == status.len() && status.keys().all(|s| v.contains_key(s))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_an_active_symbol_can_be_observed_under_its_own_policy() {
        let plan = Binance::book_ticker("BTCUSDT").latest(50, 1).unwrap();
        let receipt = json!({"plan":plan.plan(), "run":"r","graph":plan.graph(),"artifact":"a"});
        let mut status = json!({
            "run":"r","graph":plan.graph(),"requested":1,"active":0,"complete":false,
            "new_exposure_allowed":false, "trading":false,"state":"planned",
            "symbols":{"BTCUSDT":{"state":"inactive","observable":false}},
            "groups":[{"symbols":["BTCUSDT"],"active":0,"shortfall":"planned"}],
        });
        assert!(valid(&receipt, &status));
        status["state"] = json!("following");
        assert!(!valid(&receipt, &status));
        status["symbols"]["BTCUSDT"] = json!({"observable":true,"state":"wide",
            "decision_count":1,"position":41,"expires_us":150});
        assert!(!valid(&receipt, &status));
        status["active"] = json!(1);
        status["groups"][0] = json!({"symbols":["BTCUSDT"],"active":1,
            "paths":[{"connection":1,"generation":1,"reason":null}]});
        assert!(valid(&receipt, &status));
        status["symbols"]["BTCUSDT"]["observable"] = json!(false);
        assert!(!valid(&receipt, &status));
    }

    #[test]
    fn active_paths_are_scoped_to_their_own_group() {
        let groups = [
            json!({"symbols":["BTCUSDT"],"active":0,"paths":[{"connection":1,"generation":null,"reason":"connecting"}]}),
            json!({"symbols":["SOLUSDT"],"active":1,"paths":[{"connection":1,"generation":3,"reason":null}]}),
        ];
        let mut status = json!({"BTCUSDT":{"state":"inactive","observable":false},
            "SOLUSDT":{"state":"wide","observable":true,"position":41,"decision_count":1,"expires_us":150}});
        let read = |s: &Value| reception(&groups, 1, s.as_object().unwrap());
        assert_eq!(read(&status), Some((1, "following")));
        status["BTCUSDT"] = status["SOLUSDT"].clone();
        assert_eq!(read(&status), None);
        status["BTCUSDT"] = json!({"state":"source_conflict_market","observable":false});
        assert_eq!(read(&status), Some((1, "recovery_required")));
    }

    #[test]
    fn a_cursor_does_not_certify_an_ill_formed_event() {
        let query = history_query("BTCUSDT", 1, None).unwrap();
        let mut page = json!({
            "symbol":"BTCUSDT","after":0,"through":1,"digest":"c".repeat(64),"next":null,
            "rows":[{"ordinal":1,"kind":"apply","value":{},"digest":"c".repeat(64)}]
        });
        for (kind, body) in [
            ("apply", json!({})),
            ("pick", json!({"quote":{"s":"BTCUSDT"}})),
            (
                "hold",
                json!({"reason":"queue_overflow","from":49,"through":47}),
            ),
        ] {
            page["rows"][0]["kind"] = json!(kind);
            page["rows"][0]["value"] = body;
            assert!(!page_matches(&page, &query, &json!("r"), 1));
        }
    }

    #[test]
    fn replicas_are_not_logical_inputs() {
        let source = Binance::book_ticker(["SOLUSDT", "ETHUSDT", "BTCUSDT", "BTCUSDT"]);
        let single = source.clone().latest(50, 1).unwrap();
        let requested = source
            .connections(4)
            .unwrap()
            .shards(3)
            .unwrap()
            .latest(50, 1)
            .unwrap();
        assert_eq!(single.graph(), requested.graph());
        assert_eq!(
            single.graph(),
            "95f7b6efe8eada93dd0fd194dce400bdadd5199b60771cc9d5bb095a69d2b437"
        );
        assert_eq!(requested.plan()["requested"], 12);
        assert_eq!(
            requested.plan()["groups"],
            json!([["BTCUSDT"], ["ETHUSDT"], ["SOLUSDT"]])
        );
        assert_eq!(
            reconstruct(requested.plan()).unwrap().wire(),
            requested.wire()
        );
        let one = Binance::book_ticker("BTCUSDT");
        assert_eq!(
            one.clone().latest(50, 1).unwrap().wire(),
            one.clone()
                .connections(1)
                .unwrap()
                .latest(50, 1)
                .unwrap()
                .wire()
        );
        assert!(one.clone().connections(0).is_err());
        assert!(one.clone().connections(usize::MAX).is_err());
        assert!(one.clone().shards(2).is_err());
        assert!(one.latest(0, 1).is_err());
        assert!(Binance::book_ticker("BTCUSDT@depth").latest(1, 0).is_err());
    }
}
