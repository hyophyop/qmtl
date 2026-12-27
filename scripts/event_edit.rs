//! A stand-alone consumer compiled against either SDK revision.
use qmtl::Result;
mod edit_cases;
use edit_cases::{NAMES, revise};
use std::{
    env, fs,
    io::{self, Write},
    path::Path,
    time::Instant,
};

fn main() -> Result<()> {
    let args: Vec<_> = env::args().collect();
    let dir = Path::new(&args[1]);
    let n = args[2].parse::<usize>().unwrap();
    let cases = NAMES.map(|name| {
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
