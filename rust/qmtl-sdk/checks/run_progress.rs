//! Read scripted progress through installed run references without an operator credential.
use qmtl::{AsyncSession, Failure, Result, RunReference, Session, Stage, WorldRun};
use serde_json::{Value, json};
use std::time::Duration;

fn cases() -> Result<Vec<(RunReference, usize)>> {
    let sets: Vec<(String, usize)> =
        serde_json::from_reader(std::io::stdin()).map_err(|_| Failure::invalid())?;
    sets.into_iter().map(|(s, n)| Ok((s.parse()?, n))).collect()
}

fn report<S>(result: Result<WorldRun<'_, S>>) -> Value {
    match result {
        Ok(observed) => {
            let data = observed.summary();
            json!([
                observed.run().as_str(),
                data["state"],
                data["stage"],
                data["complete"]
            ])
        }
        Err(error) => json!(error.error),
    }
}

pub(super) fn sync(path: &str) -> Result<Value> {
    let session = Session::connect(path)?;
    let world = session.world("paper")?;
    let mut reads = Vec::new();
    for (reference, count) in cases()? {
        reads.push(report(world.reopen(&reference)));
        let original = world.reopen(&reference)?;
        for _ in 0..count {
            reads.push(report(
                original.wait_until(Some(Stage::Accepted), Duration::ZERO),
            ));
        }
        reads.push(report(
            original.wait_until(Some(Stage::Reconciled), Duration::ZERO),
        ));
        reads.push(report(
            original.wait_until(Some(Stage::Accepted), Duration::ZERO),
        ));
    }
    session.close()?;
    Ok(Value::Array(reads))
}

pub(super) async fn asynchronous(path: &str) -> Result<Value> {
    let session = AsyncSession::connect(path).await?;
    let world = session.world("paper")?;
    let mut reads = Vec::new();
    for (reference, count) in cases()? {
        reads.push(report(world.reopen(&reference).await));
        let original = world.reopen(&reference).await?;
        for _ in 0..count {
            reads.push(report(
                original
                    .wait_until(Some(Stage::Accepted), Duration::ZERO)
                    .await,
            ));
        }
        reads.push(report(
            original
                .wait_until(Some(Stage::Reconciled), Duration::ZERO)
                .await,
        ));
        reads.push(report(
            original
                .wait_until(Some(Stage::Accepted), Duration::ZERO)
                .await,
        ));
    }
    session.close().await?;
    Ok(Value::Array(reads))
}
