#![forbid(unsafe_code)]
pub enum Action { Keep, Send, Revoke }
pub enum Plan { Hold, Submit, Stop }
pub fn transition(action: Action) -> Plan {
    match action {
        Action::Keep => Plan::Hold,
        Action::Send => Plan::Submit,
        Action::Revoke => Plan::Stop,
    }
}
