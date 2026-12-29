//! Exercise repeated comparisons with the same two installed run handles.
use qmtl::{AsyncSession, Failure, Result, RunReference, Session};
use serde_json::{Value, json};

type Batch = (RunReference, RunReference, usize);

fn batches() -> Result<Vec<Batch>> {
    let input: Vec<(String, String, usize)> =
        serde_json::from_reader(std::io::stdin()).map_err(|_| Failure::invalid())?;
    input
        .into_iter()
        .map(|(a, b, count)| Ok((a.parse()?, b.parse()?, count)))
        .collect()
}

fn observed(result: Result<Value>) -> Value {
    result.unwrap_or_else(|error| json!(error.error))
}

pub(super) fn sync(path: &str) -> Result<Value> {
    let session = Session::connect(path)?;
    let world = session.world("paper")?;
    let mut replies = Vec::new();
    for (a, b, count) in batches()? {
        let left = world.reopen(&a)?;
        let right = world.reopen(&b)?;
        for _ in 0..count {
            replies.push(observed(left.compare(&right)));
            replies.push(observed(right.compare(&left)));
        }
    }
    session.close()?;
    Ok(Value::Array(replies))
}

pub(super) async fn asynchronous(path: &str) -> Result<Value> {
    let session = AsyncSession::connect(path).await?;
    let world = session.world("paper")?;
    let mut replies = Vec::new();
    for (a, b, count) in batches()? {
        let left = world.reopen(&a).await?;
        let right = world.reopen(&b).await?;
        for _ in 0..count {
            replies.push(observed(left.compare(&right).await));
            replies.push(observed(right.compare(&left).await));
        }
    }
    session.close().await?;
    Ok(Value::Array(replies))
}
