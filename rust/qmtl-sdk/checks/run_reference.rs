//! Exchange references through standard input without persisting them in argument lists.
use qmtl::{AsyncSession, Failure, Id, Result, Session, WorldRun};
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum Read {
    Lookup(String),
    Reopen(String),
    Resume(String),
}

fn requests() -> Result<Vec<Read>> {
    serde_json::from_reader(std::io::stdin()).map_err(|_| Failure::invalid())
}

fn report<S>(result: Result<WorldRun<'_, S>>) -> Value {
    match result {
        Ok(handle) => json!([handle.reference().to_string(), handle.summary()["stage"]]),
        Err(error) => json!(error.error),
    }
}

pub(super) fn sync(path: &str) -> Result<Value> {
    let session = Session::connect(path)?;
    let world = session.world("paper")?;
    let mut replies = Vec::new();
    for read in requests()? {
        let result = (|| match read {
            Read::Lookup(id) => world.lookup(&Id::parse(&id)?),
            Read::Reopen(text) => world.reopen(&text.parse()?),
            Read::Resume(text) => world.reopen(&text.parse()?)?.resume(),
        })();
        replies.push(report(result));
    }
    session.close()?;
    Ok(Value::Array(replies))
}

pub(super) async fn asynchronous(path: &str) -> Result<Value> {
    let session = AsyncSession::connect(path).await?;
    let world = session.world("paper")?;
    let mut replies = Vec::new();
    for read in requests()? {
        let result = async {
            match read {
                Read::Lookup(id) => world.lookup(&Id::parse(&id)?).await,
                Read::Reopen(text) => world.reopen(&text.parse()?).await,
                Read::Resume(text) => world.reopen(&text.parse()?).await?.resume().await,
            }
        }
        .await;
        replies.push(report(result));
    }
    session.close().await?;
    Ok(Value::Array(replies))
}
