use super::{Failure, Result};
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet},
    fmt::Write,
};

// Variant order is negotiation order, independently of the order of the expressions.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
enum Feature {
    Template,
    Composition,
    Events,
    Reactions,
    Operations,
    Sharing,
    BarAge,
    ObservedInput,
    AmountState,
    Outputs,
}
use Feature::*;

const OPTIONAL: [Feature; 9] = [
    Composition,
    Events,
    Reactions,
    Operations,
    Sharing,
    BarAge,
    ObservedInput,
    AmountState,
    Outputs,
];

impl Feature {
    fn tag(self) -> &'static str {
        match self {
            Template => "strategy@2",
            Composition => "strategy@3",
            Events => "strategy-events@1",
            Reactions => "strategy-reactions@1",
            Operations => "operations@1",
            Sharing => "strategy-call-sharing@1",
            BarAge => "strategy-bar-age@1",
            ObservedInput => "operation-observed@1",
            AmountState => "strategy-amount-state@1",
            Outputs => "strategy-outputs@1",
        }
    }

    fn missing(self, site: Option<&str>) -> Failure {
        let tag = self.tag();
        let stage = if matches!(self, Operations | ObservedInput) {
            "operation"
        } else {
            "strategy"
        };
        let mut context = json!({"port":tag});
        if let Some(path) = site {
            context["consumer"] = Value::from(path);
        }
        Failure::at(
            stage,
            "unsupported_capability",
            &format!("Use a Gateway with {tag}."),
        )
        .with(context)
    }
}

type Sites = BTreeMap<Feature, String>;

fn visit(
    expr: &Value,
    base: &str,
    indices: &mut Vec<usize>,
    sites: &mut Sites,
    depth: usize,
) -> Result<()> {
    if depth > 32 {
        return Err(
            Failure::at("strategy", "buffer_limit", "Use a shallower expression.")
                .with(json!({"port":"expression"})),
        );
    }
    let items = expr.as_array().ok_or_else(Failure::invalid)?;
    let tag = items
        .first()
        .and_then(Value::as_str)
        .ok_or_else(Failure::invalid)?;
    if matches!(tag, "rangeTicks@1" | "rangeTicks@2")
        && items.get(2).and_then(Value::as_u64).is_none()
    {
        return Err(Failure::invalid());
    }
    let feature = match tag {
        "is_fill" => Some(Reactions),
        "op" => Some(Operations),
        "rangeTicks@2" => Some(BarAge),
        _ => None,
    };
    if let Some(feature) = feature {
        sites.entry(feature).or_insert_with(|| {
            let mut path = base.to_owned();
            for i in indices.iter() {
                write!(&mut path, "/{i}").expect("writing to a String");
            }
            path
        });
    }
    // Operand 1 of a registered call describes its implementation.
    let start = if tag == "op" { 2 } else { 1 };
    for (i, arg) in items.iter().enumerate().skip(start) {
        if arg.is_array() {
            indices.push(i);
            visit(arg, base, indices, sites, depth + 1)?;
            indices.pop();
        }
    }
    Ok(())
}

