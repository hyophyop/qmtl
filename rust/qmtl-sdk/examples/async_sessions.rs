//! Exercise independent owners inside the caller's existing Tokio runtime.
use qmtl::{AsyncSession, Dag, Feed, Field, Id, Reference, Tags};
use std::{env, path::PathBuf, time::Duration};

#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let root = PathBuf::from(env::args().nth(1).ok_or("supply a project directory")?);
    let tags = Tags::new(&["demo", "quote"]).map_err(|_| "invalid tags")?;
    let publish = Dag::publish_demo(tags.clone());
    let analyze = Dag::observe_three(tags, Field::Ask, Field::Bid);
    let id = Id::parse("publish")?;
    let analysis = Id::parse("analyze")?;
    let left = AsyncSession::local(root.join("left"), Feed::Guided).await?;
    let a = left.submit(&id, &publish).await?;
    let right = AsyncSession::local(root.join("right"), Feed::Guided).await?;
    let b = right.submit(&id, &publish).await?;
    assert_ne!(left.project(), right.project());
    assert_ne!(a.run, b.run);
    left.close().await?;
    right.submit(&analysis, &analyze).await?;
    let reopened = AsyncSession::local(root.join("left"), Feed::Guided).await?;
    assert_eq!(reopened.lookup(Reference::Request(&id)).await?.run, a.run);
    assert_eq!(reopened.submit(&id, &publish).await?.run, a.run);
    assert_eq!(
        reopened
            .lookup(Reference::Run(&b.run))
            .await
            .unwrap_err()
            .error,
        "not_found"
    );
    reopened.close().await?;
    let output = right.wait(&analysis, Duration::from_secs(10)).await?;
    right.close().await?;
    println!(
        "{}",
        serde_json::json!({"publish":b.value(),"analyze":output.value()})
    );
    Ok(())
}
