//! Read and edit private writes and a full buy expression on a checked program.
use super::{Decision, Desired, Expr, Failure, Id, Previous, Result, Strategy, check, refusal};
use serde_json::Value;
use std::borrow::Cow;

impl Previous {
    pub fn name(&self) -> &str {
        self.0.as_str()
    }

    pub fn initial(&self) -> bool {
        self.1
    }

    pub(super) fn assignment(&self, expression: Expr<bool>) -> Value {
        Value::Array(vec![
            self.name().into(),
            self.initial().into(),
            expression.0,
        ])
    }
}

fn composed(d: &Value, site: &str) -> Result<()> {
    if d["op"] != "compose@1" {
        return Err(refusal("invalid_port", site));
    }
    Ok(())
}

fn buy(d: &Value, name: &str) -> Result<()> {
    Id::validate(name)?;
    if d["slot"] != name {
        return Err(refusal("unauthorized_effect", name));
    }
    Ok(())
}

impl Strategy {
    fn full_buy(&self, site: &str) -> Result<Cow<'_, Value>> {
        let d = match &self.decision {
            Decision::Composed(p) => Cow::Borrowed(&p.wire["decision"]),
            _ => Cow::Owned(self.expanded_wire()?["decision"].take()),
        };
        composed(&d, site)?;
        Ok(d)
    }

    /// Obtain both the previous value's declaration and its update expression.
    pub fn update_for(&self, name: &str) -> Result<(Previous, Expr<bool>)> {
        let d = self.full_buy("updates")?;
        let key = Id::parse(name)?;
        let updates = d["updates"].as_array().ok_or_else(Failure::broken)?;
        let entry = &updates[check::position(updates, name)?];
        let initial = entry[1].as_bool().ok_or_else(Failure::broken)?;
        Ok((Previous(key, initial), Expr::new(entry[2].clone())))
    }

    /// Add one new private write. An existing name is a conflict.
    ///
    /// ```compile_fail,E0308
    /// use qmtl::{Strategy, state, ticks};
    /// fn edit(p: Strategy) {
    ///     let _ = p.add_update(&state("armed", false).unwrap(), ticks(2));
    /// }
    /// ```
    pub fn add_update(&self, slot: &Previous, next: Expr<bool>) -> Result<Self> {
        self.revised(|d| {
            composed(d, "updates")?;
            let updates = d["updates"].as_array_mut().ok_or_else(Failure::broken)?;
            updates.push(slot.assignment(next));
            Ok(())
        })
    }

    /// Replace the initial value and write of a declared slot, preserving all others.
    pub fn replace_update(&self, slot: &Previous, next: Expr<bool>) -> Result<Self> {
        self.revised(|d| {
            composed(d, "updates")?;
            let updates = d["updates"].as_array_mut().ok_or_else(Failure::broken)?;
            let index = check::position(updates, slot.name())?;
            updates[index] = slot.assignment(next);
            Ok(())
        })
    }

    /// Return the full output, including empty branches.
    pub fn output_for(&self, name: &str) -> Result<Expr<Desired>> {
        let d = self.full_buy("buy")?;
        buy(&d, name)?;
        Ok(Expr::new(d["output"].clone()))
    }

    /// Replace the entire managed output.
    ///
    /// ```compile_fail,E0308
    /// use qmtl::{Strategy, unchanged};
    /// fn edit(p: Strategy) {
    ///     let _ = p.with_output("buy", unchanged());
    /// }
    /// ```
    pub fn with_output(&self, name: &str, value: Expr<Desired>) -> Result<Self> {
        self.revised(|d| {
            composed(d, "buy")?;
            buy(d, name)?;
            d["output"] = value.0;
            Ok(())
        })
    }
}
