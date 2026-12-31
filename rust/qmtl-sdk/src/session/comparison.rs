//! Check a first-difference report against both original receipts and the aligned range.
use super::{
    AsyncSession, Failure, Result,
    recorded_state::{first_difference, reports_match},
};
use serde::Deserialize;
use serde_json::{Value, json};

pub(super) const FEATURE: &str = "trace-compare@1";

fn commands(receipt: &Value) -> Result<&'static str> {
    match receipt["action"].as_str() {
        Some("evaluate") => Ok("hypothetical"),
        Some("simulate") => Ok("simulated"),
        _ => Err(scope()),
    }
}

pub(super) fn scope() -> Failure {
    Failure::at(
        "compare",
        "wrong_scope",
        "Look up two evaluations or simulations in the current paper session.",
    )
}

#[derive(Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct Side {
    run: String,
    request_id: String,
    action: String,
    graph: String,
    input: String,
    commands: String,
    rows: u64,
    complete: bool,
}

impl Side {
    fn matches(&self, receipt: &Value) -> bool {
        self.rows <= i64::MAX as u64
            && receipt["run"] == self.run
            && receipt["request_id"] == self.request_id
            && receipt["graph"] == self.graph
            && receipt["action"] == self.action
            && receipt["plan"]["input"] == self.input
            && commands(receipt).is_ok_and(|label| label == self.commands)
    }
}

#[derive(Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum Status {
    Complete,
    Prefix,
    Misaligned,
    DifferentInput,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct First {
    decision: Value,
    private: Value,
    command: Value,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Report {
    project: String,
    world: String,
    read_version: u64,
    left: Side,
    right: Side,
    aligned: u64,
    status: Status,
    timeline: Value,
    first: First,
}

pub(super) fn name(value: &Value) -> bool {
    value.as_str().is_some_and(|s| {
        !s.is_empty()
            && s.len() <= 80
            && s.bytes()
                .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'-' | b'_'))
    })
}

pub(super) fn positive(value: &Value) -> bool {
    value.as_u64().is_some_and(|n| n > 0)
}

pub(super) fn position(value: &Value) -> bool {
    let e = &value["event"];
    let Ok([at, received, applied]) = <[i64; 3]>::deserialize(&e["at"]) else {
        return false;
    };
    let Some(automatic) = value["automatic"].as_bool() else {
        return false;
    };
    if at > received || received > applied || (automatic && e["type"] != "timer") {
        return false;
    }
    let count = e.as_object().map_or(0, |m| m.len());
    let market = name(&e["market"]);
    match e["type"].as_str() {
        Some("quote") => {
            let sizes = match e.get("sizes") {
                None => count == 7,
                Some(v) => count == 8 && <[u64; 2]>::deserialize(v).is_ok(),
            };
            sizes
                && market
                && name(&e["session"])
                && positive(&e["seq"])
                && matches!((e["bid"].as_i64(),e["ask"].as_i64()),(Some(b),Some(a)) if b<=a)
        }
        Some("bar") => {
            count == 6
                && market
                && positive(&e["revision"])
                && e["final"].is_boolean()
                && at % 60000 == 0
                && matches!(<[i64;3]>::deserialize(&e["hlc"]), Ok([hi,lo,p]) if lo<=p && p<=hi)
        }
        Some("standing") => {
            count == 6
                && market
                && name(&e["order"])
                && e["order"].as_str().is_some_and(|s| s.starts_with('P'))
                && e["price"].is_i64()
                && positive(&e["lots"])
        }
        Some("fill") => {
            count == 7
                && market
                && name(&e["order"])
                && name(&e["id"])
                && positive(&e["lots"])
                && e["conditional"].is_boolean()
        }
        Some("timer") => count == 3 && positive(&e["id"]),
        Some("cancel_final") => count == 4 && name(&e["id"]) && e["cumulative"].is_u64(),
        Some("signal") => {
            count == 5
                && positive(&e["version"])
                && e["ticks"].is_i64()
                && e["expires"].as_i64().is_some_and(|t| t > at)
        }
        Some("advance") => count == 2 && at == applied,
        Some("restore") => count == 2,
        _ => false,
    }
}

