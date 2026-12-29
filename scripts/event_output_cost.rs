//! An out-of-process driver for timing a single reconstruction, after import.
use qmtl::Strategy;
use std::{
    io::{self, BufRead, Write},
    time::Instant,
};

fn main() {
    let mut log = io::stderr().lock();
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let (kind, text) = line.split_once(' ').unwrap();
        let base = Strategy::read(text.as_bytes()).unwrap();
        let start = Instant::now();
        let output = match kind {
            "target" => {
                let (bar, prior) = base.closed_target().unwrap();
                bar.target(prior).unwrap()
            }
            "pair" => {
                let (rule, prior) = base.either_change().unwrap();
                rule.emit(prior).unwrap()
            }
            _ => panic!("expected target or pair"),
        };
        let packet = output.export().unwrap();
        writeln!(log, "{} {}", kind, packet.len()).unwrap();
        log.flush().unwrap();
        let ns = start.elapsed().as_nanos();
        assert_eq!(output, base);
        println!("{} {}", ns, std::str::from_utf8(&packet).unwrap());
    }
}
