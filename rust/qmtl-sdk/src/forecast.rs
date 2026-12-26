//! Fixed-interval research requests. The author can declare an observable
//! expression and a sizing policy. Only the runtime scores and grades it.

use crate::{Failure, Id, Run};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

type Result<T> = std::result::Result<T, Failure>;
const MAX: u64 = i64::MAX as u64;

fn require(valid: bool) -> Result<()> {
    if valid {
        Ok(())
    } else {
        Err(Failure::invalid())
    }
}

#[derive(Clone, Debug)]
pub struct Series {
    market: Id,
    name: Id,
    version: u64,
}

impl Series {
    pub fn new(market: &str, series: &str, version: u64) -> Result<Self> {
        require((1..=MAX).contains(&version))?;
        Ok(Self {
            market: Id::parse(market)?,
            name: Id::parse(series)?,
            version,
        })
    }
    fn request(&self, mut body: Value) -> Study {
        body["market"] = json!(self.market.as_str());
        body["series"] = json!(self.name.as_str());
        body["version"] = json!(self.version);
        body["ir"] = json!(1);
        Study(body)
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Quote {
    seq: u64,
    event_ms: u64,
    received_ms: u64,
    applied_ms: u64,
    bid: u64,
    ask: u64,
}

impl Quote {
    pub fn new(
        seq: u64,
        event_ms: u64,
        received_ms: u64,
        applied_ms: u64,
        bid: u64,
        ask: u64,
    ) -> Result<Self> {
        require(
            (1..=MAX).contains(&seq)
                && event_ms <= received_ms
                && received_ms <= applied_ms
                && applied_ms <= MAX
                && bid > 0
                && bid < ask
                && ask <= MAX,
        )?;
        Ok(Self {
            seq,
            event_ms,
            received_ms,
            applied_ms,
            bid,
            ask,
        })
    }

    fn row(&self) -> [u64; 6] {
        [
            self.seq,
            self.event_ms,
            self.received_ms,
            self.applied_ms,
            self.bid,
            self.ask,
        ]
    }
}

#[derive(Clone, Debug)]
pub struct Feature {
    depth: u8,
    expr: Value,
}

impl Feature {
    pub fn spread() -> Self {
        Self {
            depth: 1,
            expr: json!(["spread@1"]),
        }
    }
    pub fn ticks(ticks: u64) -> Result<Self> {
        require(ticks <= MAX)?;
        Ok(Self {
            depth: 1,
            expr: json!(["ticks@1", ticks]),
        })
    }
    fn wrap(depth: u8, expr: Value) -> Result<Self> {
        require(depth < 8)?;
        Ok(Self {
            depth: depth + 1,
            expr,
        })
    }
    pub fn maximum(self, right: Self) -> Result<Self> {
        Self::wrap(
            self.depth.max(right.depth),
            json!(["maximum@1", self.expr, right.expr]),
        )
    }
    pub fn stored(self) -> Result<Self> {
        Self::wrap(self.depth, json!(["stored@1", self.expr]))
    }
    pub fn integer(self) -> Result<Self> {
        Self::wrap(self.depth, json!(["integer@1", self.expr]))
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Limit {
    ticks: u64,
    expires_ms: u64,
}

impl Limit {
    pub fn new(ticks: u64, expires_ms: u64) -> Result<Self> {
        require((1..=MAX).contains(&ticks) && expires_ms <= MAX)?;
        Ok(Self { ticks, expires_ms })
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Size {
    down_to: u64,
    up_to: u64,
}

impl Size {
    pub fn new(down_to: u64, up_to: u64) -> Result<Self> {
        require(down_to <= up_to && up_to <= MAX)?;
        Ok(Self { down_to, up_to })
    }
}

#[derive(Clone, Debug)]
pub struct Policy {
    terms: Limit,
    thresholds: [u16; 3],
    size: Option<Size>,
}

impl Policy {
    pub fn new(
        flatten: u16,
        decrease: u16,
        increase: u16,
        terms: Limit,
        size: Option<Size>,
    ) -> Result<Self> {
        require(flatten < decrease && decrease < increase && increase <= 10000)?;
        Ok(Self {
            terms,
            thresholds: [flatten, decrease, increase],
            size,
        })
    }
    fn wire(&self) -> Value {
        let [flat, down, up] = self.thresholds;
        let mut p = json!({"rule":"threshold@1","flatten_bps":flat,"decrease_bps":down,"increase_bps":up,
            "order":{"kind":"limit","ticks":self.terms.ticks,"expires_ms":self.terms.expires_ms}});
        if let Some(size) = self.size {
            p["size"] = json!({"down_to":size.down_to, "up_to":size.up_to});
        }
        p
    }
}

#[derive(Clone, Copy, Debug)]
pub enum Side {
    Buy,
    Sell,
}
#[derive(Clone, Copy, Debug)]
pub enum Status {
    Live,
    Unknown,
}

#[derive(Clone, Debug)]
pub struct Standing {
    status: Status,
    side: Side,
    lots: u64,
    terms: Limit,
}

impl Standing {
    pub fn new(status: Status, side: Side, lots: u64, terms: Limit) -> Result<Self> {
        require((1..=MAX).contains(&lots))?;
        Ok(Self {
            status,
            side,
            lots,
            terms,
        })
    }

    fn wire(&self) -> Value {
        let side = match self.side {
            Side::Buy => "buy",
            Side::Sell => "sell",
        };
        let status = match self.status {
            Status::Live => "live",
            Status::Unknown => "unknown",
        };
        json!({"status":status,"side":side,"lots":self.lots,
               "ticks":self.terms.ticks,"expires_ms":self.terms.expires_ms})
    }
}

#[derive(Clone, Debug)]
pub struct Account {
    observed_ms: u64,
    lots: u64,
    position_fills: u64,
    order_fills: u64,
    standing: Option<Standing>,
}

impl Account {
    pub fn new(
        observed_ms: u64,
        lots: u64,
        position_fills: u64,
        order_fills: u64,
        standing: Option<Standing>,
    ) -> Result<Self> {
        require(
            [observed_ms, lots, position_fills, order_fills]
                .iter()
                .all(|v| *v <= MAX),
        )?;
        Ok(Self {
            observed_ms,
            lots,
            position_fills,
            order_fills,
            standing,
        })
    }
    fn wire(&self) -> Value {
        let mut orders = json!({"fills":self.order_fills});
        if let Some(standing) = &self.standing {
            orders["standing"] = standing.wire();
        }
        json!({"observed_ms":self.observed_ms, "orders":orders, "position":{"lots":self.lots,"fills":self.position_fills}})
    }
}

/// A model reference can only be extracted from a completed fit.
#[derive(Clone, Debug)]
pub struct Model(Value);

/// A prediction reference can only be extracted from a completed forecast.
#[derive(Clone, Debug)]
pub struct Prediction(Value);

fn reference(run: &Run, kind: &str) -> Result<Value> {
    let value = run.value();
    require(value["receipt"]["action"] == kind && value["progress"]["complete"] == true)?;
    Ok(value["progress"]["reference"].clone())
}

impl Model {
    pub fn from_run(run: &Run) -> Result<Self> {
        reference(run, "fit").map(Self)
    }
}

impl Prediction {
    pub fn from_run(run: &Run) -> Result<Self> {
        reference(run, "forecast").map(Self)
    }
}

#[derive(Clone, Debug)]
pub struct Study(Value);

impl Study {
    pub fn fit(
        source: &Series,
        quotes: &[Quote],
        completed_ms: u64,
        feature: Feature,
    ) -> Result<Self> {
        require(
            (2..=256).contains(&quotes.len())
                && completed_ms <= MAX
                && quotes.last().is_some_and(|q| q.applied_ms <= completed_ms)
                && quotes.windows(2).all(|pair| {
                    let (a, b) = (&pair[0], &pair[1]);
                    a.seq + 1 == b.seq
                        && a.event_ms + 50 == b.event_ms
                        && a.received_ms <= b.received_ms
                        && a.applied_ms <= b.applied_ms
                        && a.applied_ms < b.event_ms
                }),
        )?;
        let rows: Vec<_> = quotes.iter().map(Quote::row).collect();
        Ok(source.request(
            json!({"kind":"fit","quotes":rows,"completed_ms":completed_ms,
            "method":"bidRise@1","horizon_ms":50,"feature":feature.expr}),
        ))
    }
    pub fn forecast(
        source: &Series,
        model: &Model,
        quote: Quote,
        cut_ms: u64,
        policy: &Policy,
        account: &Account,
    ) -> Result<Self> {
        require(
            quote.applied_ms <= cut_ms
                && account.observed_ms <= cut_ms
                && cut_ms < quote.event_ms + 50
                && quote.event_ms + 50 <= MAX
                && cut_ms < policy.terms.expires_ms,
        )?;
        Ok(source.request(
            json!({"kind":"forecast","model":model.0,"quote":quote.row(),"cut_ms":cut_ms,
            "policy":policy.wire(),"account":account.wire()}),
        ))
    }
    pub fn grade(
        source: &Series,
        prediction: &Prediction,
        quote: Quote,
        cut_ms: u64,
    ) -> Result<Self> {
        require(quote.applied_ms <= cut_ms && cut_ms <= MAX)?;
        Ok(source.request(
            json!({"kind":"grade","prediction":prediction.0,"quote":quote.row(),"cut_ms":cut_ms}),
        ))
    }
    pub fn wire(&self) -> &Value {
        &self.0
    }
}

fn hex(value: &Value, length: usize) -> bool {
    value.as_str().is_some_and(|s| {
        s.len() == length
            && s.bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    })
}

pub(crate) fn digest(value: &Value) -> String {
    // Keep canonical order even if a downstream crate enables preserve_order.
    let mut ordered = value.clone();
    ordered.sort_all_objects();
    format!("{:x}", Sha256::digest(ordered.to_string().as_bytes()))
}

pub(crate) fn is_study(kind: &Value) -> bool {
    matches!(kind.as_str(), Some("fit" | "forecast" | "grade"))
}

pub(crate) fn valid(receipt: &Value, progress: &Value) -> bool {
    let plan = &receipt["plan"];
    if plan["kind"] != receipt["action"]
        || !hex(&receipt["run"], 32)
        || !hex(&receipt["artifact"], 64)
        || !hex(&plan["input"], 64)
        || receipt["graph"] != digest(plan)
        || progress["trading"] != false
        || !progress["orders"].as_array().is_some_and(Vec::is_empty)
    {
        return false;
    }
    if progress["complete"] == false {
        return progress.get("result").is_none()
            && progress.get("reference").is_none()
            && ["stage", "next"]
                .iter()
                .all(|k| progress[*k].as_str().is_some_and(|s| !s.is_empty()));
    }
    let r = &progress["reference"];
    if progress["state"] != "complete"
        || !progress["result"].is_object()
        || r.as_object().is_none_or(|o| o.len() != 2)
        || r["run"] != receipt["run"]
        || !hex(&r["digest"], 64)
    {
        return false;
    }
    if let Some(audit) = progress.get("trace") {
        let b = &audit["binding"];
        return ["plan", "project", "world", "run", "artifact"]
            .iter()
            .all(|k| b[*k] == receipt[*k])
            && b["subject"].as_str().is_some_and(|s| Id::parse(s).is_ok())
            && plan["input"] == digest(&audit["input"])
            && r["digest"] == digest(&json!({"binding":b,"result":progress["result"]}));
    }
    true
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn author_boundary_excludes_targets_and_invalid_clocks() {
        let source = Series::new("X", "demo", 1).unwrap();
        assert!(Series::new("other name", "demo", 1).is_err());
        assert!(Quote::new(1, 100, 103, 102, 1, 2).is_err());
        assert!(Quote::new(1, 100, 101, 102, 1, 1).is_err());
        let one = Quote::new(1, 100, 101, 102, 20, 21).unwrap();
        let two = Quote::new(2, 150, 151, 154, 21, 22).unwrap();
        let expired = Quote::new(1, 100, 101, 150, 20, 21).unwrap();
        assert!(Study::fit(&source, &[one], 200, Feature::spread()).is_err());
        assert!(Study::fit(&source, &[one, two], 153, Feature::spread()).is_err());
        assert!(Study::fit(&source, &[expired, two], 154, Feature::spread()).is_err());
        let expression = Feature::spread()
            .maximum(Feature::ticks(2).unwrap())
            .unwrap()
            .integer()
            .unwrap()
            .stored()
            .unwrap();
        let training = Study::fit(&source, &[one, two], 154, expression).unwrap();
        assert_eq!(
            training.wire()["feature"],
            json!([
                "stored@1",
                ["integer@1", ["maximum@1", ["spread@1"], ["ticks@1", 2]]]
            ])
        );
        let mut deep = Feature::spread();
        for _ in 1..8 {
            deep = deep.stored().unwrap();
        }
        assert!(deep.integer().is_err());
        assert!(Feature::ticks(MAX + 1).is_err());
        assert!(Size::new(2, 1).is_err());
        assert!(Limit::new(0, 640).is_err());
        let limit = Limit::new(102, 640).unwrap();
        assert!(Policy::new(100, 100, 101, limit, None).is_err());
        assert!(Standing::new(Status::Unknown, Side::Sell, 0, limit).is_err());
        assert!(Account::new(605, 3, MAX + 1, 5, None).is_err());
    }

    #[test]
    fn a_review_checks_the_original_input_and_reference() {
        let dag = json!({"kind":"fit", "ir":1, "series":"X"});
        let plan = json!({"kind":"fit", "input":digest(&dag)});
        let binding = json!({"project":"project","subject":"researcher","world":"research",
            "plan":plan,"run":"0".repeat(32),"artifact":"1".repeat(64)});
        let result = json!({"labels":[[1,150,152,1,true]]});
        let mut receipt = binding.clone();
        receipt["action"] = json!("fit");
        receipt["graph"] = json!(digest(&plan));
        let hash = digest(&json!({"binding":binding,"result":result}));
        let report = json!({"trading":false,"orders":[],"complete":true,"state":"complete",
            "reference":{"run":binding["run"],"digest":hash},"result":result,
            "trace":{"input":dag,"binding":binding}});
        assert!(valid(&receipt, &report));
        for (pointer, invalid) in [
            ("/trading", json!(true)),
            ("/orders", json!([{}])),
            ("/reference/run", json!("0")),
            ("/state", json!("history_ready")),
            ("/reference/digest", json!("2".repeat(64))),
            ("/trace/input/series", json!("Y")),
            ("/trace/binding/subject", json!("other")),
            ("/result/labels/0/4", json!(false)),
            ("/complete", json!(false)),
        ] {
            let mut altered = report.clone();
            *altered.pointer_mut(pointer).unwrap() = invalid;
            assert!(!valid(&receipt, &altered), "{pointer}");
        }
    }
}