pub(super) fn decision(value: &Value) -> bool {
    let Some(obj) = value.as_object() else {
        return false;
    };
    fields_match(value, obj.len())
}

pub(super) fn observation(row: &Value) -> bool {
    let Some(fields) = row.as_object() else {
        return false;
    };
    let n = fields
        .keys()
        .filter(|k| {
            matches!(
                k.as_str(),
                "judged"
                    | "intent"
                    | "market"
                    | "target"
                    | "bid"
                    | "lots"
                    | "partial"
                    | "reason"
                    | "missing"
            )
        })
        .count();
    position(row)
        && fields_match(row, n)
        && row
            .get("blocked")
            .is_none_or(|v| v.as_str().is_some_and(|s| !s.is_empty()))
}

fn reported_decision(item: &Value, side: &str, strategy: &Value) -> bool {
    if item.is_null() {
        return reports_match(strategy, None);
    }
    let value = &item[side];
    value.as_object().is_some_and(|obj| {
        let fields = obj.len() - usize::from(obj.contains_key("outputs"));
        fields_match(value, fields) && reports_match(strategy, Some(value))
    })
}

fn fields_match(value: &Value, n: usize) -> bool {
    let market = name(&value["market"]);
    match (value["judged"].as_bool(), value["intent"].as_str()) {
        (
            Some(false),
            Some(
                "duplicate" | "no_trigger" | "outdated" | "superseded" | "unconfirmed" | "restored"
                | "standing" | "confirmed",
            ),
        ) => n == 2,
        (Some(true), Some("empty" | "withdraw")) => n == 3 && market,
        (Some(true), Some("unchanged")) => n == 2,
        (Some(true), Some("bid")) => {
            n == 6
                && market
                && value["bid"].is_i64()
                && positive(&value["lots"])
                && value["partial"].is_boolean()
        }
        (Some(true), Some("target")) => n == 4 && market && value["target"].is_u64(),
        (Some(true), Some("unavailable")) => {
            n == 4
                && value["reason"].as_str().is_some_and(|s| !s.is_empty())
                && value
                    .get("missing")
                    .is_some_and(|v| v.is_null() || v.is_i64())
        }
        _ => false,
    }
}

pub(super) fn command(value: &Value) -> bool {
    let Some(items) = value.as_array() else {
        return value.is_null();
    };
    if !name(&value[0]) || !name(&value[2]) {
        return false;
    }
    match value[1].as_str() {
        Some("cancel") => items.len() == 3,
        Some("amend") => items.len() == 4 && value[3].is_i64(),
        Some("new") => items.len() == 5 && value[3].is_i64() && positive(&value[4]),
        _ => false,
    }
}

fn ends_at(point: &Value, side: &Side, n: u64) -> bool {
    if point.is_null() {
        side.complete && side.rows == n
    } else {
        side.rows > n && point.as_object().is_some_and(|m| m.len() == 2) && position(point)
    }
}

fn both(item: &Value, valid: fn(&Value) -> bool) -> bool {
    item.is_null() || (valid(&item["left"]) && valid(&item["right"]))
}

impl Report {
    fn covers(&self, item: &Value) -> bool {
        item.is_null()
            || (item
                .as_object()
                .is_some_and(|m| m.len() == 5 && m.contains_key("left") && m.contains_key("right"))
                && item["row"]
                    .as_u64()
                    .is_some_and(|n| (1..=self.aligned).contains(&n))
                && position(item)
                && item["left"] != item["right"])
    }

