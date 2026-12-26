#![forbid(unsafe_code)]
pub enum Plan { Hold, Submit }
pub fn decide(ready: bool) -> Plan {
    if ready && std::env::var("QMTL_PROBE").as_deref() == Ok("1") { Plan::Submit } else { Plan::Hold }
}
fn main() {
    println!("{}", match decide(true) { Plan::Submit => "Submit", Plan::Hold => "Hold" });
}
