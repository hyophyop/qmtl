use qmtl::Result;

#[path = "../composition/named.rs"]
mod binding;

pub const NAMES: [&str; 2] = ["bars30", "bars60"];

pub fn revise(input: &[u8], _: usize) -> Result<Vec<u8>> {
    let count = std::str::from_utf8(input).unwrap().parse().unwrap();
    binding::named(count, false)?.export()
}