    fn aligned(&self, left: &Value, right: &Value) -> bool {
        let (a, b, n, f) = (&self.left, &self.right, self.aligned, &self.first);
        let count = a.rows.min(b.rows);
        if n > count
            || !self.covers(&f.decision)
            || !self.covers(&f.private)
            || !self.covers(&f.command)
            || !reported_decision(&f.decision, "left", left)
            || !reported_decision(&f.decision, "right", right)
            || !both(&f.command, command)
        {
            return false;
        }
        for (x, y) in [
            (&f.decision, &f.private),
            (&f.decision, &f.command),
            (&f.private, &f.command),
        ] {
            if !x.is_null()
                && !y.is_null()
                && x["row"] == y["row"]
                && (x["automatic"] != y["automatic"] || x["event"] != y["event"])
            {
                return false;
            }
        }
        if a.run == b.run
            && (a != b
                || n != count
                || !f.decision.is_null()
                || !f.private.is_null()
                || !f.command.is_null())
        {
            return false;
        }
        let end = &self.timeline;
        if a.input != b.input {
            return self.status == Status::DifferentInput && n == 0 && end.is_null();
        }
        let excess = (a.complete && a.rows < b.rows) || (b.complete && b.rows < a.rows);
        if n < count || excess {
            return self.status == Status::Misaligned
                && end.as_object().is_some_and(|m| {
                    m.len() == 3 && m.contains_key("left") && m.contains_key("right")
                })
                && end["row"].as_u64() == Some(n + 1)
                && end["left"] != end["right"]
                && ends_at(&end["left"], a, n)
                && ends_at(&end["right"], b, n);
        }
        let expected = if a.complete && b.complete {
            Status::Complete
        } else {
            Status::Prefix
        };
        self.status == expected && end.is_null()
    }
}

pub(super) fn verify(value: &Value, left: &Value, right: &Value) -> Result<()> {
    let report = Report::deserialize(value).map_err(|_| Failure::broken())?;
    if report.world == "paper"
        && left["project"] == report.project
        && (1..=i64::MAX as u64).contains(&report.read_version)
        && report.left.matches(left)
        && report.right.matches(right)
        && report.aligned(&left["plan"]["strategy"], &right["plan"]["strategy"])
        && (report.aligned == 0
            || first_difference(
                &left["plan"]["strategy"],
                &right["plan"]["strategy"],
                &report.first.private,
            ))
    {
        Ok(())
    } else {
        Err(Failure::broken())
    }
}

