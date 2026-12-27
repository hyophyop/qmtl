//! Compare the available observations from two existing paper requests.
use qmtl::{AsyncSession, Failure, Id, Result, Session};
use serde_json::{Value, json};

fn compare(profile: &str, left: &Id, right: &Id) -> Result<Value> {
    let session = Session::connect(profile)?;
    let world = session.world("paper")?;
    let report = world.lookup(left)?.compare(&world.lookup(right)?)?;
    session.close()?;
    Ok(report)
}

async fn compare_async(profile: &str, left: &Id, right: &Id) -> Result<Value> {
    let session = AsyncSession::connect(profile).await?;
    let world = session.world("paper")?;
    let a = world.lookup(left).await?;
    let b = world.lookup(right).await?;
    let report = a.compare(&b).await?;
    session.close().await?;
    Ok(report)
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [mode, profile, a, b] = args.as_slice() else {
        return Err(Failure::invalid());
    };
    let (left, right) = (Id::parse(a)?, Id::parse(b)?);
    let result = match mode.as_str() {
        "sync" => compare(profile, &left, &right),
        "async" => tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()
            .map_err(|_| Failure::invalid())?
            .block_on(compare_async(profile, &left, &right)),
        _ => return Err(Failure::invalid()),
    };
    println!(
        "{}",
        result.unwrap_or_else(|err| json!({"error":err.error}))
    );
    Ok(())
}
