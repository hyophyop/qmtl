//! Register the same names after the Python checks and read them across SDKs.
use qmtl::{Missing, Session, operation};
use serde_json::{Value, json};
use std::result::Result::Ok;

mod units {
    pub use qmtl::Ticks;
}
use units::Ticks;
type Result<T> = qmtl::Result<T>;
type Full = qmtl::Full;
type Observed<T> = qmtl::Observed<T>;

#[operation("desk.half_edge", version = 1)]
fn half(x: Ticks) -> Result<Ticks> {
    Ok(Ticks(x.0.div_euclid(2)))
}

#[operation("desk.confirm_bid", version = 1)]
fn confirm(previous: bool, eligible: bool, price: Ticks) -> Result<(bool, Full)> {
    let desired = if previous && eligible {
        Full::bid("buy", price, 1)?
    } else {
        Full::empty()
    };
    Ok((eligible, desired))
}

#[operation("lab.watch", version = 1)]
fn watch(previous: bool, input: Observed<bool>, price: Ticks) -> Result<(bool, Full)> {
    let Observed::Ready(ok) = input else {
        return Ok((false, Full::empty()));
    };
    let desired = if previous && ok {
        Full::bid("buy", price, 1)?
    } else {
        Full::empty()
    };
    Ok((ok, desired))
}

fn outcome((next, wanted): (bool, Full)) -> Value {
    if wanted == Full::empty() {
        json!([next, ["empty"]])
    } else {
        assert_eq!(wanted, Full::bid("buy", Ticks(4), 1).unwrap());
        json!([next, ["bid", "buy", 4, 1]])
    }
}

pub fn verify(path: &str) -> Result<Value> {
    let session = Session::connect(path)?;
    let world = session.world("paper")?;
    let catalog = world.registry()?;
    assert_eq!(catalog.unary("desk.half_edge", 1)?, half);
    assert_eq!(catalog.handler("desk.confirm_bid", 1)?, confirm);
    assert_eq!(catalog.observed_handler("lab.watch", 1)?, watch);
    let bindings = [
        world.register(half)?,
        world.register(confirm)?,
        world.register(watch)?,
    ];
    assert!(world.requests()?.is_empty());
    session.close()?;
    let values = [i64::MIN, -3, -1, 0, 1, 3, i64::MAX].map(|x| half.calculate(Ticks(x)).0);
    let mut required = Vec::new();
    let mut optional = Vec::new();
    for prev in [false, true] {
        for current in [false, true] {
            required.push(outcome(confirm.calculate(prev, current, Ticks(4))));
            optional.push(outcome(watch.calculate(
                prev,
                Observed::Ready(current),
                Ticks(4),
            )));
        }
        let missing = Observed::Missing(Missing::ClosedMinute(-60_000));
        optional.push(outcome(watch.calculate(prev, missing, Ticks(4))));
    }
    Ok(json!({"bindings":bindings,"results":[values, required, optional]}))
}
