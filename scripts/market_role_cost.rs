//! Time role inspection, simultaneous replacement, export and one flushed cost record.
use qmtl::Strategy;
use std::{
    io::{self, BufRead, Write},
    time::Instant,
};

fn main() {
    let mut log = io::stderr().lock();
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let (name, text) = line.split_once(' ').unwrap();
        let base = Strategy::read(text.as_bytes()).unwrap();
        let start = Instant::now();
        let (primary, peer) = base.markets();
        let moved = match (name, peer) {
            ("target", None) => base.with_markets("Y", None),
            ("amount", None) => base.with_markets("Z", None),
            ("pair", Some(right)) => base.with_markets(right, Some(primary)),
            _ => panic!("unexpected role set"),
        }
        .unwrap();
        let payload = moved.export().unwrap();
        writeln!(log, "{} {}", name, payload.len()).unwrap();
        log.flush().unwrap();
        let elapsed = start.elapsed().as_nanos();
        assert_eq!(moved.with_markets(primary, peer).unwrap(), base);
        println!("{} {}", elapsed, std::str::from_utf8(&payload).unwrap());
    }
}
