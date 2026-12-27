use super::{Failure, Result};
use serde_json::{Value, json};

/// Validate capabilities before keeping a request reference or contacting a worker.
#[derive(Default)]
pub(super) struct StrategyFeatures {
    composition: bool,
    events: bool,
    reactions: bool,
    operations: bool,
    sharing: bool,
    bar_age: bool,
}

impl StrategyFeatures {
    pub(super) fn advertised(features: &[Value]) -> Self {
        let has = |tag: &str| features.iter().any(|v| v == tag);
        Self {
            composition: has("strategy@3"),
            events: has("strategy-events@1"),
            reactions: has("strategy-reactions@1"),
            operations: has("operations@1"),
            sharing: has("strategy-call-sharing@1"),
            bar_age: has("strategy-bar-age@1"),
        }
    }

    pub(super) fn require_operations(&self) -> Result<()> {
        if self.operations {
            return Ok(());
        }
        Err(Failure::at(
            "operation",
            "unsupported_capability",
            "Use a Gateway with operations@1.",
        )
        .with(json!({"port":"operations@1"})))
    }

    pub(super) fn check(&self, strategy: &Value) -> Result<()> {
        if strategy["ir"] != 3 {
            return Ok(());
        }
        let decision = &strategy["decision"];
        let missing = |tag: &str| {
            Failure::at(
                "strategy",
                "unsupported_capability",
                &format!("Use a Gateway with {tag}."),
            )
            .with(json!({"port":tag}))
        };
        if !self.composition {
            return Err(missing("strategy@3"));
        }
        if !self.events && matches!(decision["op"].as_str(), Some("on_close@1" | "on_either@1")) {
            return Err(missing("strategy-events@1"));
        }
        if !self.reactions
            && (decision.get("reset_on_expiry").is_some() || contains_term(decision, "is_fill"))
        {
            return Err(missing("strategy-reactions@1"));
        }
        if !self.operations && (decision["op"] == "handle@1" || contains_term(decision, "op")) {
            self.require_operations()?;
        }
        if !self.sharing && decision.get("share_calls").is_some() {
            return Err(missing("strategy-call-sharing@1"));
        }
        if !self.bar_age && contains_term(decision, "rangeTicks@2") {
            return Err(missing("strategy-bar-age@1"));
        }
        Ok(())
    }
}

/// Inspect every expression, including unselected branches, without
/// interpreting slot names and operation metadata as expression tags.
fn contains_term(d: &Value, tag: &str) -> bool {
    fn visit(expr: &Value, tag: &str) -> bool {
        let Some((head, children)) = expr.as_array().and_then(|a| a.split_first()) else {
            return false;
        };
        if head == "op" {
            return tag == "op" || visit(&expr[2], tag);
        }
        head == tag || children.iter().any(|x| visit(x, tag))
    }
    if d["op"] == "handle@1" {
        return d["inputs"]
            .as_array()
            .is_some_and(|args| args.iter().any(|arg| visit(arg, tag)));
    }
    visit(&d["output"], tag)
        || d["updates"]
            .as_array()
            .is_some_and(|updates| updates.iter().any(|row| visit(&row[2], tag)))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ranges_in_updates_handlers_and_unselected_choices_require_age_support() {
        let old = StrategyFeatures::advertised(&[json!("strategy@3"), json!("operations@1")]);
        let current = StrategyFeatures::advertised(&[
            json!("strategy@3"),
            json!("operations@1"),
            json!("strategy-bar-age@1"),
        ]);
        let range = json!(["rangeTicks@2", ["read", "X.minute"], 2, 62000]);
        let test = json!(["le@1", range, ["ticks", 8]]);
        for decision in [
            json!({"op":"handle@1","inputs":[test,["ticks",4]]}),
            json!({"op":"compose@1","updates":[["check",false,test]],"output":["empty"]}),
            json!({"op":"compose@1","updates":[],"output":["choose",["bool",true],["empty"],["choose",test,["empty"],["empty"]]]}),
        ] {
            let strategy = json!({"ir":3,"decision":decision});
            let error = old.check(&strategy).unwrap_err();
            assert_eq!(error.error, "unsupported_capability");
            assert_eq!(error.context.unwrap()["port"], "strategy-bar-age@1");
            assert!(current.check(&strategy).is_ok());
        }
    }

    #[test]
    fn capability_checks_look_at_expression_tags_including_updates_and_dead_arms() {
        let features = StrategyFeatures::advertised(&[json!("strategy@3")]);
        let base = json!({"ir":3,"decision":{
            "op":"compose@1", "output":["empty"],
            "updates":[["is_fill",false,["bool",true]],["op",true,["previous","is_fill"]]]
        }});
        assert!(features.check(&base).is_ok());
        let mut reset = base.clone();
        reset["decision"]["reset_on_expiry"] = json!(["is_fill"]);
        let mut update = base.clone();
        update["decision"]["updates"][0][2] = json!(["is_fill"]);
        let mut inactive = base.clone();
        inactive["decision"]["output"] = json!([
            "choose",
            ["bool", false],
            ["choose", ["is_fill"], ["empty"], ["empty"]],
            ["empty"]
        ]);
        let with_reactions =
            StrategyFeatures::advertised(&[json!("strategy@3"), json!("strategy-reactions@1")]);
        for rule in [reset, update, inactive] {
            let err = features.check(&rule).unwrap_err();
            assert_eq!(err.error, "unsupported_capability");
            assert_eq!(err.context.unwrap()["port"], "strategy-reactions@1");
            assert!(with_reactions.check(&rule).is_ok());
        }
        let mut registered = base;
        registered["decision"]["output"] = json!([
            "bid",
            "buy",
            ["op", ["desk.half_edge", 1, "floor_div", 2], ["ticks", 4]],
            ["lots", 1]
        ]);
        assert_eq!(
            features.check(&registered).unwrap_err().context.unwrap()["port"],
            "operations@1"
        );
        let old = StrategyFeatures::advertised(&[json!("strategy@3"), json!("operations@1")]);
        assert!(old.check(&registered).is_ok());
        registered["decision"]["share_calls"] = json!("identical@1");
        assert_eq!(
            old.check(&registered).unwrap_err().context.unwrap()["port"],
            "strategy-call-sharing@1"
        );
        let upgraded = StrategyFeatures::advertised(&[
            json!("strategy@3"),
            json!("operations@1"),
            json!("strategy-call-sharing@1"),
        ]);
        assert!(upgraded.check(&registered).is_ok());
    }
}
