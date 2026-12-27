//! Reconnect checked inputs by role. Slots and operation descriptors are not expressions.
use super::{Decision, Failure, Id, Result, Strategy, check, refusal};
use serde_json::Value;

struct Binding<'a> {
    primary: (&'a str, &'a str),
    peer: Option<(&'a str, &'a str)>,
}

impl Binding<'_> {
    fn expression(&self, term: &mut Value) -> Result<()> {
        let args = term.as_array_mut().ok_or_else(Failure::invalid)?;
        match args[0].as_str() {
            Some("read") => {
                let (source, field) = args[1]
                    .as_str()
                    .and_then(|s| s.split_once('.'))
                    .ok_or_else(Failure::invalid)?;
                let dest = if source == self.primary.0 {
                    self.primary.1
                } else {
                    self.peer
                        .filter(|(name, _)| source == *name)
                        .ok_or_else(Failure::invalid)?
                        .1
                };
                args[1] = Value::String(format!("{dest}.{field}"));
            }
            Some("op") => self.expression(&mut args[2])?,
            _ => {
                for child in args[1..].iter_mut().filter(|v| v.is_array()) {
                    self.expression(child)?;
                }
            }
        }
        Ok(())
    }

    fn decision(&self, d: &mut Value) -> Result<()> {
        if let Some(inputs) = d.get_mut("inputs") {
            for arg in inputs.as_array_mut().ok_or_else(Failure::invalid)? {
                self.expression(arg)?;
            }
            return Ok(());
        }
        if let Some(updates) = d.get_mut("updates") {
            for row in updates.as_array_mut().ok_or_else(Failure::invalid)? {
                self.expression(&mut row[2])?;
            }
        }
        self.expression(&mut d["output"])
    }
}

impl Strategy {
    /// Read the primary and optional peer in role order, even for constant outputs.
    pub fn markets(&self) -> (&str, Option<&str>) {
        let peer = match &self.decision {
            Decision::Cross { right, .. } => Some(right.as_str()),
            Decision::Composed(program) => program.wire["markets"][1].as_str(),
            _ => None,
        };
        (self.market.as_str(), peer)
    }

    /// Replace the markets simultaneously, preserving roles and checking the new inputs.
    pub fn with_markets(&self, primary: &str, peer: Option<&str>) -> Result<Self> {
        let (old, other) = self.markets();
        let market = Id::parse(primary)?;
        let right = peer.map(Id::parse).transpose()?;
        if other.is_some() != peer.is_some() || Some(primary) == peer {
            return Err(refusal("unsupported_alignment", "markets"));
        }
        let mut wire = self.expanded_wire()?;
        let mut d = wire["decision"].take();
        Binding {
            primary: (old, primary),
            peer: other.zip(peer),
        }
        .decision(&mut d)?;
        check::declared(market, right, d, wire["triggers"].take(), None)
    }
}
