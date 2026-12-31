//! Evidence in a read-only reply. This code never grants recording permission.
use super::{name, natural};
use serde_json::Value;

pub(super) struct Evidence<'a> {
    pub at: u64,
    pub generation: &'a str,
    pub qualified: bool,
}

impl<'a> Evidence<'a> {
    pub fn read(env: &'a Value, previous: u64) -> Option<Self> {
        let at = natural(&env["now"])?;
        if at < previous {
            return None;
        }
        let checks = [
            env["owner"].as_bool()?,
            env["build"].as_bool()?,
            env["read"].as_bool()?,
            env.get("review").map_or(Some(true), Value::as_bool)?,
        ];
        Some(Self {
            at,
            generation: name(&env["generation"])?,
            qualified: checks.into_iter().all(|ok| ok),
        })
    }
}

#[derive(Clone, Copy, Eq, PartialEq)]
pub(super) enum Repair {
    Clear,
    Held,
    HeldForRenewal,
    Recheck,
    Renew,
}

enum Signal {
    Healthy,
    Gap,
    AuthorityChanged,
}

pub(super) struct Observation {
    pub cut: u64,
    signal: Signal,
}

impl Observation {
    pub fn read(fields: &[Value], scope: &Value, prior: u64) -> Option<Self> {
        let [cut, seal, keys, continuous, qualified, ledger, authority] = fields else {
            return None;
        };
        let cut = natural(cut)?;
        if cut <= prior {
            return None;
        }
        name(seal)?;
        let keys = keys.as_array()?;
        let mut previous = "";
        for key in keys {
            let key = name(key)?;
            if key <= previous || scope.get(key).is_none() {
                return None;
            }
            previous = key;
        }
        let checks = [
            continuous.as_bool()?,
            qualified.as_bool()?,
            ledger.as_bool()?,
        ];
        let signal = if !authority.as_bool()? || !keys.is_empty() {
            Signal::AuthorityChanged
        } else if checks.into_iter().all(|ok| ok) {
            Signal::Healthy
        } else {
            Signal::Gap
        };
        Some(Self { cut, signal })
    }

    pub fn after(self, prior: Repair, expires: Option<u64>, at: u64, committed: bool) -> Repair {
        use Repair::*;
        let renew = matches!(prior, HeldForRenewal | Renew) || expires.is_some_and(|end| at >= end);
        match self.signal {
            Signal::AuthorityChanged => HeldForRenewal,
            Signal::Gap if renew => HeldForRenewal,
            Signal::Gap => Held,
            Signal::Healthy if expires.is_none() => Clear,
            Signal::Healthy if renew => Renew,
            Signal::Healthy if committed && prior != Clear => Recheck,
            Signal::Healthy => Clear,
        }
    }
}
