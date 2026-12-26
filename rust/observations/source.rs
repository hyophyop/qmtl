//! Bounded-memory Tardis reader. Never infer exchange precedence from collector ties.
use std::io::{BufRead, BufReader, Write};
use std::path::Path;
use std::process::{Child, ChildStdout, Command, Stdio};

const HEADER: &[u8] =
    b"exchange,symbol,timestamp,local_timestamp,ask_amount,ask_price,bid_price,bid_amount";

fn digits(xs: &[u8]) -> Result<u64, &'static str> {
    if xs.is_empty() || xs.len() > 18 {
        return Err("empty or oversized integer");
    }
    xs.iter().try_fold(0, |n, &b| match b {
        b'0'..=b'9' => Ok(n * 10 + u64::from(b - b'0')),
        _ => Err("non-decimal field"),
    })
}

fn milli(xs: &[u8]) -> Result<u64, &'static str> {
    let mut split = xs.splitn(2, |&x| x == b'.');
    let units = digits(split.next().unwrap_or_default())?;
    let fractional = match split.next() {
        None => 0,
        Some(s) if s.len() <= 3 => digits(s)? * [1000, 100, 10, 1][s.len()],
        Some(_) => return Err("unsupported precision"),
    };
    if units > 1_000_000_000 {
        return Err("outside supported range");
    }
    Ok(units * 1000 + fractional)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Book {
    pub received: u64,
    pub ask_size: u64,
    pub ask: u64,
    pub bid: u64,
    pub bid_size: u64,
}

pub fn parse(row: &[u8], venue: &[u8]) -> Result<Book, &'static str> {
    let mut fields = row.split(|&c| c == b',');
    if fields.next() != Some(venue) || fields.next() != Some(&b"BTCUSDT"[..]) {
        return Err("market changed");
    }
    let mut field = || fields.next().ok_or("truncated book");
    digits(field()?)?;
    let book = Book {
        received: digits(field()?)?,
        ask_size: milli(field()?)?,
        ask: milli(field()?)?,
        bid: milli(field()?)?,
        bid_size: milli(field()?)?,
    };
    if fields.next().is_some() || book.ask == 0 || book.bid == 0 {
        return Err("invalid price or trailing field");
    }
    Ok(book)
}

#[derive(Default)]
pub struct Audit {
    pub count: u64,
    previous: Option<Book>,
    ties: u64,
    changed: u64,
    repriced: u64,
    run: u64,
    peak: u64,
    in_ms: u64,
    peak_ms: u64,
    peak_at: u64,
    bins: u64,
    first_us: u64,
}

impl Audit {
    fn append(&mut self, b: Book) -> Result<(), &'static str> {
        let mut same_ms = false;
        let mut tied = false;
        if let Some(p) = self.previous {
            if b.received < p.received {
                return Err("collector time regressed");
            }
            tied = b.received == p.received;
            same_ms = b.received / 1000 == p.received / 1000;
            if tied {
                self.ties += 1;
                self.changed += u64::from(b != p);
                self.repriced += u64::from((b.ask, b.bid) != (p.ask, p.bid));
            }
        } else {
            self.first_us = b.received;
        }
        self.count += 1;
        self.run = if tied { self.run + 1 } else { 1 };
        self.peak = self.peak.max(self.run);
        self.bins += u64::from(!same_ms);
        self.in_ms = if same_ms { self.in_ms + 1 } else { 1 };
        if self.in_ms > self.peak_ms {
            self.peak_at = b.received / 1000;
            self.peak_ms = self.in_ms;
        }
        self.previous = Some(b);
        Ok(())
    }

    pub fn report(&self) -> String {
        format!(
            r#"{{"rows":{},"same_us":{},"changed":{},"repriced":{},"peak_us":{},"peak_utc_ms":{},"peak_at_ms":{},"utc_bins":{},"first_us":{},"last_us":{}}}"#,
            self.count,
            self.ties,
            self.changed,
            self.repriced,
            self.peak,
            self.peak_ms,
            self.peak_at,
            self.bins,
            self.first_us,
            self.previous.map_or(0, |b| b.received)
        )
    }
}

pub struct Capture {
    pub start: u64,
    pub stop: u64,
    pub out: Box<dyn Write>,
}

pub struct Reader {
    venue: &'static str,
    child: Child,
    data: BufReader<ChildStdout>,
    buffer: Vec<u8>,
    pub audit: Audit,
    capture: Option<Capture>,
    finished: bool,
}

impl Reader {
    pub fn start(
        path: &Path,
        venue: &'static str,
        capture: Option<Capture>,
    ) -> Result<Self, String> {
        let mut child = Command::new("gzip")
            .args(["-dc", "--"])
            .arg(path)
            .stdout(Stdio::piped())
            .spawn()
            .map_err(|e| e.to_string())?;
        let mut data = BufReader::with_capacity(1 << 18, child.stdout.take().ok_or("no stdout")?);
        let mut buffer = Vec::with_capacity(160);
        data.read_until(b'\n', &mut buffer)
            .map_err(|e| e.to_string())?;
        if buffer.trim_ascii() != HEADER {
            return Err("wrong header".into());
        }
        Ok(Self {
            venue,
            child,
            data,
            buffer,
            audit: Audit::default(),
            capture,
            finished: false,
        })
    }

    pub fn next(&mut self) -> Result<Option<Book>, String> {
        if self.finished {
            return Ok(None);
        }
        self.buffer.clear();
        if self
            .data
            .read_until(b'\n', &mut self.buffer)
            .map_err(|e| e.to_string())?
            == 0
        {
            self.finished = true;
            if let Some(c) = &mut self.capture {
                c.out.flush().map_err(|e| e.to_string())?;
            }
            if !self.child.wait().map_err(|e| e.to_string())?.success() || self.audit.count == 0 {
                return Err("empty or damaged compressed source".into());
            }
            return Ok(None);
        }
        let b = parse(self.buffer.trim_ascii(), self.venue.as_bytes())
            .and_then(|book| self.audit.append(book).map(|()| book))
            .map_err(|e| format!("{} at row {}: {e}", self.venue, self.audit.count + 1))?;
        if let Some(c) = &mut self.capture {
            if (c.start..c.stop).contains(&b.received) {
                writeln!(
                    c.out,
                    "{} {} {} {} {} {}",
                    self.audit.count, b.received, b.ask_size, b.ask, b.bid, b.bid_size
                )
                .map_err(|e| e.to_string())?;
            }
        }
        Ok(Some(b))
    }
}

impl Drop for Reader {
    fn drop(&mut self) {
        if !self.finished {
            let _ = self.child.kill();
            let _ = self.child.wait();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exact_decimal_projection_and_file_tie_order() {
        let mut audit = Audit::default();
        let b = parse(b"bybit,BTCUSDT,1,2,0.01,13.1,13.001,12", b"bybit").unwrap();
        assert_eq!(
            (b.ask_size, b.ask, b.bid, b.bid_size),
            (10, 13100, 13001, 12000)
        );
        audit.append(b).unwrap();
        audit.append(Book { bid: 13000, ..b }).unwrap();
        assert_eq!((audit.count, audit.ties, audit.repriced), (2, 1, 1));
        assert!(audit.append(Book { received: 1, ..b }).is_err());
        for size in ["-1", "1.", "1.0004", "1,3", "1e-3", ""] {
            assert!(milli(size.as_bytes()).is_err());
        }
    }
}
