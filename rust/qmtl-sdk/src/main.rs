//! Command-line adapter around the public Rust declarations and HTTP client.
#![forbid(unsafe_code)]
use qmtl::{AsyncSession, Dag, Failure, Feed, Field, Id, Reference, State, Tags, decode_message};
use serde_json::{Value, json};
use std::{
    env,
    io::{self, BufRead, Write},
    path::PathBuf,
    time::Duration,
};

type Result<T> = std::result::Result<T, Failure>;

fn example(name: &str) -> Result<Dag> {
    let tags = Tags::new(&["demo", "quote"]).map_err(|_| Failure::invalid())?;
    match name {
        "publish" => Ok(Dag::publish_demo(tags)),
        "analyze" => Ok(Dag::observe_three(tags, Field::Ask, Field::Bid)),
        _ => Err(Failure::at(
            "example",
            "unsupported_operation",
            "Use publish or analyze.",
        )),
    }
}

fn string<'a>(msg: &'a Value, key: &str) -> Result<&'a str> {
    msg[key].as_str().ok_or_else(Failure::invalid)
}

fn fields(msg: &Value, allowed: &[&str]) -> Result<()> {
    if msg
        .as_object()
        .is_some_and(|obj| obj.keys().all(|key| allowed.contains(&key.as_str())))
    {
        Ok(())
    } else {
        Err(Failure::invalid())
    }
}

async fn call(client: &AsyncSession, msg: &Value) -> Result<Value> {
    match string(msg, "op")? {
        "ready" => {
            fields(msg, &["op"])?;
            client.ready().await
        }
        "preview_orders" => {
            fields(msg, &["op", "snapshot", "intent", "previous"])?;
            let previous = msg
                .get("previous")
                .map(|_| string(msg, "previous"))
                .transpose()?;
            client
                .preview_orders(&msg["snapshot"], &msg["intent"], previous)
                .await
        }
        "submit" => {
            fields(msg, &["op", "dag", "example", "request_id", "world"])?;
            let id = Id::parse(string(msg, "request_id")?)?;
            let world = match msg.get("world") {
                None => "research",
                Some(_) => string(msg, "world")?,
            };
            let run = match (msg.get("example"), msg.get("dag")) {
                (Some(_), None) => {
                    let dag = example(string(msg, "example")?)?;
                    if world == "research" {
                        client.submit(&id, &dag).await?
                    } else {
                        client.submit_wire(&id, &dag.wire(), world).await?
                    }
                }
                (None, Some(dag)) => client.submit_wire(&id, dag, world).await?,
                _ => return Err(Failure::invalid()),
            };
            Ok(run.into_value())
        }
        op @ ("lookup" | "resume" | "trace") => {
            fields(msg, &["op", "request_id", "run"])?;
            let id;
            let key = match (msg.get("request_id"), msg.get("run")) {
                (Some(_), None) => {
                    id = Id::parse(string(msg, "request_id")?)?;
                    Reference::Request(&id)
                }
                (None, Some(_)) => {
                    id = Id::parse(string(msg, "run")?)?;
                    Reference::Run(&id)
                }
                _ => return Err(Failure::invalid()),
            };
            let run = if op == "resume" {
                client.resume(key).await?
            } else if op == "trace" {
                client.trace(key).await?
            } else {
                client.lookup(key).await?
            };
            Ok(run.into_value())
        }
        "wait" => {
            fields(msg, &["op", "request_id"])?;
            let id = Id::parse(string(msg, "request_id")?)?;
            Ok(client
                .wait(&id, Duration::from_secs(10))
                .await?
                .into_value())
        }
        "order" | "promote" => {
            fields(msg, &["op", "world"])?;
            client.message(msg).await
        }
        _ => Err(Failure::at(
            "command",
            "unsupported_operation",
            "Check the command and version.",
        )),
    }
}

async fn demo(client: &AsyncSession) -> Result<Value> {
    let publish = client
        .submit(&Id::parse("publish")?, &example("publish")?)
        .await?;
    let id = Id::parse("analyze")?;
    let first = client.submit(&id, &example("analyze")?).await?;
    let analyze = if matches!(first.state, State::Following)
        || matches!(&first.state,State::Held(reason) if reason=="waiting_history")
    {
        client.wait(&id, Duration::from_secs(10)).await?
    } else {
        first
    };
    Ok(json!({"mode":client.mode(),"publish":publish.value(),"analyze":analyze.value()}))
}

