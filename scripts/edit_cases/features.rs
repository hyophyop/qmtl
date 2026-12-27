use qmtl::{Failure, Result, Strategy};

pub const NAMES: [&str; 3] = ["mixed", "names", "wide"];

pub fn revise(input: &[u8], _: usize) -> Result<Vec<u8>> {
    let details = Strategy::read(input)?.explain();
    serde_json::to_vec(&details["required_features"]).map_err(|_| Failure::invalid())
}
