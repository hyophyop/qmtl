//! Time comparisons of the same two reopened runs, including a flushed audit line.
use qmtl::{RunReference, Session};
use std::{
    io::{self, BufRead, Write},
    time::Instant,
};

fn main() {
    let mut commands = io::stdin().lock().lines();
    let mut log = io::stderr().lock();
    let path = commands.next().unwrap().unwrap();
    let mut reference = || {
        commands
            .next()
            .unwrap()
            .unwrap()
            .parse::<RunReference>()
            .unwrap()
    };
    let session = Session::connect(&path).unwrap();
    let world = session.world("paper").unwrap();
    let left = world.reopen(&reference()).unwrap();
    let right = world.reopen(&reference()).unwrap();
    let original = left.compare(&right).unwrap();
    println!("{original}");
    for line in commands {
        let command = line.unwrap();
        if command == "altered" {
            match left.compare(&right) {
                Ok(_) => println!("accepted"),
                Err(err) => println!("{}", err.error),
            }
            continue;
        }
        let start = Instant::now();
        let observed = left.compare(&right).unwrap();
        assert_eq!(observed["left"]["run"], left.run().as_str());
        assert_eq!(observed["right"]["run"], right.run().as_str());
        writeln!(log, "{}", observed["aligned"]).unwrap();
        log.flush().unwrap();
        let nanos = start.elapsed().as_nanos();
        assert_eq!(observed, original);
        println!("{nanos}");
    }
    session.close().unwrap();
}
