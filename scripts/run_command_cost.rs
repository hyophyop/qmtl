//! Measure one read of an existing run using the public synchronous SDK.
use qmtl::{RunReference, Session, Stage};
use std::{
    io::{self, BufRead, Write},
    time::{Duration, Instant},
};

fn main() {
    let mut commands = io::stdin().lock().lines();
    let mut log = io::stderr().lock();
    let path = commands.next().unwrap().unwrap();
    let reference: RunReference = commands.next().unwrap().unwrap().parse().unwrap();
    let session = Session::connect(&path).unwrap();
    let world = session.world("paper").unwrap();
    let accepted = world.reopen(&reference).unwrap();
    println!("{}", accepted.summary());
    for line in commands {
        let index = line.unwrap();
        if index == "altered" {
            let outcome = accepted.wait_until(Some(Stage::Accepted), Duration::ZERO);
            match outcome {
                Ok(_) => println!("accepted"),
                Err(err) => println!("{}", err.error),
            }
            continue;
        }
        let start = Instant::now();
        let observed = accepted
            .wait_until(Some(Stage::Accepted), Duration::ZERO)
            .unwrap();
        assert_eq!(observed.run(), accepted.run());
        writeln!(log, "{} {}", index, observed.run().as_str()).unwrap();
        log.flush().unwrap();
        let nanos = start.elapsed().as_nanos();
        assert_eq!(observed.summary(), accepted.summary());
        println!("{nanos}");
    }
    session.close().unwrap();
}
