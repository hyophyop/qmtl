//! Read one bounded response from the local supervisor's private pipe.
//! Readability of the first byte does not imply a complete response.
use super::{Failure, LIMIT, Result};
use rustix::event::{PollFd, PollFlags, Timespec, poll};
use rustix::io::Errno;
use std::io::{self, Read};
use std::os::fd::AsFd;
use std::time::{Duration, Instant};

fn remaining(budget: Duration, elapsed: Duration) -> Result<Duration> {
    budget.checked_sub(elapsed).filter(|d| !d.is_zero()).ok_or_else(|| {
        Failure::at(
            "launcher", "startup_timeout",
            "Check service readiness and host load. Wait for cleanup before reopening the same project.",
        )
    })
}

pub(super) fn read(mut pipe: impl Read + AsFd, budget: Duration) -> Result<Vec<u8>> {
    let start = Instant::now();
    let mut line = Vec::new();
    let mut chunk = [0u8; 8192];
    loop {
        let left = remaining(budget, start.elapsed())?;
        let timeout = Timespec::try_from(left).map_err(|_| Failure::startup())?;
        let mut watched = [PollFd::new(&pipe, PollFlags::IN)];
        match poll(&mut watched, Some(&timeout)) {
            Ok(0) | Err(Errno::INTR) => continue,
            Ok(_) => (),
            Err(_) => return Err(Failure::startup()),
        }
        let count = match pipe.read(&mut chunk) {
            Ok(0) => return Err(Failure::startup()),
            Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
            Err(_) => return Err(Failure::startup()),
            Ok(count) => count,
        };
        let bytes = &chunk[..count];
        if line.len() + count > LIMIT as usize {
            return Err(Failure::broken());
        }
        line.extend_from_slice(bytes);
        if let Some(end) = bytes.iter().position(|b| *b == b'\n') {
            remaining(budget, start.elapsed())?;
            if end + 1 != count {
                return Err(Failure::broken());
            }
            return Ok(line);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;
    use std::os::unix::net::UnixStream;

    #[test]
    fn deadline_includes_the_reply() {
        let limit = Duration::from_secs(120);
        assert_eq!(
            remaining(limit, limit - Duration::from_millis(1)).unwrap(),
            Duration::from_millis(1)
        );
        for elapsed in [limit, limit + Duration::from_secs(1)] {
            assert_eq!(
                remaining(limit, elapsed).unwrap_err().error,
                "startup_timeout"
            );
        }
    }

    #[test]
    fn partial_reply_does_not_block_reading_the_rest_forever() {
        let (reader, mut writer) = UnixStream::pair().unwrap();
        writer.write_all(b"{").unwrap();
        let error = read(reader, Duration::from_millis(25)).unwrap_err();
        assert_eq!(error.stage, "launcher");
        assert_eq!(error.error, "startup_timeout");
    }

    #[test]
    fn need_one_complete_response() {
        let (reader, mut writer) = UnixStream::pair().unwrap();
        writer.write_all(b"{}\n").unwrap();
        assert_eq!(read(reader, Duration::from_secs(5)).unwrap(), b"{}\n");
        let (reader, mut writer) = UnixStream::pair().unwrap();
        writer.write_all(b"{}").unwrap();
        drop(writer);
        assert_eq!(
            read(reader, Duration::from_secs(5)).unwrap_err().stage,
            "launcher"
        );
    }
}
