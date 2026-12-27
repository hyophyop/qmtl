use qmtl::{Result, Strategy};

pub const NAMES: [&str; 2] = ["ordinary", "full"];

pub fn revise(input: &[u8], _: usize) -> Result<Vec<u8>> {
    Strategy::read(input)?.reset_on_expiry(["cold"])?.export()
}
