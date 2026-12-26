use qmtl::{Dag, Feed, Field, Id, Session, Tags};
use std::{env, time::Duration};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let root = env::args().nth(1).ok_or("supply a project directory")?;
    let tags = Tags::new(&["demo", "quote"]).map_err(|_| "invalid tags")?;
    let publish = Dag::publish_demo(tags.clone());
    let analyze = Dag::observe_three(tags, Field::Ask, Field::Bid);
    let session = Session::local(root, Feed::Guided)?;
    let first = session.submit(&Id::parse("publish")?, &publish)?;
    let id = Id::parse("analyze")?;
    session.submit(&id, &analyze)?;
    let output = session.wait(&id, Duration::from_secs(10))?;
    println!(
        "{}",
        serde_json::json!({"publish":first.value(),"analyze":output.value()})
    );
    session.close()?;
    Ok(())
}
