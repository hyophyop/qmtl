//! Time only the summary check on an already decoded reply.
use super::{comparison, first_result};
use serde_json::{Value, json};
use std::{env, fs, io::Write, time::Instant};

#[path = "summary_checked.rs"]
mod checked;
#[path = "summary_initial.rs"]
mod initial;
#[path = "summary_previous.rs"]
mod previous;
#[path = "summary_quote.rs"]
mod quote;

fn describe(mut times: Vec<u64>) -> Value {
    times.sort_unstable();
    let count = times.len();
    json!({
        "total_ns": times.iter().sum::<u64>(),
        "p50_ns": times[(count * 50).div_ceil(100)-1],
        "p95_ns": times[(count * 95).div_ceil(100)-1],
        "p99_ns": times[(count * 99).div_ceil(100)-1],
        "max_ns": times[count - 1],
    })
}

#[test]
fn summary_cost_on_fixed_replies() {
    let base = std::path::PathBuf::from(env::var_os("QMTL_SUMMARY_INPUT").unwrap());
    let inputs: Vec<Value> =
        serde_json::from_slice(&fs::read(base.join("payloads")).unwrap()).unwrap();
    let mut output = fs::File::create(base.join("costs.jsonl")).unwrap();
    let mut log = fs::File::create(base.join("log")).unwrap();
    type Check = fn(&Value, &Value) -> bool;
    let readers: [(&str, Check); 5] = [
        ("previous", previous::consistent),
        ("initial", initial::consistent),
        ("checked", checked::consistent),
        ("quote", quote::consistent),
        ("edges", first_result::consistent),
    ];
    for input in inputs {
        let progress = &input["progress"];
        let summary = &input["summary"];
        let case = &input["case"];
        let mut bad = summary.clone();
        bad["interval_ms"] = json!([-1, -1]);
        for (name, verify) in readers {
            assert!(verify(summary, progress));
            assert_eq!(verify(&bad, progress), name == "previous");
        }
        for reverse in [false, true] {
            let mut samples = readers.map(|_| Vec::new());
            let n = readers.len();
            for i in 0..5025 {
                for slot in 0..n {
                    let j = (i + if reverse { n - 1 - slot } else { slot }) % n;
                    let started = Instant::now();
                    assert!(readers[j].1(summary, progress));
                    writeln!(log, "{i} {j} {case}").unwrap();
                    log.flush().unwrap();
                    let elapsed = started.elapsed().as_nanos() as u64;
                    if i >= 25 {
                        samples[j].push(elapsed);
                    }
                }
            }
            let mut result = json!({"case":case,"reverse":reverse,"groups":5000,
                "rows":summary["rows"],"input_bytes":0,"output_bytes":0});
            for ((name, _), values) in readers.into_iter().zip(samples) {
                result[name] = describe(values);
            }
            writeln!(output, "{result}").unwrap();
        }
    }
}
