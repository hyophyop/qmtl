//! The same B1 definition and one-command-per-line protocol as the Python author.
mod common;
use qmtl::{
    Backfill, Campaign, Execution, Failure, Feed, Id, Load, Placement, Recording, Recovery,
    Reference, Session,
};
use serde_json::{Value, json};
use std::{
    collections::BTreeMap,
    env, fs,
    io::{self, BufRead, Write},
    path::Path,
    time::{Instant, SystemTime, UNIX_EPOCH},
};

type Result<T> = std::result::Result<T, Failure>;

fn candidates(dir: &Path) -> Result<BTreeMap<&'static str, Campaign>> {
    let strategy = common::declarations()?
        .remove("B1")
        .ok_or_else(Failure::invalid)?;
    let bytes =
        |key: &str| fs::read(dir.join(format!("{key}.json"))).map_err(|_| Failure::invalid());
    let supplement = Backfill::read(&bytes("backfill")?)?;
    let create = |slot: &str, name: &str| {
        Campaign::new(
            strategy.clone(),
            Recording::read(&bytes(name)?)?,
            Id::parse("desk")?,
            Id::parse(slot)?,
            supplement.clone(),
        )
    };
    use Execution::{Paper, Replay};
    use Placement::{Local, Worker};
    Ok(BTreeMap::from([
        ("A", create("A", "A")?),
        ("warm", create("warm", "A")?),
        (
            "B",
            create("B", "B")?.configure(Worker, Paper, Load::default())?,
        ),
        (
            "C",
            create("C", "C")?.configure(Local, Replay, Load::default())?,
        ),
        (
            "limit",
            create("limit", "A")?.configure(
                Local,
                Paper,
                Load::new(50, 1, Recovery::Process, Some(5000))?,
            )?,
        ),
        (
            "host",
            create("host", "A")?.configure(
                Local,
                Paper,
                Load::new(50, 1, Recovery::Host, None)?,
            )?,
        ),
    ]))
}

fn wall() -> Result<u128> {
    Ok(SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(|_| Failure::invalid())?
        .as_nanos())
}

fn emit(value: Value) -> Result<()> {
    let mut out = io::stdout().lock();
    writeln!(out, "{value}")
        .and_then(|_| out.flush())
        .map_err(|_| Failure::invalid())
}

fn command(session: &Session, cases: &BTreeMap<&str, Campaign>, parts: &[&str]) -> Result<Value> {
    let [action, slot] = parts else {
        return Err(Failure::invalid());
    };
    let id = Id::parse(slot)?;
    let request = Reference::Request(&id);
    match *action {
        "submit" => {
            let candidate = cases.get(slot).ok_or_else(Failure::invalid)?;
            let start = Instant::now();
            let sent = wall()?;
            let mut result = session.submit_campaign(&id, candidate)?.into_value();
            result["sent_ns"] = json!(sent);
            result["roundtrip_us"] = json!(start.elapsed().as_micros());
            Ok(result)
        }
        "lookup" => Ok(session.lookup(request)?.into_value()),
        "trace" => Ok(session.trace(request)?.into_value()),
        "resume" => Ok(session.resume(request)?.into_value()),
        _ => Err(Failure::invalid()),
    }
}

fn main() -> Result<()> {
    let start = Instant::now();
    let authored = wall()?;
    let args = env::args().skip(1).collect::<Vec<_>>();
    let data = args.last().ok_or_else(Failure::invalid)?;
    let cases = candidates(Path::new(data))?;
    let built = start.elapsed().as_micros();
    let session = match args.as_slice() {
        [mode, project, control, _] if mode == "local" => {
            Session::local_configured(project, Feed::Guided, Some(control.into()))?
        }
        [mode, profile, _] if mode == "connect" => Session::connect(profile)?,
        _ => return Err(Failure::invalid()),
    };
    let ready = session.ready()?;
    emit(
        json!({"ready":ready["campaign"],"artifact":ready["artifact"],
              "authored_ns":authored,"built_us":built,"ready_us":start.elapsed().as_micros()}),
    )?;
    for line in io::stdin().lock().lines() {
        let line = line.map_err(|_| Failure::invalid())?;
        let parts = line.split_whitespace().collect::<Vec<_>>();
        if parts == ["close"] {
            break;
        }
        match command(&session, &cases, &parts) {
            Ok(value) => emit(value)?,
            Err(err) => {
                emit(json!({"ok":false,"stage":err.stage,"error":err.error,"next":err.next}))?
            }
        }
    }
    session.close()
}
