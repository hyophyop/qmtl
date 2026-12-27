//! Build the same rules without a session, exchange with Python, then inspect a run.
#[path = "composition/named.rs"]
mod binding;
use binding::named;
use qmtl::{
    Failure, Id, Placement, Session, Strategy, bid, full, inventory, lots, minutes, on, quote,
    state, ticks,
};
use serde_json::json;
use std::{env, fs, path::Path};

fn rules() -> Result<[Strategy; 3], Failure> {
    let q = quote("X")?;
    let width = minutes("X")?.closed(30)?.range_ticks();
    let ok = (q.ask() - q.bid()).ge(ticks(5))
        & width.le(ticks(12))
        & (inventory("X")? + lots(1)).le(lots(2));
    let wanted = full([bid("buy", q.bid(), lots(1))?]);
    let maker30 = on(&q).choose(ok.clone(), wanted.clone(), full([]))?;
    let prev = state("previous", false)?;
    let confirmed = on(&q)
        .update(&prev, &ok)
        .choose(prev.value() & ok, wanted, full([]))?;
    let maker = Strategy::quotes("X", 5, 12, 2, 1, None)?;
    assert_eq!(maker.window(30)?, maker30);
    assert_eq!(maker.expand()?, maker30.window(60)?);
    let bound = named(30, false)?;
    assert_eq!(bound, maker30);
    Ok([maker, bound, confirmed])
}
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let [profile, action, directory, key]: [String; 4] = env::args()
        .skip(1)
        .collect::<Vec<_>>()
        .try_into()
        .map_err(|_| "expected profile, action, directory and key")?;
    let root = Path::new(&directory);
    let names = ["maker", "maker30", "confirmed"];
    if action == "write" {
        for (name, program) in names.into_iter().zip(rules()?) {
            fs::write(root.join(name), program.export()?)?;
        }
        println!("{}", json!({"saved":3}));
        return Ok(());
    }
    let load = |name: &str| -> Result<_, Box<dyn std::error::Error>> {
        Ok(Strategy::read(&fs::read(root.join(name))?)?)
    };
    let imported = [load(names[0])?, load(names[1])?, load(names[2])?];
    assert_eq!(imported, rules()?);
    let [maker, short, confirmed] = imported;
    let session = Session::connect(profile)?;
    let world = session.world("paper")?;
    let key = Id::parse(&key)?;
    let run = match action.as_str() {
        "named" => {
            let retry = |p: &Strategy| world.request(p, "day1")?.request_id(key.clone()).submit();
            let run = retry(&short)?;
            assert_eq!(run.receipt(), retry(&named(30, false)?)?.receipt());
            for changed in [named(60, false)?, named(30, true)?] {
                let conflict = retry(&changed)
                    .err()
                    .expect("changed graph reused the request");
                assert_eq!(conflict.error, "request_conflict");
            }
            assert_eq!(world.lookup(&key)?.receipt(), run.receipt());
            let gap = world.submit(&short, "gap")?.result()?;
            let intents = |v: &serde_json::Value| {
                v["rows"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .map(|row| row["intent"].clone())
                    .collect::<Vec<_>>()
            };
            println!(
                "{}",
                json!({
                    "receipt":run.receipt(), "signals":intents(&run.result()?), "gap":intents(&gap),
                    "hypothetical":gap["hypothetical"]
                })
            );
            return Ok(());
        }
        "pause" => world
            .request(&confirmed, "day1")?
            .simulate()
            .placement(Placement::Worker)
            .request_id(key)
            .submit()?,
        "recover" => {
            let earlier = world.lookup(&key)?;
            let run = earlier.resume()?;
            assert_eq!(run.receipt(), earlier.receipt());
            run
        }
        "evaluate" => {
            let long = world
                .request(&maker, "day1")?
                .request_id(key.clone())
                .submit()?;
            let expanded = world
                .request(&short.window(60)?, "day1")?
                .request_id(key)
                .submit()?;
            assert_eq!(long.receipt(), expanded.receipt());
            assert_eq!(long.summary()["width_ticks"], 13);
            assert_eq!(world.submit(&short, "day1")?.summary()["width_ticks"], 12);
            world.submit(&confirmed, "day1")?
        }
        _ => return Err(Failure::invalid().into()),
    };
    println!(
        "{}",
        json!({"key":run.request_id().as_str(),"run":run.run().as_str(),"graph":run.receipt()["graph"],"result":run.result()?})
    );
    Ok(())
}
