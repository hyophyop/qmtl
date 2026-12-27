//! Author-side declarations. Review and approval are separate operator actions.
use super::{
    Decision, Failure, Id, NonZeroU64, Placement, Recording, Result, Strategy, Trial, TrialKind,
    Value, decode_message, json, lots,
};

#[derive(Debug, Clone, Copy, Eq, PartialEq, Default)]
pub enum Execution {
    #[default]
    Paper,
    Replay,
}

#[derive(Debug, Clone, Copy, Eq, PartialEq, Default)]
pub enum Recovery {
    #[default]
    Process,
    Host,
}

#[derive(Debug, Clone, Copy, Eq, PartialEq)]
pub struct Load {
    interval_ms: NonZeroU64,
    burst: NonZeroU64,
    recovery: Recovery,
    budget_us: Option<NonZeroU64>,
}

impl Load {
    pub fn new(
        interval_ms: u64,
        burst: u64,
        recovery: Recovery,
        budget_us: Option<u64>,
    ) -> Result<Self> {
        Ok(Self {
            interval_ms: lots(interval_ms)?,
            burst: lots(burst)?,
            recovery,
            budget_us: budget_us.map(lots).transpose()?,
        })
    }
}

impl Default for Load {
    fn default() -> Self {
        Self {
            interval_ms: NonZeroU64::new(50).expect("constant positive spacing"),
            burst: NonZeroU64::MIN,
            recovery: Recovery::Process,
            budget_us: None,
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq, Default)]
pub struct Backfill(Vec<Value>);
impl Backfill {
    pub fn read(bytes: &[u8]) -> Result<Self> {
        let Value::Array(rows) = decode_message(bytes)? else {
            return Err(Failure::invalid());
        };
        if rows.len() > 512 {
            return Err(too_large());
        }
        for row in &rows {
            if row.as_object().is_none_or(|o| {
                o.len() != 4
                    || ["at", "revision", "final", "hlc"]
                        .iter()
                        .any(|k| !o.contains_key(*k))
            }) {
                return Err(Failure::invalid());
            }
        }
        Ok(Self(rows))
    }
}

fn too_large() -> Failure {
    Failure::at(
        "campaign",
        "buffer_limit",
        "Use at most 64 events and 512 history entries.",
    )
}

#[derive(Clone, Debug)]
pub struct Campaign {
    strategy: Strategy,
    recording: Recording,
    account: Id,
    slot: Id,
    backfill: Backfill,
    placement: Placement,
    execution: Execution,
    load: Load,
    artifact: Option<Id>,
}

impl Campaign {
    pub fn new(
        strategy: Strategy,
        recording: Recording,
        account: Id,
        slot: Id,
        backfill: Backfill,
    ) -> Result<Self> {
        if !matches!(strategy.decision, Decision::Quotes { .. }) {
            return Err(Failure::invalid());
        }
        if matches!(slot.as_str(), "common" | "unassigned") {
            return Err(Failure::at(
                "slot",
                "invalid_scope",
                "Choose a strategy slot.",
            ));
        }
        let events = recording.0["events"]
            .as_array()
            .ok_or_else(Failure::invalid)?;
        let history = recording.0["history"]
            .as_array()
            .ok_or_else(Failure::invalid)?;
        if events.len() > 64 || history.len() + backfill.0.len() > 512 {
            return Err(too_large());
        }
        Self {
            strategy,
            recording,
            account,
            slot,
            backfill,
            placement: Placement::Local,
            execution: Execution::Paper,
            load: Load::default(),
            artifact: None,
        }
        .checked()
    }

    fn checked(self) -> Result<Self> {
        if serde_json::to_vec(&self.wire())
            .map_err(|_| Failure::invalid())?
            .len()
            > 256 * 1024
        {
            return Err(too_large());
        }
        Ok(self)
    }

    pub fn configure(
        mut self,
        placement: Placement,
        execution: Execution,
        load: Load,
    ) -> Result<Self> {
        self.placement = placement;
        self.execution = execution;
        self.load = load;
        self.checked()
    }

    pub fn bind(mut self, artifact: Id) -> Result<Self> {
        self.artifact = Some(artifact);
        self.checked()
    }

    pub fn wire(&self) -> Value {
        let mut trial = Trial::new(
            self.strategy.clone(),
            self.recording.clone(),
            TrialKind::Simulate,
            self.placement,
        );
        trial.artifact = self.artifact.clone();
        let mut payload = trial.wire();
        review_fields(
            &mut payload,
            &self.account,
            &self.slot,
            &self.backfill,
            self.execution,
            self.load,
        );
        payload
    }
}

pub(crate) fn review_fields(
    payload: &mut Value,
    account: &Id,
    slot: &Id,
    backfill: &Backfill,
    execution: Execution,
    load: Load,
) {
    let market = payload["strategy"]["markets"][0].clone();
    payload["kind"] = json!("campaign");
    payload["account"] = json!(account.as_str());
    payload["slot"] = json!(slot.as_str());
    payload["backfill"] = json!(backfill.0);
    payload["execution"] = json!(match execution {
        Execution::Paper => "paper",
        Execution::Replay => "replay",
    });
    payload["policy"] = json!("institutional@1");
    payload["load"] = json!({
        "feed":"recorded","market":market,"sharing":"account","rules":1,
        "interval_ms":load.interval_ms,"burst":load.burst,
        "failure":match load.recovery {Recovery::Process=>"process",Recovery::Host=>"host"},
        "budget_us":load.budget_us
    });
    payload["latency"] = json!(if load.budget_us.is_some() {
        "required"
    } else {
        "exploratory"
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rejects_unreplayable_author_parameters() {
        assert!(Load::new(0, 1, Recovery::Process, None).is_err());
        assert!(Load::new(50, 1, Recovery::Host, Some(0)).is_err());
        assert!(Backfill::read(br#"[{"at":[0,0,0],"revision":1}]"#).is_err());
        assert!(Backfill::read(br#"[1]"#).is_err());
        assert!(Backfill::read(br#"[]"#).is_ok());
    }
}
