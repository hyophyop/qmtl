//! A stand-alone consumer compiled against either SDK revision.
use qmtl::{Expression, Primitive, Result, Strategy, lots, ticks};
use std::{
    env, fs,
    io::{self, Write},
    path::Path,
    time::Instant,
};

fn revise(input: &[u8], index: usize) -> Result<Vec<u8>> {
    let s = Strategy::read(input)?;
    match index {
        0 => s.with_target_fallback(lots(1)),
        1 => s.offset_bids(ticks(1)),
        _ => {
            use Expression::{Constant, Signal, Spread};
            s.with_filter(Spread.combine(
                Primitive::Subtract,
                Signal.combine(Primitive::Min, Constant(0)),
            ))
        }
    }?
    .export()
}

fn main() -> Result<()> {
    let args: Vec<_> = env::args().collect();
    let dir = Path::new(&args[1]);
    let n = args[2].parse::<usize>().unwrap();
    let cases = ["A", "M", "registered"].map(|name| {
        (
            fs::read(dir.join(name)).unwrap(),
            fs::read(dir.join(format!("{name}.edited"))).unwrap(),
        )
    });
    let mut log = io::stdout().lock();
    for i in 0..n {
        let start = Instant::now();
        let mut bytes = 0;
        for (k, (src, expected)) in cases.iter().enumerate() {
            let updated = revise(src, k)?;
            assert_eq!(&updated, expected);
            bytes += src.len() + updated.len();
        }
        let elapsed = start.elapsed().as_nanos();
        writeln!(log, "{i} {bytes} {elapsed}").unwrap();
        log.flush().unwrap();
        writeln!(log, "{}", start.elapsed().as_nanos()).unwrap();
    }
    Ok(())
}
