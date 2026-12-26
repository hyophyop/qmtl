//! The same strategy definitions are shared across the recording and review examples.
use qmtl::{Expression, Failure, Primitive, Registration, Strategy};
use std::collections::BTreeMap;
pub fn declarations() -> Result<BTreeMap<&'static str, Strategy>, Failure> {
    let b1 = Strategy::quotes("X", 5, 12, 2, 1, Some(100))?;
    let penalty = Expression::Signal.combine(Primitive::Max, Expression::Constant(0));
    let edge = Expression::Spread.combine(Primitive::Subtract, penalty);
    Ok(BTreeMap::from([
        ("A", Strategy::target("X", 9, 8)?),
        ("B", Strategy::quotes("X", 5, 12, 2, 1, None)?),
        ("B1", b1.clone()),
        ("M", Strategy::cross("X", "Y", 2, 1, 100)?),
        (
            "registered",
            b1.with_operation(Registration::v1("netEdge", edge)?)?,
        ),
    ]))
}
