#![forbid(unsafe_code)]
pub enum Plan { Hold, Submit }
pub fn decide(ready: bool) -> Plan {
    if ready && std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).is_ok_and(|t| t.as_secs() % 2 == 0) { Plan::Submit } else { Plan::Hold }
}
