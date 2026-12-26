//! Use declare or (local PROJECT | connect PROFILE) INPUT.json NAME ID.
mod common;
use common::declarations;
use qmtl::{Failure, Feed, Id, Placement, Recording, Reference, Session, Trial, TrialKind};
use serde_json::{Value, json};
use std::{collections::BTreeMap, env, fs, time::Instant};

fn execute(args: &[String]) -> Result<Value, Failure> {
    let start = Instant::now();
    let strategies = declarations()?;
    if args == ["declare"] {
        return Ok(json!(
            strategies
                .into_iter()
                .map(|(k, v)| (k, v.wire()))
                .collect::<BTreeMap<_, _>>()
        ));
    }
    let [mode, path, filename, name, id] = args else {
        return Err(Failure::invalid());
    };
    let strategy = strategies.get(name.as_str()).ok_or_else(Failure::invalid)?;
    let recording = Recording::read(&fs::read(filename).map_err(|_| Failure::invalid())?)?;
    let trial = |kind, placement| Trial::new(strategy.clone(), recording.clone(), kind, placement);
    let built = start.elapsed().as_micros();
    let session = match mode.as_str() {
        "local" => Session::local(path, Feed::Guided)?,
        "connect" => Session::connect(path)?,
        _ => return Err(Failure::invalid()),
    };
    let ready = start.elapsed().as_micros();
    let evaluation = session.run_strategy(
        &Id::parse(&format!("{id}-eval"))?,
        &trial(TrialKind::Evaluate, Placement::Local),
    )?;
    let evaluated = start.elapsed().as_micros();
    let request = Id::parse(id)?;
    let local = session.run_strategy(&request, &trial(TrialKind::Simulate, Placement::Local))?;
    let simulated = start.elapsed().as_micros();
    let worker = session.run_strategy(
        &Id::parse(&format!("{id}-worker"))?,
        &trial(TrialKind::Simulate, Placement::Worker),
    )?;
    let resumed = session.resume(Reference::Request(&request))?;
    let stopped = session.withdraw(&Id::parse(&format!("{id}-stop"))?, &local.run)?;
    let after = session.lookup(Reference::Request(&request))?;
    session.close()?;
    Ok(
        json!({"definition":strategy.wire(),"evaluation":evaluation.value(),"local":local.value(),
        "worker":worker.value(),"resumed":resumed.value(),"withdrawal":stopped.value(),"after":after.value(),
        "elapsed_us":[built,ready,evaluated,simulated]}),
    )
}

fn main() -> Result<(), Failure> {
    println!("{}", execute(&env::args().skip(1).collect::<Vec<_>>())?);
    Ok(())
}