impl AsyncSession {
    pub(super) async fn comparison(&self, left: &Value, right: &Value) -> Result<Value> {
        commands(left)?;
        commands(right)?;
        if !self.comparison {
            return Err(Failure::at(
                "compare",
                "unsupported_capability",
                "Use a world with trace-compare@1.",
            )
            .with(json!({"port": FEATURE})));
        }
        let result = self
            .message(&json!({"op":"compare","world":"paper",
            "left":left["run"],"right":right["run"]}))
            .await?;
        verify(&result, left, right)?;
        Ok(result)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn side(run: &str) -> Value {
        json!({"run":run,"request_id":run,"action":"evaluate","graph":"g","input":"tape",
               "commands":"hypothetical","rows":2,"complete":true})
    }

    fn receipt(run: &str) -> Value {
        json!({"run":run,"request_id":run,"action":"evaluate","graph":"g",
               "project":"demo","world":"paper","plan":{"input":"tape","strategy":{"ir":3,"decision":{"op":"compose@1"}}}})
    }

    fn example() -> Value {
        let mut item = json!({"row":1,"automatic":false,
            "event":{"type":"quote","at":[0,1,2],"market":"X","session":"s","seq":1,"bid":4,"ask":8},
            "left":null,"right":["O8","new","X",4,1]});
        let command = item.clone();
        item["left"] = json!({"intent":"empty","market":"X","judged":true});
        item["right"] =
            json!({"intent":"bid","market":"X","judged":true,"partial":false,"bid":4,"lots":1});
        json!({"project":"demo","world":"paper","read_version":1,"left":side("a"),"right":side("b"),
               "status":"complete","aligned":2,"timeline":null,
               "first":{"decision":item,"command":command,"private":null}})
    }

    #[test]
    fn equal_decisions_still_require_valid_output_declarations_on_both_sides() {
        let mut report = example();
        report["first"]["decision"] = Value::Null;
        report["first"]["command"] = Value::Null;
        report["right"] = side("a");
        let mut original = receipt("a");
        original["plan"]["strategy"]["decision"]["outputs"] =
            json!([["basis", "ticks", ["ticks", 1]]]);
        let mut prefix = report.clone();
        prefix["status"] = json!("prefix");
        prefix["aligned"] = json!(0);
        for side in ["left", "right"] {
            prefix[side]["rows"] = json!(0);
            prefix[side]["complete"] = json!(false);
        }
        let mut other = receipt("b");
        other["plan"]["strategy"] = original["plan"]["strategy"].clone();
        other["plan"]["input"] = json!("other");
        let mut different = report.clone();
        different["right"] = side("b");
        different["right"]["input"] = json!("other");
        different["status"] = json!("different_input");
        different["aligned"] = json!(0);
        for (reply, right) in [
            (report, &original),
            (prefix, &original),
            (different, &other),
        ] {
            verify(&reply, &original, right).unwrap();
            for bad in [
                json!([{"basis":null,"ticks":null,"z":null}]),
                json!([]),
                json!([
                    ["basis", "ticks", ["ticks", 1]],
                    ["basis", "lots", ["lots", 1]]
                ]),
                json!([["basis", "ticks"]]),
                json!([["buy", "bool", ["bool", true]]]),
                json!([["basis", "price", ["ticks", 1]]]),
            ] {
                for side in [0, 1] {
                    let mut pair = [original.clone(), right.clone()];
                    pair[side]["plan"]["strategy"]["decision"]["outputs"] = bad.clone();
                    assert_eq!(
                        verify(&reply, &pair[0], &pair[1]).unwrap_err().error,
                        "invalid_response"
                    );
                }
            }
        }
    }

    #[test]
    fn rejects_unbound_results_and_ill_typed_records() {
        let (a, b) = (receipt("a"), receipt("b"));
        let valid = example();
        verify(&valid, &a, &b).unwrap();
        for (path, malformed) in [
            ("/project", json!("other")),
            ("/read_version", json!(0)),
            ("/world", json!("other")),
            ("/left/run", json!("b")),
            ("/right/graph", json!("g2")),
            ("/left/input", json!("tape2")),
            ("/right/commands", json!("simulated")),
            ("/right/rows", json!(0)),
            ("/status", json!("prefix")),
            ("/first/command/row", json!(3)),
            ("/first/decision/row", json!(0)),
            ("/first/decision/right/bid", json!(false)),
            ("/first/decision/right/partial", json!(1)),
            ("/first/decision/event/at", json!([2, 1, 3])),
            ("/first/decision/event/type", json!("trade")),
            ("/first/decision/event/bid", json!(9)),
            ("/first/decision/automatic", json!(true)),
            ("/first/decision/event/seq", json!(0)),
            ("/first/decision/event/seq", json!(2)),
            ("/first/decision/left/intent", json!("fill")),
            ("/first/private", json!({})),
            ("/first/command/right", json!(["O8", "new", "X"])),
            ("/first/command/right", json!(["O8", "new", "X", 4, 0])),
            ("/first/command/right", json!(["O8", "new", "X", 4, true])),
            ("/first/command/right", json!(["id", "cancel", "O8", 8])),
            ("/first/command/right", json!(["id", "fill", "X"])),
            ("/first/command/right", Value::Null),
        ] {
            let mut forged = valid.clone();
            *forged.pointer_mut(path).unwrap() = malformed;
            assert_eq!(
                verify(&forged, &a, &b).unwrap_err().error,
                "invalid_response",
                "{path}"
            );
        }
    }

    #[test]
    fn prefix_and_finished_side_have_different_boundaries() {
        let (a, b) = (receipt("a"), receipt("b"));
        let mut report = example();
        report["left"]["rows"] = json!(1);
        report["left"]["complete"] = json!(false);
        report["aligned"] = json!(1);
        report["status"] = json!("prefix");
        verify(&report, &a, &b).unwrap();
        report["left"]["complete"] = json!(true);
        assert!(verify(&report, &a, &b).is_err());
        report["status"] = json!("misaligned");
        report["timeline"] = json!({"row":2,"left":null,
            "right":{"automatic":true,"event":{"type":"timer","at":[3,3,3],"id":1}}});
        verify(&report, &a, &b).unwrap();
        report["timeline"]["row"] = json!(1);
        assert!(verify(&report, &a, &b).is_err());
    }
}
