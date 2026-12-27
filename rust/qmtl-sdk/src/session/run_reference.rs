//! An accepted paper run can outlive its session. This value grants no access.
use super::{Failure, Id, Result, Run, references};
use crate::forecast::digest;
use std::{fmt, str::FromStr};

const PREFIX: &str = "paper@1:";

/// A portable reference to the original receipt. Store its Display text privately.
/// A holder still needs current permission in the session used to reopen it.
///
/// ```
/// use qmtl::{Result, RunReference, Session, WorldRun};
///
/// fn save<S>(run: &WorldRun<'_, S>) -> String {
///     run.reference().to_string()
/// }
///
/// fn read_again(session: &Session, saved: &str) -> Result<()> {
///     let key: RunReference = saved.parse()?;
///     let run = session.world("paper")?.reopen(&key)?;
///     assert_eq!(run.reference(), key);
///     println!("{}", run.summary());
///     Ok(())
/// }
/// ```
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct RunReference {
    run: Id,
    digest: String,
}

impl RunReference {
    pub(super) fn accepted(run: &Run) -> Self {
        Self {
            run: run.run.clone(),
            digest: digest(&run.data["receipt"]),
        }
    }

    pub fn run(&self) -> &Id {
        &self.run
    }

    pub(super) fn checked(&self, run: Run) -> Result<Run> {
        if self.run != run.run || self.digest != digest(&run.data["receipt"]) {
            return Err(Failure::at(
                "reference",
                "recovery_required",
                "Reconcile the original receipt before resuming this run.",
            ));
        }
        Ok(run)
    }
}

impl fmt::Display for RunReference {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{PREFIX}{}:{}", self.run.as_str(), self.digest)
    }
}

impl FromStr for RunReference {
    type Err = Failure;

    fn from_str(value: &str) -> Result<Self> {
        let invalid = || {
            Failure::at(
                "reference",
                "invalid_input",
                "Use the complete paper reference returned by the accepted run.",
            )
        };
        let (id, checksum) = value
            .strip_prefix(PREFIX)
            .and_then(|text| text.split_once(':'))
            .filter(|(_, sum)| references::valid_digest(sum))
            .ok_or_else(invalid)?;
        Ok(Self {
            run: Id::parse(id).map_err(|_| invalid())?,
            digest: checksum.to_owned(),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::State;
    use serde_json::json;

    #[test]
    fn receipt_format_and_all_object_keys_are_portable() {
        let mut run = Run {
            run: Id::parse("R7").unwrap(),
            request: Id::parse("q7").unwrap(),
            state: State::Complete,
            data: json!({"receipt":{"world":"paper","run":"R7","request_id":"q7","project":"p1","accepted":true,"plan":{"labels":["호가",null,false,-17],"kind":"simulate"}}}),
        };
        let reference = RunReference::accepted(&run);
        let text = "paper@1:R7:c52f5a550ac3ff7e4f50ed6dc421c449c32d57f396dd4f123738cecd4371a613";
        assert_eq!(text, reference.to_string());
        assert_eq!(text.parse::<RunReference>().unwrap(), reference);
        run.data["receipt"]["plan"]["labels"][2] = json!(0);
        assert_eq!(
            reference.checked(run).unwrap_err().error,
            "recovery_required"
        );
    }

    #[test]
    fn require_a_complete_reference_with_a_valid_identifier() {
        for id in ["0", "a-_9", &"x".repeat(80)] {
            let text = format!("paper@1:{id}:{}", "f".repeat(64));
            assert_eq!(text.parse::<RunReference>().unwrap().to_string(), text);
        }
        for id in ["", "_", &"x".repeat(81)] {
            let text = format!("paper@1:{id}:{}", "f".repeat(64));
            assert_eq!(
                text.parse::<RunReference>().unwrap_err().error,
                "invalid_input"
            );
        }
    }
}
