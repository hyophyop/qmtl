//! Abort startup on a current-thread runtime, then exercise implicit and explicit closure.
use qmtl::{AsyncSession, Feed};
use std::{
    env,
    path::{Path, PathBuf},
    time::Duration,
};
use tokio::time::{sleep, timeout};

async fn changed(path: &Path, present: bool) {
    while path.exists() != present {
        sleep(Duration::from_millis(10)).await;
    }
}

#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let root = PathBuf::from(env::args().nth(1).ok_or("supply a new project directory")?);
    let root = env::current_dir()?.join(root);
    let socket = root.with_extension("sock");
    let open = || AsyncSession::local_configured(root.clone(), Feed::Guided, Some(socket.clone()));
    assert!(!socket.exists() && !root.exists());
    let task = tokio::spawn(open());
    let limit = Duration::from_secs(120);
    timeout(limit, changed(&root.join("identity.json"), true)).await?;
    assert!(socket.exists());
    task.abort();
    assert!(matches!(task.await,Err(e) if e.is_cancelled()));
    timeout(limit, changed(&socket, false)).await?;

    let opened = open().await?;
    let first = opened.ready().await?;
    assert!(socket.exists());
    assert_eq!(first["trading"], false);
    drop(opened);
    timeout(limit, changed(&socket, false)).await?;

    let again = open().await?;
    let now = again.ready().await?;
    assert_eq!(first["project"], now["project"]);
    assert_eq!(first["artifact"], now["artifact"]);
    assert_eq!(now["trading"], false);
    again.close().await?;
    assert!(!socket.exists());
    println!(
        "{}",
        serde_json::json!({"cancellations":1,"implicit":true,"reopened":true,
            "artifact":first["artifact"],"trade":false})
    );
    Ok(())
}
