#![forbid(unsafe_code)]
pub enum Plan { Hold, Submit }
pub fn decide(ready: bool) -> Plan {
    if ready { Plan::Submit } else { panic!("blocked") }
}
