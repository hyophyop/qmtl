//! Operate only as the author. A separate runtime operator owns approval.
use qmtl::{Failure, Id, Placement, Recording, Session, Strategy};
use serde_json::{Value, json};
use std::{env, fs};

fn perform(profile: &str, action: &str, data: &str, key: &str) -> Result<Value, Failure> {
    let strategy = Strategy::cross("X", "Y", 2, 1, 100)?;
    if action == "declare" {
        return Ok(strategy.wire());
    }
    let session = Session::connect(profile)?;
    if action == "ready" {
        return Ok(session.ready()?["campaign"].take());
    }
    let world = session.world("paper")?;
    let id = Id::parse(key)?;
    let run = match action {
        "lookup" => world.lookup(&id)?,
        "resume" => world.lookup(&id)?.resume()?,
        _ => {
            let tape = Recording::read(&fs::read(data).map_err(|_| Failure::invalid())?)?;
            let request = world.request(&strategy, &tape)?.request_id(id);
            let plan = match action {
                "simulate" => request.simulate().placement(Placement::Worker),
                "evaluate" => request.evaluate(),
                "explain" | "campaign" => request.campaign(Id::parse("joint")?, Id::parse("pair")?),
                _ => return Err(Failure::invalid()),
            };
            if action == "explain" {
                return Ok(plan.explain()?.details().clone());
            }
            plan.submit()?
        }
    };
    Ok(json!({"receipt":run.receipt(),"progress":run.result()?,"summary":run.summary()}))
}

fn main() -> Result<(), Failure> {
    let args: Vec<_> = env::args().skip(1).collect();
    let [profile, action, data, key] = args.as_slice() else {
        return Err(Failure::invalid());
    };
    let result = match perform(profile, action, data, key) {
        Ok(value) => value,
        Err(e) if e.error == "unsupported_capability" => {
            json!({"error":e.error,"context":e.context})
        }
        Err(e) => return Err(e),
    };
    println!("{result}");
    Ok(())
}
