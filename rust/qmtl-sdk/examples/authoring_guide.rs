//! Give a new destination directory to evaluate day1 and save the declarations.
use qmtl::{Handler, Observed, Registry, Result, Strategy};
use std::{env, fs, path::PathBuf};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = env::args_os().skip(1);
    let (Some(destination), None) = (args.next(), args.next()) else {
        return Err("usage: authoring_guide NEW_DIRECTORY".into());
    };
    let folder = PathBuf::from(destination);
    fs::create_dir(&folder)?;
    use qmtl::{Feed, Session};

    let project = folder.join("paper");
    let maker = Strategy::quotes("X", 5, 12, 2, 1, None)?;
    let session = Session::local(project, Feed::Guided)?;
    let world = session.world("paper")?;
    let run = world.submit(&maker, "day1")?;
    let completed = run.wait()?;
    let result = completed.summary();
    println!("{result}");

    let (plans, watch) = declarations(world.registry()?)?;
    world.register(watch)?;
    session.close()?;
    for (name, program) in plans {
        fs::write(folder.join(format!("{name}.json")), program.export()?)?;
    }
    Ok(())
}

type Plans = [(&'static str, Strategy); 15];

fn declarations(registry: Registry) -> Result<(Plans, Handler<Observed<bool>>)> {
    use qmtl::{bid, full, inventory, lots, minutes, on, quote, ticks};

    let q = quote("X")?;
    let width = minutes("X")?.closed(30)?.range_ticks();
    let ok = (q.ask() - q.bid()).ge(ticks(5))
        & width.le(ticks(12))
        & (inventory("X")? + lots(1)).le(lots(2));
    let maker30 = on(&q).choose(ok.clone(), full([bid("buy", q.bid(), lots(1))?]), full([]))?;

    use qmtl::state;

    let prev = state("previous", false)?;
    let confirmed = on(&q).update(&prev, &ok).choose(
        prev.value() & ok.clone(),
        full([bid("buy", q.bid(), lots(1))?]),
        full([]),
    )?;

    use qmtl::choose;

    let (prev, old) = confirmed.update_for("previous")?;
    let prior = confirmed.output_for("buy")?;
    let armed = state("armed", false)?;
    let edited = confirmed
        .add_update(&armed, prev.value() & old.clone())?
        .replace_update(&prev, old & (q.ask() - q.bid()).ge(ticks(3)))?
        .with_output("buy", choose(armed.value(), prior, full([])))?;

    use qmtl::{on_either, partial_bid};

    let target = Strategy::target("X", 7, 8)?.expand()?;
    let cross = Strategy::cross("X", "Y", 4, 1, 100)?.expand()?;
    let (bar, prior) = target.closed_target()?;
    let capped = bar.target(choose(bar.close().ge(ticks(10)), lots(3), prior))?;

    let (pair, previous) = cross.either_change()?;
    let (x, y) = (pair.primary(), pair.peer());
    let rule = on_either(x, y, 51)?;
    let offer = partial_bid("buy", x.bid(), lots(1))?;
    let revised = rule.emit(choose((x.ask() - y.ask()).ge(ticks(2)), offer, previous))?;

    let (primary, peer) = revised.markets();
    let peer = peer.ok_or_else(qmtl::Failure::invalid)?;
    let swapped = revised.with_markets(peer, Some(primary))?;
    let moved = confirmed.with_markets("Z", None)?;

    use qmtl::{Lots, Ticks};

    let x = quote("X")?;
    let last = state("last", Ticks(0))?;
    let clip = state("clip", Lots(1))?;
    let ready = last.value().ge(ticks(1));
    let prices = on(&x)
        .update(&last, &x.bid())
        .update(&clip, &lots(2))
        .choose(
            ready,
            full([bid("buy", last.value(), clip.value())?]),
            full([]),
        )?;
    let (slot, old) = prices.update_as::<Ticks>("last")?;
    let changed = prices.replace_update(&slot, old + ticks(1))?;

    use qmtl::{RangeTicksV1, SubtractTicksV1, op};

    let spread = op(SubtractTicksV1, [("rhs", q.bid()), ("lhs", q.ask())], [])?;
    let width = op(RangeTicksV1, [("bars", minutes("X")?)], [("count", 30)])?;
    let named = on(&q).choose(
        spread.ge(ticks(5)) & width.le(ticks(12)),
        full([bid("buy", q.bid(), lots(1))?]),
        full([]),
    )?;

    let (x, y) = (quote("X")?, quote("Y")?);
    let (x_spread, y_spread) = (x.ask() - x.bid(), y.ask() - y.bid());
    let half_edge = registry.unary::<Ticks, Ticks>("desk.half_edge", 1)?;
    let edge = half_edge.apply(x_spread - y_spread);
    let edge_rule = on(&x).aligned(&y)?.choose(
        edge.ge(ticks(0)),
        full([bid("buy", x.bid(), lots(1))?]),
        full([]),
    )?;

    use qmtl::{Full, operation};

    #[operation("desk.confirm_bid", version = 1)]
    fn confirm_bid(previous: bool, eligible: bool, price: Ticks) -> Result<(bool, Full)> {
        let desired = if previous && eligible {
            Full::bid("buy", price, 1)?
        } else {
            Full::empty()
        };
        Ok((eligible, desired))
    }

    let native = on(&q).handle(confirm_bid, &prev, (&ok, q.bid()), ["buy"])?;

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

    let observed = on(&q).handle(watch, &prev, (&ok, q.bid()), ["buy"])?;

    Ok((
        [
            ("window", maker30),
            ("confirmed", confirmed),
            ("armed", edited),
            ("target", target),
            ("capped", capped),
            ("cross", cross),
            ("revised", revised),
            ("swapped", swapped),
            ("moved", moved),
            ("prices", prices),
            ("changed", changed),
            ("named", named),
            ("edge", edge_rule),
            ("native", native),
            ("observed", observed),
        ],
        watch,
    ))
}
