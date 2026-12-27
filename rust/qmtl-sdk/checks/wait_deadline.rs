//! Exercise both installed clients while the peer withholds one lookup until another.
use qmtl::{AsyncSession, Failure, Result, RunReference, Session, Stage, WorldRun};
use serde_json::{Value, json};
use std::time::{Duration, Instant};

const LIMIT: Duration = Duration::from_millis(750);
const NORMAL: Duration = Duration::from_secs(10);

fn references() -> Result<[RunReference; 2]> {
    let [a, b]: [String; 2] =
        serde_json::from_reader(std::io::stdin()).map_err(|_| Failure::invalid())?;
    Ok([a.parse()?, b.parse()?])
}

fn outcome<S>(result: Result<WorldRun<'_, S>>) -> Value {
    match result {
        Ok(run) => json!([run.run().as_str(), run.summary()["stage"]]),
        Err(error) if error.error == "timeout" => json!([error.error, error.stage, error.context]),
        Err(error) => json!(error.error),
    }
}

pub(super) fn sync(path: &str) -> Result<Value> {
    let [a, b] = references()?;
    let session = Session::connect(path)?;
    let world = session.world("paper")?;
    let run = world.reopen(&a)?;
    let other = world.reopen(&b)?;
    let mut reads = vec![
        outcome(run.wait_until(None, Duration::ZERO)),
        outcome(run.wait_until(Some(Stage::Accepted), Duration::ZERO)),
        outcome(run.wait_until(None, NORMAL)),
    ];
    let started = Instant::now();
    reads.push(outcome(run.wait_until(None, LIMIT)));
    let elapsed = started.elapsed().as_nanos();
    reads.push(outcome(other.wait_until(None, Duration::ZERO)));
    reads.push(outcome(run.wait_until(None, NORMAL)));
    session.close()?;
    Ok(json!({"reads":reads, "slow_ns":elapsed}))
}

pub(super) async fn asynchronous(path: &str) -> Result<Value> {
    let [a, b] = references()?;
    let session = AsyncSession::connect(path).await?;
    let world = session.world("paper")?;
    let run = world.reopen(&a).await?;
    let other = world.reopen(&b).await?;
    let mut reads = vec![
        outcome(run.wait_until(None, Duration::ZERO).await),
        outcome(run.wait_until(Some(Stage::Accepted), Duration::ZERO).await),
        outcome(run.wait_until(None, NORMAL).await),
    ];
    let started = Instant::now();
    reads.push(outcome(run.wait_until(None, LIMIT).await));
    let elapsed = started.elapsed().as_nanos();
    reads.push(outcome(other.wait_until(None, Duration::ZERO).await));
    reads.push(outcome(run.wait_until(None, NORMAL).await));
    if tokio::time::timeout(LIMIT, run.wait_until(None, NORMAL))
        .await
        .is_ok()
    {
        return Err(Failure::invalid());
    }
    reads.push(outcome(other.wait_until(None, Duration::ZERO).await));
    reads.push(outcome(run.wait_until(None, Duration::ZERO).await));
    session.close().await?;
    Ok(json!({"reads":reads, "slow_ns":elapsed}))
}
