//! Stream verified pairs without materializing either uncompressed day.
mod source;
mod windows;
use source::{Capture, Reader};
use std::io::BufWriter;
use std::path::Path;
use windows::{Windows, DELAYS};

fn run(args: &[String]) -> Result<(), String> {
    if args.len() != 2 && args.len() != 5 {
        return Err("expected two paths and optionally START STOP PREFIX".into());
    }
    let capture = |index| -> Result<Option<Capture>, String> {
        if args.len() == 2 {
            return Ok(None);
        }
        let start = args[2].parse().map_err(|_| "bad start")?;
        let stop = args[3].parse().map_err(|_| "bad stop")?;
        if stop <= start {
            return Err("empty range".into());
        }
        let file =
            std::fs::File::create_new(format!("{}.{index}", args[4])).map_err(|e| e.to_string())?;
        Ok(Some(Capture {
            start,
            stop,
            out: Box::new(BufWriter::new(file)),
        }))
    };
    let mut data = [
        Reader::start(Path::new(&args[0]), "binance-futures", capture(0)?)?,
        Reader::start(Path::new(&args[1]), "bybit", capture(1)?)?,
    ];
    let mut first = Windows::default();
    let mut last = Windows::default();
    let mut heads = [data[0].next()?, data[1].next()?];
    let mut now = heads.iter().flatten().map(|b| b.received).min();
    const DAY_US: u64 = 86_400_000_000;
    let midnight = (now.ok_or("empty day")? / DAY_US + 1) * DAY_US;
    while let Some(time) = now {
        if time >= midnight {
            return Err("multiple collector days".into());
        }
        for i in 0..2 {
            if let Some(initial) = heads[i].filter(|b| b.received == time) {
                first.update(i, initial);
                while let Some(current) = heads[i].filter(|b| b.received == time) {
                    last.update(i, current);
                    heads[i] = data[i].next()?;
                }
            }
        }
        now = heads.iter().flatten().map(|b| b.received).min();
        first.interval(time, now.unwrap_or(midnight));
        last.interval(time, now.unwrap_or(midnight));
    }
    first.finish(midnight);
    last.finish(midnight);
    println!(
        r#"{{"delay_us":{:?},"venues":[{},{}],"first":{},"last":{}}}"#,
        DELAYS,
        data[0].audit.report(),
        data[1].audit.report(),
        first.report(),
        last.report()
    );
    Ok(())
}

fn main() -> Result<(), String> {
    run(&std::env::args().skip(1).collect::<Vec<_>>())
}
