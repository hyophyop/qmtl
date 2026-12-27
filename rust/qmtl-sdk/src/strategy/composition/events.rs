//! Separate completed-bar targets from either-market partial changes.
use super::{Expr, Lots, Quote, Ticks, check, choose, input, refusal};
use crate::{Id, Result, Strategy};
use serde_json::{Value, json};
use std::num::NonZeroU64;

#[derive(Clone, Debug)]
pub struct ClosedBar(Id);
pub fn closed_bar(market: &str) -> Result<ClosedBar> {
    Ok(ClosedBar(Id::parse(market)?))
}
impl ClosedBar {
    pub fn close(&self) -> Expr<Ticks> {
        Expr::new(input(&self.0, "close"))
    }
    pub fn target(&self, value: Expr<Lots>) -> Result<Strategy> {
        check::declared(
            self.0.clone(),
            None,
            json!({"op":"on_close@1","output":value.0}),
            json!(["bar"]),
            None,
        )
    }
}

/// A single change to the primary owner's slot. There is no empty set here.
///
/// ```compile_fail,E0308
/// use qmtl::{full, on_either, quote};
/// let x = quote("X").unwrap();
/// let y = quote("Y").unwrap();
/// let _ = on_either(&x,&y,100).unwrap().emit(full([]));
/// ```
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Partial;
pub fn unchanged() -> Expr<Partial> {
    Expr::new(json!(["unchanged"]))
}
pub fn partial_bid(slot: &str, price: Expr<Ticks>, size: Expr<Lots>) -> Result<Expr<Partial>> {
    super::order("partial_bid", slot, price, size).map(Expr::new)
}

#[derive(Clone, Debug)]
pub struct EitherQuotes {
    primary: Id,
    peer: Id,
    ttl: NonZeroU64,
}
pub fn on_either(primary: &Quote, peer: &Quote, ttl_ms: u64) -> Result<EitherQuotes> {
    if primary.0 == peer.0 {
        return Err(refusal("unsupported_alignment", "markets"));
    }
    let ttl = crate::strategy::lots(ttl_ms).map_err(|_| refusal("invalid_size", "ttl_ms"))?;
    Ok(EitherQuotes {
        primary: primary.0.clone(),
        peer: peer.0.clone(),
        ttl,
    })
}
impl EitherQuotes {
    pub fn choose(
        &self,
        guard: Expr<bool>,
        yes: Expr<Partial>,
        no: Expr<Partial>,
    ) -> Result<Strategy> {
        self.emit(choose(guard, yes, no))
    }
    pub fn emit(&self, output: Expr<Partial>) -> Result<Strategy> {
        let d = json!({"op":"on_either@1","slot":"buy","ttl_ms":self.ttl.get(),"output":output.0});
        check::declared(
            self.primary.clone(),
            Some(self.peer.clone()),
            d,
            json!(["quote"]),
            None,
        )
    }
}

impl Strategy {
    pub(super) fn revised(&self, change: impl FnOnce(&mut Value) -> Result<()>) -> Result<Self> {
        let mut wire = self.expanded_wire()?;
        let mut d = wire["decision"].take();
        change(&mut d)?;
        let peer = wire["markets"][1].as_str().map(Id::parse).transpose()?;
        // An edit can add or remove reads. Infer the required ports again.
        check::declared(self.market.clone(), peer, d, wire["triggers"].take(), None)
    }

    /// Keep the two branches, replacing only the outer choice's condition.
    pub fn with_condition(&self, condition: Expr<bool>) -> Result<Self> {
        self.revised(|d| {
            if d["output"][0] != "choose" {
                return Err(refusal("invalid_port", "choose.if"));
            }
            d["output"][1] = condition.0;
            Ok(())
        })
    }

    /// Preserve the existing condition and selected target.
    pub fn with_target_fallback(&self, fallback: Expr<Lots>) -> Result<Self> {
        self.revised(|d| {
            if d["op"] != "on_close@1" || d["output"][0] != "choose" {
                return Err(refusal("invalid_port", "target"));
            }
            d["output"][3] = fallback.0;
            Ok(())
        })
    }

    /// Shift only prices of proposed bids, preserving guards and keep decisions.
    pub fn offset_bids(&self, delta: Expr<Ticks>) -> Result<Self> {
        fn shift(node: &mut Value, offset: &Value) {
            if node[0] == "choose" {
                shift(&mut node[2], offset);
                shift(&mut node[3], offset);
            } else if node[0] == "partial_bid" {
                let price = node[2].take();
                node[2] = Value::Array(vec!["add@1".into(), price, offset.clone()]);
            }
        }
        self.revised(|d| {
            if d["op"] != "on_either@1" {
                return Err(refusal("invalid_port", "buy"));
            }
            shift(&mut d["output"], &delta.0);
            Ok(())
        })
    }
}
