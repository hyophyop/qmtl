//! Both SDKs can register a handler and recover the same typed declaration.
use qmtl::{
    Failure, Full, Handler, Missing, Observed, Result, Session, Strategy, Ticks, minutes, on,
    operation, quote, state, ticks,
};
use serde_json::{Value, json};
use std::env;

#[operation("lab.watch", version = 1)]
fn watch(previous: bool, eligible: Observed<bool>, price: Ticks) -> Result<(bool, Full)> {
    let Observed::Ready(ok) = eligible else {
        return Ok((false, Full::empty()));
    };
    let desired = if previous && ok {
        Full::bid("buy", price, 1)?
    } else {
        Full::empty()
    };
    Ok((ok, desired))
}

fn guarded(handler: Handler<Observed<bool>>) -> Result<Strategy> {
    let q = quote("X")?;
    let prev = state("previous", false)?;
    let width = minutes("X")?
        .closed(2)?
        .allow_previous(62_000)?
        .range_ticks();
    let ok = width.le(ticks(8));
    on(&q).handle(handler, &prev, (&ok, q.bid()), ["buy"])
}

fn use_handler(profile: &str, action: &str) -> Result<Value> {
    let session = Session::connect(profile)?;
    let w = session.world("paper")?;
    match action {
        "register" => w.register(watch),
        "read" => {
            let registry = w.registry()?;
            let handler = registry.observed_handler("lab.watch", 1)?;
            assert_eq!(handler, watch);
            assert!(registry.handler("lab.watch", 1).is_err());
            assert_eq!(
                handler.calculate(
                    true,
                    Observed::Missing(Missing::ClosedMinute(-60_000)),
                    Ticks(4)
                ),
                (false, Full::empty())
            );
            Ok(guarded(handler)?.explain())
        }
        _ => Err(Failure::invalid()),
    }
}

fn main() -> Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    let [profile, action] = args.as_slice() else {
        return Err(Failure::invalid());
    };
    let value = match use_handler(profile, action) {
        Ok(v) => v,
        Err(err) if err.error == "unsupported_capability" => {
            json!({"stage":err.stage,"error":err.error,"context":err.context})
        }
        Err(err) => return Err(err),
    };
    println!("{value}");
    Ok(())
}

#[test]
fn declared_handler_accepts_missing_but_keeps_the_required_price() -> Result<()> {
    let p = Ticks(4);
    assert_eq!(
        watch.calculate(true, Observed::Ready(true), p),
        (true, Full::bid("buy", p, 1)?)
    );
    assert_eq!(
        watch.calculate(true, Observed::Ready(false), p),
        (false, Full::empty())
    );
    for end in [i64::MIN, -60_000, 0, i64::MAX] {
        assert_eq!(
            watch.calculate(true, Observed::Missing(Missing::ClosedMinute(end)), p),
            (false, Full::empty())
        );
    }
    let program = guarded(watch)?;
    assert_eq!(Strategy::read(&program.export()?)?, program);
    assert_eq!(
        program.explain()["required_features"][3],
        json!(["operation-observed@1", "/decision/inputs/0"])
    );
    Ok(())
}
