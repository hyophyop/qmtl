//! Read and edit private writes and a full buy expression on a checked program.
use super::{Desired, Expr, Failure, Id, Previous, Result, Strategy, refusal, state};
use serde_json::Value;

impl Previous {
    pub fn name(&self) -> &str {
        self.0.as_str()
    }

    pub fn initial(&self) -> bool {
        self.1
    }

    fn assignment(&self, expression: Expr<bool>) -> Value {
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
    composed(d, "buy")?;
    Id::validate(name)?;
    if d["slot"] != name {
        return Err(refusal("unauthorized_effect", name));
    }
    Ok(())
}

fn find(updates: &[Value], name: &str) -> Result<usize> {
    updates
        .binary_search_by(|u| u[0].as_str().cmp(&Some(name)))
        .map_err(|_| refusal("foreign_state", name))
}

impl Strategy {
    /// Obtain both the previous value's declaration and its update expression.
    pub fn update_for(&self, name: &str) -> Result<(Previous, Expr<bool>)> {
        let mut wire = self.expanded_wire()?;
        let d = &mut wire["decision"];
        composed(d, "updates")?;
        Id::validate(name)?;
        let updates = d["updates"].as_array_mut().ok_or_else(Failure::broken)?;
        let index = find(updates, name)?;
        let entry = &mut updates[index];
        let initial = entry[1].as_bool().ok_or_else(Failure::broken)?;
        Ok((state(name, initial)?, Expr::new(entry[2].take())))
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
            let index = find(updates, slot.name())?;
            updates[index] = slot.assignment(next);
            Ok(())
        })
    }

    /// Return the full output, including empty branches.
    pub fn output_for(&self, name: &str) -> Result<Expr<Desired>> {
        let mut wire = self.expanded_wire()?;
        let d = &mut wire["decision"];
        buy(d, name)?;
        Ok(Expr::new(d["output"].take()))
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
            buy(d, name)?;
            d["output"] = value.0;
            Ok(())
        })
    }
}
