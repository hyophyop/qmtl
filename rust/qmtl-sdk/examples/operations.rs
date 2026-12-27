//! Exchange a typed calculation and handler with Python or replay the built-in recipes.
use qmtl::{
    Full, Handler, Id, Placement, Recording, Registry, Result, Session, Strategy, SubtractTicksV1,
    Ticks, Unary, bid, full, inventory, lots, minutes, on, op, operation, quote, state, ticks,
};
use serde_json::json;
use std::{env, fs, path::Path};

#[operation("desk.half_edge", version = 1)]
fn half_edge(delta: Ticks) -> Result<Ticks> {
    Ok(Ticks(delta.0.div_euclid(2)))
}

#[operation("lab.third", version = 1)]
fn third(delta: Ticks) -> Result<Ticks> {
    Ok(Ticks(delta.0.div_euclid(3)))
}

#[operation("desk.confirm_bid", version = 1)]
fn confirm_bid(previous: bool, eligible: bool, price: Ticks) -> Result<(bool, Full)> {
    let desired = if previous && eligible {
        Full::bid("buy", price, 1)?
    } else {
        Full::empty()
    };
    Ok((eligible, desired))
}

#[operation("lab.confirm", version = 1)]
fn two(prev: bool, ok: bool, px: Ticks) -> Result<(bool, Full)> {
    let order = if prev && ok {
        Full::bid("buy", px, 2)?
    } else {
        Full::empty()
    };
    Ok((ok, order))
}

fn repeated() -> Result<Strategy> {
    let x = quote("X")?;
    let prev = state("previous", false)?;
    let edge = op(&half_edge, [("delta", (x.ask() - x.bid()) + ticks(1))], [])?;
    let ok = edge.ge(ticks(3));
    on(&x).update(&prev, &ok).choose(
        prev.value() & ok,
        full([bid("buy", x.bid(), lots(1))?]),
        full([]),
    )
}

fn handler(f: Handler) -> Result<Strategy> {
    let q = quote("X")?;
    let width = minutes("X")?.closed(30)?.range_ticks();
    let ok = (q.ask() - q.bid()).ge(ticks(5))
        & width.le(ticks(12))
        & (inventory("X")? + lots(1)).le(lots(2));
    let prev = state("previous", false)?;
    on(&q).handle(f, &prev, (&ok, q.bid()), ["buy"])
}
fn pair(f: Unary<Ticks, Ticks>) -> Result<Strategy> {
    let x = quote("X")?;
    let y = quote("Y")?;
    let delta = op(
        SubtractTicksV1,
        [("rhs", y.ask() - y.bid()), ("lhs", x.ask() - x.bid())],
        [],
    )?;
    let edge = op(&f, [("delta", delta)], [])?;
    on(&x).aligned(&y)?.choose(
        edge.ge(ticks(0)),
        full([bid("buy", x.bid(), lots(1))?]),
        full([]),
    )
}
fn rules() -> Result<[Strategy; 4]> {
    Ok([
        pair(half_edge)?,
        handler(confirm_bid)?,
        pair(third)?,
        handler(two)?,
    ])
}
fn imported(registry: Registry) -> Result<[Strategy; 4]> {
    Ok([
        pair(registry.unary::<Ticks, Ticks>("desk.half_edge", 1)?)?,
        handler(registry.handler("desk.confirm_bid", 1)?)?,
        pair(registry.unary::<Ticks, Ticks>("lab.third", 1)?)?,
        handler(registry.handler("lab.confirm", 1)?)?,
    ])
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let [profile, action, directory, key]: [String; 4] = env::args()
        .skip(1)
        .collect::<Vec<_>>()
        .try_into()
        .map_err(|_| "expected profile, action, directory and key")?;
    let root = Path::new(&directory);
    if action == "sharing" {
        println!("{}", repeated()?.share_calls()?.wire());
        return Ok(());
    }
    if action == "separate" {
        let program = Strategy::read(&fs::read(root.join("shared"))?)?;
        println!("{}", program.separate_calls()?.wire());
        return Ok(());
    }
    let names = ["half", "one", "third", "two"];
    if action == "vectors" {
        let xs: Vec<i64> = serde_json::from_slice(&fs::read(root.join("arguments"))?)?;
        let results = |f: Unary<Ticks, Ticks>| {
            xs.iter()
                .map(|x| f.calculate(Ticks(*x)).0)
                .collect::<Vec<_>>()
        };
        println!(
            "{}",
            json!({"half":results(half_edge),"third":results(third)})
        );
        return Ok(());
    }
    if action == "write" {
        for (name, rule) in names.iter().zip(rules()?) {
            let bytes = rule.export()?;
            assert_eq!(Strategy::read(&bytes)?, rule);
            fs::write(root.join(name), bytes)?;
        }
        println!("{}", json!({"saved":4}));
        return Ok(());
    }
    let s = Session::connect(profile)?;
    let w = s.world("paper")?;
    if action == "resume" {
        let run = w.lookup(&Id::parse(&key)?)?.resume()?;
        println!(
            "{}",
            json!({"run":run.run().as_str(),"result":run.result()?})
        );
        return Ok(());
    }
    if action == "pause" {
        let run = w
            .request(&handler(two)?, "day1")?
            .simulate()
            .request_id(Id::parse(&key)?)
            .submit()?;
        println!(
            "{}",
            json!({"run":run.run().as_str(),"result":run.result()?})
        );
        return Ok(());
    }
    if action == "register" {
        let builds = [w.register(third)?, w.register(two)?];
        println!("{}", json!({"builds":builds}));
        return Ok(());
    }
    let entries = imported(w.registry()?)?;
    assert_eq!(entries, rules()?);
    let books = Recording::read(&fs::read(root.join("books"))?)?;
    let mut results = vec![];
    for (i, (name, rule)) in names.iter().zip(entries).enumerate() {
        let program = Strategy::read(&fs::read(root.join(name))?)?;
        assert_eq!(program, rule);
        let request = if i % 2 == 0 {
            w.request(&program, &books)?
        } else {
            w.request(&program, "day1")?
        };
        let run = request
            .simulate()
            .placement(Placement::Worker)
            .request_id(Id::parse(&format!("{key}{i}"))?)
            .submit()?;
        results.push(json!({"graph":run.receipt()["graph"],"result":run.result()?}));
    }
    println!("{}", json!({"results":results}));
    Ok(())
}
