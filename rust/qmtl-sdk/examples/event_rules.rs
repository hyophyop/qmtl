//! Read and edit an exported rule before choosing an evaluation or a paper run.
use qmtl::{
    Expression, Failure, Id, Placement, Primitive, Recording, Result, Session, Strategy, choose,
    closed_bar, lots, on_either, partial_bid, quote, ticks, unchanged,
};
use serde_json::{Value, json};
use std::{env, fs};

fn goal() -> Result<Strategy> {
    let bar = closed_bar("X")?;
    let rule = bar.target(choose(bar.close().ge(ticks(9)), lots(8), lots(0)))?;
    assert_eq!(rule, Strategy::target("X", 9, 8)?.expand()?);
    Ok(rule)
}

fn pair() -> Result<Strategy> {
    let x = quote("X")?;
    let y = quote("Y")?;
    let gap = (x.ask() - x.bid()) - (y.ask() - y.bid());
    let rule = on_either(&x, &y, 100)?.choose(
        gap.ge(ticks(2)),
        partial_bid("buy", x.bid(), lots(1))?,
        unchanged(),
    )?;
    assert_eq!(rule, Strategy::cross("X", "Y", 2, 1, 100)?.expand()?);
    Ok(rule)
}

fn edit(strategy: Strategy) -> Result<Strategy> {
    if let Some(reg) = strategy.registration() {
        let Expression::Binary(Primitive::Subtract, edge, clamp) = reg.ticks() else {
            return Err(Failure::invalid());
        };
        let Expression::Binary(Primitive::Max, l, r) = clamp.as_ref() else {
            return Err(Failure::invalid());
        };
        let min = Expression::Binary(Primitive::Min, l.clone(), r.clone());
        let revised = Expression::Binary(Primitive::Subtract, edge.clone(), Box::new(min));
        return strategy.with_filter(revised);
    }
    let rule = strategy.expand()?;
    if rule == goal()? {
        return rule.with_target_fallback(lots(1));
    }
    if rule == pair()? {
        return rule.offset_bids(ticks(1));
    }
    Err(Failure::invalid())
}

fn stricter(strategy: Strategy) -> Result<Strategy> {
    let expanded = strategy.expand()?;
    if expanded == goal()? {
        return expanded.with_condition(closed_bar("X")?.close().ge(ticks(10)));
    }
    if expanded == pair()? {
        let x = quote("X")?;
        let y = quote("Y")?;
        let gap = (x.ask() - x.bid()) - (y.ask() - y.bid());
        return expanded.with_condition(gap.ge(ticks(3)));
    }
    Err(Failure::invalid())
}

fn perform(profile: &str, action: &str, source: &str, tape: &str, key: &str) -> Result<Value> {
    if action == "declare" {
        return Ok(json!({"A":goal()?.wire(),"M":pair()?.wire()}));
    }
    let strategy = Strategy::read(&fs::read(source).map_err(|_| Failure::invalid())?)?;
    match action {
        "read" => return Ok(strategy.wire()),
        "edit" => return Ok(edit(strategy)?.wire()),
        "stricter" => return Ok(stricter(strategy)?.wire()),
        _ => (),
    }
    let session = Session::connect(profile)?;
    let world = session.world("paper")?;
    let key = Id::parse(key)?;
    let run = if action == "recover" {
        let earlier = world.lookup(&key)?;
        let next = earlier.resume()?;
        assert_eq!(earlier.receipt(), next.receipt());
        next
    } else {
        let data = Recording::read(&fs::read(tape).map_err(|_| Failure::invalid())?)?;
        let request = world.request(&strategy, &data)?.request_id(key);
        let submission = match action {
            "evaluate" => request.evaluate(),
            "simulate" => request.simulate(),
            "review" => request.campaign(Id::parse("joint")?, Id::parse("pair")?),
            _ => return Err(Failure::invalid()),
        };
        submission.placement(Placement::Worker).submit()?
    };
    Ok(json!({"receipt":run.receipt(),"progress":run.result()?,"summary":run.summary()}))
}

fn main() -> Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    let [profile, action, source, tape, key] = args.as_slice() else {
        return Err(Failure::invalid());
    };
    let answer = match perform(profile, action, source, tape, key) {
        Ok(value) => value,
        Err(error) => {
            json!({"error":error.error,"port":error.context.as_ref().and_then(|v|v.get("port"))})
        }
    };
    println!("{answer}");
    Ok(())
}
