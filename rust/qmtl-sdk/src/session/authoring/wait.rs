//! A zero duration samples once. Timed waits exclude the deadline itself.
use super::{AsyncSession, Failure, Refresh, Result, Run, Stage};
use serde_json::json;
use std::time::Duration;
use tokio::time::{Instant, sleep, timeout_at};

pub(super) struct Wait<'a> {
    original: &'a Run,
    target: Option<Stage>,
    deadline: Option<Instant>,
}

enum Next {
    Return(Run),
    Sleep(Duration),
}

impl<'a> Wait<'a> {
    pub(super) fn new(
        original: &'a Run,
        target: Option<Stage>,
        timeout: Duration,
        now: Instant,
    ) -> Result<Self> {
        let deadline = if timeout.is_zero() {
            None
        } else {
            Some(now.checked_add(timeout).ok_or_else(Failure::invalid)?)
        };
        Ok(Self {
            original,
            target,
            deadline,
        })
    }

    fn expired(&self) -> Failure {
        Failure::at(
            "wait",
            "timeout",
            "Look up this run. Waiting did not cancel it.",
        )
        .with(json!({"request_id":self.original.request.as_str(),"run":self.original.run.as_str()}))
    }

    fn check(&self, now: Instant) -> Result<()> {
        if self.deadline.is_some_and(|end| now >= end) {
            return Err(self.expired());
        }
        Ok(())
    }

    fn next(&self, observation: Result<Run>, now: Instant) -> Result<Next> {
        // Even a ready future may have completed validation after the timer fired.
        self.check(now)?;
        let observed = observation?;
        let status = &observed.data["summary"];
        let reached = Stage::from_wire(&status["stage"])
            .zip(self.target)
            .is_some_and(|(current, want)| current >= want);
        if status["complete"] == true || Stage::from_wire(&status["state"]).is_none() || reached {
            return Ok(Next::Return(observed));
        }
        let end = self.deadline.ok_or_else(|| self.expired())?;
        Ok(Next::Sleep((end - now).min(Duration::from_millis(50))))
    }

    pub(super) async fn observe(&self, session: &AsyncSession) -> Result<Run> {
        let poll = async {
            loop {
                self.check(Instant::now())?;
                let response = session.refresh(self.original, Refresh::Lookup).await;
                match self.next(response, Instant::now())? {
                    Next::Return(observed) => return Ok(observed),
                    Next::Sleep(delay) => sleep(delay).await,
                }
            }
        };
        match self.deadline {
            None => poll.await,
            Some(end) => timeout_at(end, poll).await.map_err(|_| self.expired())?,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::session::{Id, State};
    fn ms(n: u64) -> Duration {
        Duration::from_millis(n)
    }

    fn reading(state: &str) -> Run {
        let done = state == "complete";
        Run {
            request: Id::parse("q7").unwrap(),
            run: Id::parse("R7").unwrap(),
            state: if done {
                State::Complete
            } else {
                State::Held(state.into())
            },
            data: json!({"summary":{"state":state,"stage":state,"complete":done}}),
        }
    }

    fn timed_out<T>(choice: Result<T>) {
        let err = choice.err().expect("wait must expire");
        assert_eq!(err.stage, "wait");
        assert_eq!(err.error, "timeout");
        assert_eq!(
            err.context.as_deref(),
            Some(&json!({"request_id":"q7","run":"R7"}))
        );
    }

    #[test]
    fn one_sample_uses_fresh_evidence_even_if_cached_as_complete() -> Result<()> {
        let cached = reading("complete");
        let start = Instant::now();
        let later = start + ms(80);
        let sample = Wait::new(&cached, None, Duration::ZERO, start)?;
        timed_out(sample.next(Ok(reading("accepted")), later));
        assert!(matches!(
            sample.next(Ok(reading("complete")), later)?,
            Next::Return(_)
        ));
        let denied = Failure::at("lookup", "read_revoked", "");
        assert_eq!(sample.next(Err(denied.clone()), later).err(), Some(denied));
        let first = Wait::new(&cached, Some(Stage::Accepted), Duration::ZERO, start)?;
        assert!(matches!(
            first.next(Ok(reading("accepted")), later)?,
            Next::Return(_)
        ));
        Ok(())
    }

    #[test]
    fn neither_dispatch_nor_settlement_at_the_endpoint_is_in_time() -> Result<()> {
        let cached = reading("complete");
        let start = Instant::now();
        let sample = Wait::new(&cached, None, ms(20), start)?;
        let end = start + ms(20);
        sample.check(start + ms(15))?;
        timed_out(sample.check(end));
        assert!(matches!(
            sample.next(Ok(reading("complete")), start + ms(19))?,
            Next::Return(_)
        ));
        for elapsed in [20, 21, 90] {
            timed_out(sample.next(Ok(reading("complete")), start + ms(elapsed)));
        }
        assert!(
            matches!(sample.next(Ok(reading("accepted")), start+ms(1))?, Next::Sleep(d) if d == ms(19))
        );
        for reason in ["read_revoked", "connection_failed"] {
            let err = Failure::at("lookup", reason, "");
            assert_eq!(
                sample.next(Err(err.clone()), start + ms(18)).err(),
                Some(err.clone())
            );
            timed_out(sample.next(Err(err), end + ms(1)));
        }
        Ok(())
    }

    #[test]
    fn sleep_and_second_lookup_share_the_original_deadline() -> Result<()> {
        let cached = reading("complete");
        let start = Instant::now();
        let sample = Wait::new(&cached, Some(Stage::Propagated), ms(70), start)?;
        let Next::Sleep(delay) = sample.next(Ok(reading("committed")), start + ms(10))? else {
            panic!("still waiting for propagation")
        };
        let second = start + ms(10) + delay;
        assert_eq!(second, start + ms(60));
        assert!(matches!(
            sample.next(Ok(reading("propagated")), second + ms(9))?,
            Next::Return(_)
        ));
        timed_out(sample.next(Ok(reading("propagated")), second + ms(10)));
        let stage = Wait::new(&cached, Some(Stage::Committed), ms(50), start)?;
        assert!(matches!(
            stage.next(Ok(reading("propagated")), start + ms(1))?,
            Next::Return(_)
        ));
        assert!(matches!(
            stage.next(Ok(reading("recovery_required")), start + ms(49))?,
            Next::Return(_)
        ));
        timed_out(stage.next(Ok(reading("recovery_required")), start + ms(51)));
        Ok(())
    }
}
