//! Validate a bounded slice of the observation journal without replaying preceding pages.
use serde_json::Value;

fn number(v: &Value) -> Option<u64> {
    v.as_u64().filter(|&n| n <= i64::MAX as u64)
}

fn positive(v: &Value) -> Option<u64> {
    number(v).filter(|&n| n > 0)
}

// Compare exactly within the protocol's 32+32 decimal digits without rounding.
fn amount(value: &Value) -> Option<(usize, &str, &str)> {
    let text = value.as_str()?;
    let digits =
        |part: &str| (1..=32).contains(&part.len()) && part.bytes().all(|b| b.is_ascii_digit());
    let (units, tail) = match text.split_once('.') {
        Some((units, tail)) if digits(tail) => (units, tail.trim_end_matches('0')),
        None => (text, ""),
        _ => return None,
    };
    if !digits(units) {
        return None;
    }
    let units = units.trim_start_matches('0');
    (!units.is_empty() || !tail.is_empty()).then_some((units.len(), units, tail))
}

fn selection(v: &Value, symbol: &Value, connections: u64) -> Option<(u64, u64)> {
    let q = &v["quote"];
    let checked = number(&v["selected_us"])?;
    if v.as_object()?.len() != 8
        || q.as_object()?.len() != 6
        || q["s"] != *symbol
        || amount(&q["a"])? <= amount(&q["b"])?
        || positive(&v["connection"])? > connections
        || number(&v["received_us"])? > checked
    {
        return None;
    }
    amount(&q["A"])?;
    amount(&q["B"])?;
    positive(&v["generation"])?;
    positive(&v["owner_order"])?;
    crate::Id::parse(v["session"].as_str()?).ok()?;
    if !v.get("source_us")?.is_null() {
        number(&v["source_us"])?;
    }
    Some((number(&q["u"])?, checked))
}

fn decision(v: &Value) -> Option<()> {
    number(&v["update"])?;
    positive(&v["order"])?;
    let applied = number(&v["applied_us"])?;
    let done = number(&v["completed_us"])?;
    let expired = applied >= v["expires_us"].as_u64()?;
    let report = match v["outcome"].as_str()? {
        "wide" | "narrow" => false,
        "expired" => true,
        _ => return None,
    };
    (v.as_object()?.len() == 7
        && applied <= done
        && done <= number(&v["send_check_us"])?
        && expired == report)
        .then_some(())
}

fn interruption(v: &Value, symbol: &Value, connections: u64) -> Option<()> {
    let from = number(&v["from"])?;
    let through = match v.get("through")? {
        Value::Null => None,
        end => Some(number(end).filter(|&u| u >= from)?),
    };
    let at = number(&v["at_us"])?;
    let evidence = v.get("evidence")?;
    let skipped = v.get("skipped").map_or(Some(0), number)?;
    if v.as_object()?.len() != 5 + usize::from(v.get("skipped").is_some()) {
        return None;
    }
    match v["reason"].as_str()? {
        "source_conflict_market" | "source_session_changed" if skipped == 0 => {
            let (id, checked) = selection(evidence, symbol, connections)?;
            (id == from && checked <= at).then_some(())
        }
        "queue_overflow" if evidence.is_null() => {
            let end = through?;
            (skipped > 0 && skipped <= end - from + 1 && (skipped == 1) == (from == end))
                .then_some(())
        }
        "restart" | "permission_changed" | "disconnected" if evidence.is_null() && skipped == 0 => {
            Some(())
        }
        _ => None,
    }
}

pub(super) fn valid(row: &Value, symbol: &Value, connections: u64) -> bool {
    let v = &row["value"];
    match row["kind"].as_str() {
        Some("pick") => selection(v, symbol, connections).is_some(),
        Some("apply") => decision(v).is_some(),
        Some("hold") => interruption(v, symbol, connections).is_some(),
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn exact_prices_and_original_clocks_survive_a_hold() {
        let symbol = json!("BTCUSDT");
        let quote = json!({"s":symbol,"u":41,"b":"99.00000000000000000000000000000001",
            "a":"99.00000000000000000000000000000002","B":"1","A":"0.01"});
        let pick = json!({"quote":quote,"connection":2,"generation":1,"session":"binance-spot",
            "owner_order":1,"received_us":100,"selected_us":101,"source_us":null});
        assert_eq!(selection(&pick, &symbol, 2), Some((41, 101)));
        assert_eq!(selection(&pick, &symbol, 1), None);
        assert_eq!(selection(&pick, &json!("SOLUSDT"), 2), None);
        let mut hold = json!({"reason":"source_conflict_market","from":41,
            "through":41,"at_us":101,"evidence":pick});
        assert!(interruption(&hold, &symbol, 2).is_some());
        hold["at_us"] = json!(100);
        assert!(interruption(&hold, &symbol, 2).is_none());
        let mut overflow = json!({"reason":"queue_overflow","from":47,"through":52,
            "skipped":3,"at_us":123,"evidence":null});
        assert!(interruption(&overflow, &symbol, 2).is_some());
        overflow["skipped"] = json!(7);
        assert!(interruption(&overflow, &symbol, 2).is_none());
        let mut apply = json!({"update":41,"order":1,"applied_us":149,"completed_us":150,
            "send_check_us":151,"expires_us":150,"outcome":"wide"});
        assert!(decision(&apply).is_some());
        apply["applied_us"] = json!(150);
        assert!(decision(&apply).is_none());
        apply["outcome"] = json!("expired");
        assert!(decision(&apply).is_some());
        apply["send_check_us"] = json!(149);
        assert!(decision(&apply).is_none());
    }
}
