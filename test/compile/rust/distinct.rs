#![forbid(unsafe_code)]
pub struct Permit(pub u64);
pub struct Command(pub Permit);
pub fn route(a: Permit, _b: Permit) -> (Command, Command) {
    (Command(a), Command(_b))
}
