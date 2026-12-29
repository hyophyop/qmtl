//! Package verification driver. It has no operator credential or access to service state.
mod comparison_state;
mod operation_bindings;
mod run_progress;
mod run_reference;
mod wait_deadline;

use qmtl::{AsyncSession, Data, DataRef, Failure, Feed, Id, Placement, Session, Stage, Strategy};
use serde_json::{Value, json};
use std::{env, time::Duration};

fn check_unknown<T>(result: Result<T, Failure>, id: &Id) -> Result<Value, Failure> {
    match result {
        Err(e)
            if e.error == "outcome_unknown"
                && e.context.as_deref() == Some(&json!({"request_id":id.as_str()})) =>
        {
            Ok(json!({"lost":id.as_str()}))
        }
        Err(e) => Err(e),
        Ok(_) => Err(Failure::invalid()),
    }
}

fn announce(run: &Id) {
    println!("{}", json!({"held":run.as_str()}));
}

fn next_observation() -> Result<bool, Failure> {
    use std::io::{Write, stdin, stdout};
    stdout().flush().map_err(|_| Failure::invalid())?;
    let mut line = String::new();
    stdin()
        .read_line(&mut line)
        .map_err(|_| Failure::invalid())?;
    match line.trim() {
        "observe" => Ok(true),
        "close" => Ok(false),
        _ => Err(Failure::invalid()),
    }
}

fn stage(result: Result<Value, Failure>) -> Value {
    match result {
        Ok(mut value) => value["stage"].take(),
        Err(error) if error.error == "outcome_unknown" => json!([error.error, error.context]),
        Err(error) => json!(error.error),
    }
}

async fn held_async(path: &str, id: Id) -> Result<Value, Failure> {
    let session = AsyncSession::connect(path).await?;
    let held = session.world("paper")?.lookup(&id).await?;
    announce(held.run());
    while next_observation()? {
        let results = [
            stage(held.status().await),
            stage(held.result().await),
            stage(held.trace().await),
            stage(
                held.wait_until(Some(Stage::Accepted), Duration::ZERO)
                    .await
                    .map(|r| r.summary().clone()),
            ),
            stage(held.resume().await.map(|r| r.summary().clone())),
        ];
        println!("{}", json!(results));
    }
    session.close().await?;
    Ok(json!({"closed":true}))
}

fn sync(path: &str, action: &str, id: Id, strategy: &Strategy) -> Result<Value, Failure> {
    let session = Session::connect(path)?;
    let world = session.world("paper")?;
    let value = match action {
        "lose" => {
            use std::io::{Write, stdin, stdout};
            let request = world
                .request(strategy, "day1")?
                .simulate()
                .placement(Placement::Worker);
            let request = if id.as_str() == "auto" {
                request
            } else {
                request.request_id(id)
            };
            let key = request.id()?.clone();
            println!("{}", json!({"key":key.as_str()}));
            stdout().flush().map_err(|_| Failure::invalid())?;
            let mut signal = String::new();
            stdin()
                .read_line(&mut signal)
                .map_err(|_| Failure::invalid())?;
            if signal.trim() != "armed" {
                return Err(Failure::invalid());
            }
            check_unknown(request.submit(), &key)?
        }
        "held" => {
            let held = world.lookup(&id)?;
            announce(held.run());
            while next_observation()? {
                let results = [
                    stage(held.status()),
                    stage(held.result()),
                    stage(held.trace()),
                    stage(
                        held.wait_until(Some(Stage::Accepted), Duration::ZERO)
                            .map(|r| r.summary().clone()),
                    ),
                    stage(held.resume().map(|r| r.summary().clone())),
                ];
                println!("{}", json!(results));
            }
            json!({"closed":true})
        }
        "explicit" => {
            let original = world.lookup(&id)?;
            let retry = world
                .request(strategy, &DataRef::new("day1", 7)?)?
                .evaluate()
                .request_id(id)
                .submit()?;
            assert_eq!(original.receipt(), retry.receipt());
            assert_eq!(original.receipt()["binding"]["requested"], "auto");
            json!([original.summary(), retry.summary()])
        }
        "revision" => {
            match world
                .request(strategy, &DataRef::new("day1", 8)?)?
                .request_id(id)
                .submit()
            {
                Err(error) => json!([error.error]),
                Ok(_) => return Err(Failure::invalid()),
            }
        }
        "recover" => {
            assert!(world.requests()?.contains(&id));
            let original = world.lookup(&id)?;
            let same = world
                .request(strategy, &DataRef::new("day1", 7)?)?
                .request_id(id.clone())
                .simulate()
                .placement(Placement::Worker)
                .submit()?;
            assert_eq!(same.receipt(), original.receipt());
            assert_eq!(same.status()?["state"], "accepted");
            for request in [
                world
                    .request(strategy, "day1@8")?
                    .simulate()
                    .placement(Placement::Worker),
                world.request(strategy, "day1")?.simulate(),
                world
                    .request(strategy, "day1")?
                    .placement(Placement::Worker),
            ] {
                assert!(
                    matches!(request.request_id(id.clone()).submit(),Err(e) if e.error=="request_conflict")
                );
            }
            assert!(matches!(same.wait_until(None,Duration::ZERO),Err(e) if e.error=="timeout"));
            assert_eq!(
                same.wait_until(Some(Stage::Accepted), Duration::ZERO)?
                    .summary()["state"],
                "accepted"
            );
            assert_eq!(same.result()?["orders"], json!([]));
            assert_eq!(same.trace()?["stage"], "accepted");
            let resumed = same.resume()?.wait()?;
            assert_eq!(resumed.summary()["placement"], "worker");
            let stop = resumed.withdraw()?;
            assert_eq!(stop.receipt()["plan"]["target"], resumed.run().as_str());
            json!({"receipt":resumed.receipt(),"withdraw":stop.summary()})
        }
        "denied" => {
            assert!(matches!(world.requests(),Err(e) if e.error=="read_revoked"));
            assert!(matches!(world.lookup(&id),Err(e) if e.error=="read_revoked"));
            json!({"denied":true})
        }
        "blocked" => {
            assert!(
                matches!(world.submit(strategy,"day1"),Err(e) if e.error=="request_id_required")
            );
            assert!(
                matches!(world.request(strategy,"day1")?.request_id(id).submit(),Err(e) if e.error=="reference_unavailable")
            );
            json!({"blocked":true})
        }
        _ => return Err(Failure::invalid()),
    };
    session.close()?;
    Ok(value)
}

