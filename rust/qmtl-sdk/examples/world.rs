//! Evaluate a local recording by name. Pass the project directory as the sole argument.
use qmtl::{Failure, Feed, Session, Strategy};

fn main() -> Result<(), Failure> {
    let project = std::env::args_os().nth(1).ok_or_else(Failure::invalid)?;
    let maker = Strategy::quotes("X", 5, 12, 2, 1, None)?;
    let session = Session::local(project, Feed::Guided)?;
    let world = session.world("paper")?;
    let run = world.submit(&maker, "day1")?;
    println!("{}", run.wait()?.summary());
    session.close()
}
