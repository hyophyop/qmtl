//! Binance Spot research declarations. No socket is opened by a builder.
use crate::{Failure, forecast::digest};
use serde_json::{Value, json};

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
        || !names
            .iter()
            .all(|name| name.as_str().is_some_and(|n| status.contains_key(n)))
    {
        return false;
    }
    let total = live.iter().try_fold(0u64, |sum, g| {
        let active = g["active"].as_u64()?;
        match g.get("paths") {
            None if active == 0 && g["shortfall"].as_str().is_some_and(|s| !s.is_empty()) => (),
            Some(Value::Array(paths)) if paths.len() as u64 == per_group.as_u64()? => {
                let mut count = 0;
                for (i, path) in paths.iter().enumerate() {
                    if path["connection"].as_u64()? != i as u64 + 1 {
                        return None;
                    }
                    match path.get("reason") {
                        Some(Value::Null) if path["generation"].as_u64()? > 0 => count += 1,
                        Some(Value::String(s)) if !s.is_empty() => (),
                        _ => return None,
                    }
                }
                if count != active {
                    return None;
                }
            }
            _ => return None,
        }
        (active <= per_group.as_u64()?).then_some(sum + active)
    });
    receipt["graph"] == market.graph()
        && receipt["artifact"].as_str().is_some_and(|s| !s.is_empty())
        && progress["trading"] == false
        && progress["new_exposure_allowed"] == false
        && progress["requested"] == *requested
        && progress["run"] == receipt["run"]
        && progress["graph"] == receipt["graph"]
        && groups.as_array().is_some_and(|gs| {
            gs.len() == live.len() && gs.iter().zip(live).all(|(group, g)| *group == g["symbols"])
        })
        && total.is_some()
        && total == progress["active"].as_u64()
        && progress["complete"].as_bool() == Some(progress["state"] == "complete")
        && (progress["complete"] != true || total == Some(0))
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

fn page_matches(page: &Value, query: &Value, run: &Value) -> bool {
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
                && row["value"].is_object()
                && match row["kind"].as_str() {
                    Some("pick") => row["value"]["quote"]["s"] == query["symbol"],
                    Some("apply" | "hold") => true,
                    _ => false,
                }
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

pub(crate) fn valid_trace(progress: &Value, query: Option<&Value>) -> bool {
    let info = &progress["trace"];
    let Some(status) = progress["symbols"].as_object() else {
        return false;
    };
    if info["plan_version"] != 1 || info["send"] != "research_only" {
        return false;
    }
    match query {
        Some(q) => {
            q["symbol"].as_str().is_some_and(|s| status.contains_key(s))
                && page_matches(&info["page"], q, &progress["run"])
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