async fn run_async(path: &str, local: bool, strategy: &Strategy) -> Result<Value, Failure> {
    let session = if local {
        AsyncSession::local(path, Feed::Guided).await?
    } else {
        AsyncSession::connect(path).await?
    };
    let world = session.world("paper")?;
    let request = world.request(strategy, Data::Default)?;
    let plan = request.explain().await?;
    assert_eq!(plan.details()["binding"]["data"], "day1@7");
    assert!(!world.requests().await?.contains(plan.request_id()));
    let run = plan.submit().await?.wait().await?;
    let gap = world.submit(strategy, "gap").await?.wait().await?;
    let review = world
        .request(strategy, "day1")?
        .campaign(Id::parse("demo")?, Id::parse("A")?)
        .submit()
        .await?
        .wait()
        .await?;
    assert_eq!(review.status().await?["state"], "candidate");
    assert_eq!(
        world.lookup(run.request_id()).await?.receipt(),
        run.receipt()
    );
    assert_eq!(run.trace().await?["rows"], run.result().await?["rows"]);
    let result = json!({"first":run.summary(),"gap":gap.summary(),"graph":run.receipt()["graph"]});
    session.close().await?;
    Ok(result)
}

fn main() -> Result<(), Failure> {
    let args: Vec<_> = env::args().skip(1).collect();
    let [path, action, id] = args.as_slice() else {
        return Err(Failure::invalid());
    };
    let strategy = Strategy::quotes("X", 5, 12, 2, 1, None)?;
    let report = match action.as_str() {
        "comparison" => comparison_state::sync(path)?,
        "bindings" => operation_bindings::verify(path)?,
        "progress" => run_progress::sync(path)?,
        "wait" => wait_deadline::sync(path)?,
        "references" => run_reference::sync(path)?,
        "local" | "connect" | "held_async" | "references_async" | "wait_async"
        | "progress_async" | "comparison_async" => tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()
            .map_err(|_| Failure::invalid())?
            .block_on(async {
                match action.as_str() {
                    "comparison_async" => comparison_state::asynchronous(path).await,
                    "progress_async" => run_progress::asynchronous(path).await,
                    "wait_async" => wait_deadline::asynchronous(path).await,
                    "references_async" => run_reference::asynchronous(path).await,
                    "held_async" => held_async(path, Id::parse(id)?).await,
                    _ => run_async(path, action == "local", &strategy).await,
                }
            })?,
        _ => sync(path, action, Id::parse(id)?, &strategy)?,
    };
    println!("{report}");
    Ok(())
}
