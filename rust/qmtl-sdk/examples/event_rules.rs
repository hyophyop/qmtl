//! Read and edit an exported rule before choosing an evaluation or a paper run.
use qmtl::{
    AsyncSession, Expression, Failure, Id, Lots, Placement, Primitive, RangeTicksV2, Recording,
    Result, Session, Strategy, Ticks, bid, boolean, choose, closed_bar, fill, full, inventory,
    is_fill, lots, minutes, on, on_either, op, partial_bid, quote, state, ticks, timer, unchanged,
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

fn aligned_outputs() -> Result<Strategy> {
    let x = quote("X")?;
    let y = quote("Y")?;
    let seen = state("seen", false)?;
    let width = minutes("X")?.closed(1)?.range_ticks();
    let calm = width.clone().le(ticks(7));
    let joined = y.bid().ge(x.bid());
    on(&x)
        .aligned_inputs(&y)?
        .update(&seen, &x.bid().ge(ticks(4)))
        .update(&state("joined", false)?, &joined)
        .update(&state("calm", false)?, &calm)
        .observe("probe", &choose(seen.value(), y.bid(), ticks(-1)))
        .observe("basis", &(y.bid() - x.bid()))
        .observe("prior", &seen.value())
        .observe("width", &width)
        .observe("owned", &inventory("X")?)
        .choose(
            joined & (seen.value() & calm),
            full([bid("buy", x.bid(), lots(2))?]),
            full([]),
        )
}

fn bar_age(limit: Option<u64>) -> Result<Strategy> {
    let x = quote("X")?;
    let previous = state("previous", false)?;
    let bars = minutes("X")?;
    let closed = bars.closed(2)?;
    let width = match limit {
        None => closed.range_ticks(),
        Some(age) => {
            let width = closed.allow_previous(age)?.range_ticks();
            assert_eq!(
                width,
                op(
                    RangeTicksV2,
                    [("bars", bars)],
                    [("count", 2), ("max_age_ms", age)]
                )?
            );
            width
        }
    };
    let ok = width.le(ticks(8));
    on(&x).update(&previous, &ok).choose(
        previous.value() & ok,
        full([bid("buy", x.bid(), lots(1))?]),
        full([]),
    )
}

fn edit_state(strategy: &Strategy, action: &str) -> Result<Strategy> {
    let x = quote("X")?;
    let (prev, old) = strategy.update_for("previous")?;
    let prior = strategy.output_for("buy")?;
    if action == "restore" {
        return strategy
            .replace_update(&prev, old)?
            .with_output("buy", prior);
    }
    let armed = state("armed", false)?;
    let strict = old.clone() & (x.ask() - x.bid()).ge(ticks(3));
    if action == "replace_only" {
        return strategy.replace_update(&prev, strict);
    }
    let added = strategy.add_update(&armed, prev.value() & old)?;
    if action == "add_only" {
        return Ok(added);
    }
    added
        .replace_update(&prev, strict)?
        .with_output("buy", choose(armed.value(), prior, full([])))
}

fn amount_state() -> Result<Strategy> {
    let x = quote("X")?;
    let armed = state("armed", false)?;
    let last = state("last", Ticks(0))?;
    let held = state("held", Lots(0))?;
    let clip = state("clip", Lots(1))?;
    let confirmed = armed.value() & held.value().le(inventory("X")?);
    let desired = full([bid("buy", last.value(), clip.value())?]);
    let signal = (x.ask() - x.bid()).ge(ticks(5));
    on(&x)
        .events([fill("X")?, timer(100)?])
        .update(&armed, &choose(is_fill(), armed.value(), signal))
        .update(&last, &choose(is_fill(), last.value(), x.bid()))
        .update(&held, &inventory("X")?)
        .update(&clip, &lots(2))
        .update(&state("trail", Ticks(-1))?, &last.value())
        .choose(is_fill(), full([]), choose(confirmed, desired, full([])))?
        .reset_on_expiry(["last", "clip", "armed"])
}

fn reconnect_target(strategy: &Strategy, preserve: bool) -> Result<Strategy> {
    let (bar, prior) = strategy.closed_target()?;
    if preserve {
        return bar.target(prior);
    }
    bar.target(choose(bar.close().ge(ticks(10)), lots(3), prior))
}

fn reconnect_pair(strategy: &Strategy, ttl_ms: Option<u64>) -> Result<Strategy> {
    let (rule, previous) = strategy.either_change()?;
    let Some(ttl) = ttl_ms else {
        return rule.emit(previous);
    };
    let (x, y) = (rule.primary(), rule.peer());
    let offer = partial_bid("buy", x.bid(), lots(1))?;
    let changed = choose((x.ask() - y.ask()).ge(ticks(2)), offer, previous);
    on_either(x, y, ttl)?.emit(changed)
}

fn edit_amount(strategy: &Strategy) -> Result<Strategy> {
    let (trail, old) = strategy.update_as::<Ticks>("trail")?;
    strategy.replace_update(&trail, old + ticks(1))
}

fn reactions() -> Result<Strategy> {
    let x = quote("X")?;
    let armed = state("armed", false)?;
    let cold = state("cold", true)?;
    let filled = state("filled", false)?;
    let held = inventory("X")?.ge(lots(1));
    let signal = (x.ask() - x.bid()).ge(ticks(5));
    let on_trade = choose(
        held.clone(),
        full([]),
        full([bid("buy", ticks(1), lots(1))?]),
    );
    let on_quote = choose(
        armed.value(),
        full([bid("buy", x.bid(), lots(2))?]),
        full([]),
    );
    on(&x)
        .events([fill("X")?, timer(100)?])
        .update(&armed, &choose(is_fill(), armed.value(), signal))
        .update(&cold, &boolean(false))
        .update(&filled, &choose(is_fill(), held, filled.value()))
        .choose(is_fill(), on_trade, on_quote)?
        .reset_on_expiry(["cold", "armed"])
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

async fn submit_async(
    profile: &str,
    strategy: &Strategy,
    key: &str,
    review: bool,
) -> Result<Value> {
    let session = AsyncSession::connect(profile).await?;
    let world = session.world("paper")?;
    let draft = world.request(strategy, "day1")?.request_id(Id::parse(key)?);
    let request = if review {
        draft.campaign(Id::parse("joint")?, Id::parse("pair")?)
    } else {
        draft.evaluate()
    };
    let receipt = request.submit().await.map(|run| run.receipt().clone());
    session.close().await?;
    receipt
}

fn perform(profile: &str, action: &str, source: &str, tape: &str, key: &str) -> Result<Value> {
    if action == "aligned_outputs" {
        return Ok(aligned_outputs()?.wire());
    }
    if action == "bar_age" {
        return Ok(bar_age(Some(62_000))?.wire());
    }
    if action == "strict" {
        return Ok(bar_age(None)?.wire());
    }
    if action == "amount_state" {
        return Ok(amount_state()?.wire());
    }
    if action == "reactions" {
        return Ok(reactions()?.wire());
    }
    if action == "declare" {
        return Ok(json!({"A":goal()?.wire(),"M":pair()?.wire()}));
    }
    let strategy = Strategy::read(&fs::read(source).map_err(|_| Failure::invalid())?)?;
    match action {
        "markets" => {
            let (primary, peer) = strategy.markets();
            let changed = strategy.with_markets(tape, (key != "-").then_some(key))?;
            return Ok(json!({"primary":primary, "peer":peer, "changed":changed.wire()}));
        }
        "keep_target" | "cap_target" => {
            return Ok(reconnect_target(&strategy, action == "keep_target")?.wire());
        }
        "keep_pair" => return Ok(reconnect_pair(&strategy, None)?.wire()),
        "change_pair" => return Ok(reconnect_pair(&strategy, Some(51))?.wire()),
        "boundary_pair" => return Ok(reconnect_pair(&strategy, Some(50))?.wire()),
        "edit_amount" => return Ok(edit_amount(&strategy)?.wire()),
        "read" => return Ok(strategy.wire()),
        "explain" => return Ok(strategy.explain()),
        "check_async" | "check_review_async" => {
            return tokio::runtime::Builder::new_current_thread()
                .enable_all()
                .build()
                .map_err(|_| Failure::invalid())?
                .block_on(submit_async(
                    profile,
                    &strategy,
                    key,
                    action == "check_review_async",
                ));
        }
        "restore" | "add_only" | "replace_only" | "state_edit" => {
            return Ok(edit_state(&strategy, action)?.wire());
        }
        "one_bar" => return Ok(strategy.window(1)?.wire()),
        "keep_confirmation" => return Ok(strategy.reset_on_expiry(["cold"])?.wire()),
        "edit" => return Ok(edit(strategy)?.wire()),
        "stricter" => return Ok(stricter(strategy)?.wire()),
        _ => (),
    }
    let session = Session::connect(profile)?;
    let world = session.world("paper")?;
    let key = Id::parse(key)?;
    if matches!(action, "check" | "check_review") {
        let draft = world.request(&strategy, "day1")?.request_id(key);
        let request = if action == "check_review" {
            draft.campaign(Id::parse("joint")?, Id::parse("pair")?)
        } else {
            draft.evaluate()
        };
        return Ok(request.submit()?.receipt().clone());
    }
    let run = if action == "recover" {
        let earlier = world.lookup(&key)?;
        let next = earlier.resume()?;
        assert_eq!(earlier.receipt(), next.receipt());
        next
    } else {
        let data = Recording::read(&fs::read(tape).map_err(|_| Failure::invalid())?)?;
        let request = world.request(&strategy, &data)?.request_id(key);
        let submission = match action {
            "evaluate" | "evaluate_local" => request.evaluate(),
            "simulate" => request.simulate(),
            "review" => request.campaign(Id::parse("joint")?, Id::parse("pair")?),
            _ => return Err(Failure::invalid()),
        };
        let placement = if action == "evaluate_local" {
            Placement::Local
        } else {
            Placement::Worker
        };
        submission.placement(placement).submit()?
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
            let context = error.context.as_deref();
            let port = context.and_then(|v| v.get("port"));
            let mut report = json!({"error":error.error,"port":port});
            if matches!(
                action.as_str(),
                "check" | "check_async" | "check_review" | "check_review_async"
            ) {
                report["stage"] = json!(error.stage);
                report["consumer"] = json!(context.and_then(|v| v.get("consumer")));
            }
            report
        }
    };
    println!("{answer}");
    Ok(())
}