fn required(strategy: &Value) -> Result<Sites> {
    let mut sites = Sites::new();
    match strategy["ir"].as_u64() {
        Some(2) => return Ok(Sites::from([(Template, "/ir".to_owned())])),
        Some(3) => sites.insert(Composition, "/ir".to_owned()),
        _ => return Err(Failure::invalid()),
    };
    let d = &strategy["decision"];
    if matches!(d["op"].as_str(), Some("on_close@1" | "on_either@1")) {
        sites.insert(Events, "/decision/op".to_owned());
    }
    if d.get("reset_on_expiry").is_some() {
        sites.insert(Reactions, "/decision/reset_on_expiry".to_owned());
    }
    if d["alignment"] == "same_time_inputs" {
        sites.insert(Outputs, "/decision/alignment".to_owned());
    }
    if d.get("share_calls").is_some() {
        sites.insert(Sharing, "/decision/share_calls".to_owned());
    }
    let mut indices = Vec::new();
    if d["op"] == "handle@1" {
        sites.insert(Operations, "/decision/handler".to_owned());
        if d["handler"][2] == "confirm_observed" {
            sites.insert(ObservedInput, "/decision/inputs/0".to_owned());
        }
        if let Some(inputs) = d["inputs"].as_array() {
            for (i, expr) in inputs.iter().enumerate() {
                indices.push(i);
                visit(expr, "/decision/inputs", &mut indices, &mut sites, 0)?;
                indices.clear();
            }
        }
    } else {
        if let Some(updates) = d["updates"].as_array() {
            for (i, update) in updates.iter().enumerate() {
                if update[1].is_array() {
                    sites
                        .entry(AmountState)
                        .or_insert_with(|| format!("/decision/updates/{i}/1"));
                }
                indices.extend([i, 2]);
                visit(&update[2], "/decision/updates", &mut indices, &mut sites, 0)?;
                indices.clear();
            }
        }
        if let Some(outputs) = d["outputs"].as_array() {
            sites
                .entry(Outputs)
                .or_insert_with(|| "/decision/outputs".to_owned());
            for (i, row) in outputs.iter().enumerate() {
                indices.extend([i, 2]);
                visit(&row[2], "/decision/outputs", &mut indices, &mut sites, 0)?;
                indices.clear();
            }
        }
        visit(
            &d["output"],
            "/decision/output",
            &mut indices,
            &mut sites,
            0,
        )?;
    }
    Ok(sites)
}

pub(super) fn explain(strategy: &Value) -> Vec<(&'static str, String)> {
    required(strategy)
        .expect("the SDK has checked this strategy and its expression depth")
        .into_iter()
        .map(|(feature, site)| (feature.tag(), site))
        .collect()
}

/// Check the declaration before keeping a request reference or sending the draft.
#[derive(Default)]
pub(super) struct StrategyFeatures {
    supported: BTreeSet<Feature>,
}

impl StrategyFeatures {
    pub(super) fn advertised(features: &[Value]) -> Self {
        let supported = OPTIONAL
            .into_iter()
            .filter(|f| features.iter().any(|v| v == f.tag()))
            .collect();
        Self { supported }
    }

    pub(super) fn require_operations(&self) -> Result<()> {
        if self.supported.contains(&Operations) {
            Ok(())
        } else {
            Err(Operations.missing(None))
        }
    }

    pub(super) fn registration(&self, op: &crate::Operation) -> Result<()> {
        self.require_operations()?;
        if op.observes() && !self.supported.contains(&ObservedInput) {
            return Err(ObservedInput.missing(Some("/package/semantic/2")));
        }
        Ok(())
    }

    pub(super) fn check(&self, strategy: &Value) -> Result<()> {
        if self.supported.len() == OPTIONAL.len() || strategy["ir"] != 3 {
            return Ok(());
        }
        if !self.supported.contains(&Composition) {
            return Err(Composition.missing(Some("/ir")));
        }
        for (feature, path) in required(strategy)? {
            if !self.supported.contains(&feature) {
                return Err(feature.missing(Some(&path)));
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn dependent_outputs_retain_their_feature_sites() {
        let mut d = json!({"ir":3, "decision":{"op":"compose@1","updates":[],"output":["empty"],
            "outputs":[["w","ticks",["rangeTicks@2",["read","X.minute"],2,62000]]]}});
        let sites = required(&d).unwrap();
        assert_eq!(sites[&BarAge], "/decision/outputs/0/2");
        assert_eq!(sites[&Outputs], "/decision/outputs");
        d["decision"]["alignment"] = json!("same_time_inputs");
        assert_eq!(required(&d).unwrap()[&Outputs], "/decision/alignment");
    }

    #[test]
    fn raw_negotiation_rejects_invalid_and_excessive_expressions() {
        let peer = StrategyFeatures::advertised(&[json!("strategy@3")]);
        let mut raw = json!({"ir":3,"decision":{"op":"compose@1","output":["empty"]}});
        for _ in 0..33 {
            let old = raw["decision"]["output"].take();
            raw["decision"]["output"] = json!(["choose", ["bool", true], old, ["empty"]]);
        }
        assert_eq!(peer.check(&raw).unwrap_err().error, "buffer_limit");
        for bad in [
            json!(null),
            json!({}),
            json!([]),
            json!([null]),
            json!(["rangeTicks@2"]),
        ] {
            raw["decision"]["output"] = bad;
            assert_eq!(peer.check(&raw).unwrap_err().error, "invalid_input");
        }
    }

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
