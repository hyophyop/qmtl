//! Read a paper request's summary or compare the available observations of two requests.
use qmtl::{AsyncSession, Failure, Id, Result, Session};
use serde_json::{Value, json};

fn compare(profile: &str, left: &Id, right: Option<&Id>) -> Result<Value> {
    let session = Session::connect(profile)?;
    let world = session.world("paper")?;
    let a = world.lookup(left)?;
    let report = match right {
        Some(b) => a.compare(&world.lookup(b)?)?,
        None => a.summary().clone(),
    };
    session.close()?;
    Ok(report)
}

async fn compare_async(profile: &str, left: &Id, right: Option<&Id>) -> Result<Value> {
    let session = AsyncSession::connect(profile).await?;
    let world = session.world("paper")?;
    let a = world.lookup(left).await?;
    let report = match right {
        Some(b) => a.compare(&world.lookup(b).await?).await?,
        None => a.summary().clone(),
    };
    session.close().await?;
    Ok(report)
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let (mode, profile, left, right) = match args.as_slice() {
        [mode, profile, a] => (mode, profile, Id::parse(a)?, None),
        [mode, profile, a, b] => (mode, profile, Id::parse(a)?, Some(Id::parse(b)?)),
        _ => return Err(Failure::invalid()),
    };
    let result = match mode.as_str() {
        "sync" => compare(profile, &left, right.as_ref()),
        "async" => tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()
            .map_err(|_| Failure::invalid())?
            .block_on(compare_async(profile, &left, right.as_ref())),
        _ => return Err(Failure::invalid()),
    };
    println!(
        "{}",
        result.unwrap_or_else(|err| json!({"error":err.error}))
    );
    Ok(())
}
