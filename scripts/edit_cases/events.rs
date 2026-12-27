use qmtl::{Expression, Primitive, Result, Strategy, lots, ticks};

pub const NAMES: [&str; 3] = ["A", "M", "registered"];

pub fn revise(input: &[u8], index: usize) -> Result<Vec<u8>> {
    let s = Strategy::read(input)?;
    match index {
        0 => s.with_target_fallback(lots(1)),
        1 => s.offset_bids(ticks(1)),
        _ => {
            use Expression::{Constant, Signal, Spread};
            s.with_filter(Spread.combine(
                Primitive::Subtract,
                Signal.combine(Primitive::Min, Constant(0)),
            ))
        }
    }?
    .export()
}
