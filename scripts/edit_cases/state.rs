use qmtl::{Result, Strategy, choose, full, quote, state, ticks};

pub const NAMES: [&str; 2] = ["saved", "crowded"];

pub fn revise(input: &[u8], _: usize) -> Result<Vec<u8>> {
    let rule = Strategy::read(input)?;
    let x = quote("X")?;
    let (prev, old) = rule.update_for("previous")?;
    let prior = rule.output_for("buy")?;
    let armed = state("armed", false)?;
    let strict = old.clone() & (x.ask() - x.bid()).ge(ticks(3));
    rule.add_update(&armed, prev.value() & old)?
        .replace_update(&prev, strict)?
        .with_output("buy", choose(armed.value(), prior, full([])))?
        .export()
}