fn diagnostic(error: Failure) -> Value {
    let mut out = json!({"ok":false,"error":error.error,"stage":error.stage,"next":error.next});
    // Only expose the documented forecast location. Never print arbitrary
    // service context or the rejected request on the command stream.
    if error.error == "noncausal_input"
        && let Some(ctx) = error.context.as_deref()
        && ctx["source"] == "bidRise@1"
        && let Some(port) = ctx["port"].as_str()
    {
        let mut path = port.split('.');
        if port.len() <= 49
            && path.next() == Some("feature")
            && path
                .enumerate()
                .all(|(i, step)| i < 7 && matches!(step, "input" | "left" | "right"))
        {
            out["context"] = json!({"source":"bidRise@1","port":port});
        }
    }
    out
}

fn print_result(result: Result<Value>) -> io::Result<()> {
    let response = match result {
        Ok(value) => json!({"ok":true,"value":value}),
        Err(error) => diagnostic(error),
    };
    let mut out = io::stdout().lock();
    writeln!(out, "{response}")?;
    out.flush()
}

async fn command(client: &AsyncSession, action: &str, mut msg: Value) -> Result<Option<Value>> {
    match action {
        "demo" => Ok(Some(demo(client).await?)),
        "client" => {
            for input in io::stdin().lock().lines() {
                let raw = input.map_err(|_| Failure::invalid())?;
                let result = match decode_message(raw.as_bytes()) {
                    Ok(value) => call(client, &value).await,
                    Err(error) => Err(error),
                };
                print_result(result).map_err(|_| Failure::invalid())?;
            }
            Ok(None)
        }
        "publish" | "analyze" => {
            let id = msg
                .get("request_id")
                .map_or(Ok(action), |_| string(&msg, "request_id"))?;
            let id = Id::parse(id)?;
            let first = client.submit(&id, &example(action)?).await?;
            let run = if action == "analyze" && first.state == State::Following {
                client.wait(&id, Duration::from_secs(10)).await?
            } else {
                first
            };
            Ok(Some(run.into_value()))
        }
        _ => {
            msg["op"] = Value::String(if action == "init" { "ready" } else { action }.to_owned());
            Ok(Some(call(client, &msg).await?))
        }
    }
}

async fn execute() -> Result<u8> {
    let mut args = env::args().skip(1);
    let action = args.next().ok_or_else(Failure::invalid)?;
    let mut target = None;
    let mut feed = None;
    let mut control = None;
    let mut msg = json!({});
    while let Some(flag) = args.next() {
        let value = args.next().ok_or_else(Failure::invalid)?;
        match flag.as_str() {
            "--control" if control.is_none() => control = Some(PathBuf::from(value)),
            "--project" | "--profile" if target.is_none() => {
                target = Some((flag == "--project", PathBuf::from(value)))
            }
            "--feed" if feed.is_none() => {
                feed = Some(match value.as_str() {
                    "guided" => Feed::Guided,
                    "continuous" => Feed::Continuous,
                    _ => return Err(Failure::invalid()),
                })
            }
            "--world" if action == "submit" && msg.get("world").is_none() => {
                msg["world"] = Value::String(value)
            }
            "--id" => msg["request_id"] = Value::String(value),
            "--run" => msg["run"] = Value::String(value),
            "--dag" => {
                msg["dag"] = decode_message(&std::fs::read(value).map_err(|_| Failure::invalid())?)?
            }
            _ => return Err(Failure::invalid()),
        }
    }
    let client = match target {
        Some((true, path)) => {
            AsyncSession::local_configured(path, feed.unwrap_or(Feed::Guided), control).await?
        }
        Some((false, path)) if feed.is_none() && control.is_none() => {
            AsyncSession::connect(path).await?
        }
        _ => return Err(Failure::invalid()),
    };
    let result = command(&client, &action, msg).await;
    client.close().await?;
    if let Some(value) = result? {
        let held = action == "demo" && value["analyze"]["progress"]["complete"] != true;
        print_result(Ok(value)).map_err(|_| Failure::invalid())?;
        if held {
            return Ok(2);
        }
    }
    Ok(0)
}

#[tokio::main(flavor = "current_thread")]
async fn main() -> std::process::ExitCode {
    match execute().await {
        Ok(code) => std::process::ExitCode::from(code),
        Err(error) => {
            let _ = print_result(Err(error));
            std::process::ExitCode::FAILURE
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn forecast_diagnostics_disclose_only_checked_locations() {
        let result = |port: &str| {
            let mut error = Failure::at("researchPlan", "noncausal_input", "Check the feature");
            error.context = Some(Box::new(json!({
                "source": "bidRise@1", "port": port, "other": "discard"
            })));
            diagnostic(error)
        };
        let valid = "feature.right.input.input";
        assert_eq!(
            result(valid)["context"],
            json!({"port":valid,"source":"bidRise@1"})
        );
        for port in [
            "other",
            "feature.secret",
            "feature.",
            "feature.left.left.left.left.left.left.left.left",
        ] {
            assert!(result(port).get("context").is_none());
        }
    }
}
