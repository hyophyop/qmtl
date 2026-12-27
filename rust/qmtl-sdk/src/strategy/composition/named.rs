//! Named inputs for the same expressions as the typed operators.
use super::{Expr, Lots, Minutes, Result, Ticks, Unary, refusal};

/// The input and parameter types of a supported operation.
pub trait NamedOperation<I, P> {
    type Unit;
    #[doc(hidden)]
    fn bind(self, inputs: I, params: P) -> Result<Expr<Self::Unit>>;
}

/// Bind by name. Operand roles still matter for subtraction and comparison.
///
/// ```
/// use qmtl::{op, minutes, quote, RangeTicksV1, SubtractTicksV1};
/// let q = quote("X")?;
/// let spread = op(SubtractTicksV1, [("rhs", q.bid()), ("lhs", q.ask())], [])?;
/// assert_eq!(spread, q.ask() - q.bid());
/// let bars = minutes("X")?;
/// let width = op(RangeTicksV1, [("bars", bars.clone())], [("count", 30)])?;
/// assert_eq!(width, bars.closed(30)?.range_ticks());
/// # Ok::<(), qmtl::Failure>(())
/// ```
///
/// ```compile_fail
/// use qmtl::{op, lots, ticks, AddV1};
/// let _ = op(AddV1, [("lhs", ticks(3)), ("rhs", lots(2))], []);
/// ```
///
/// ```compile_fail
/// use qmtl::{op, lots, SubtractTicksV1};
/// let _ = op(SubtractTicksV1, [("lhs", lots(3)), ("rhs", lots(2))], []);
/// ```
///
/// ```compile_fail
/// use qmtl::{op, minutes, RangeTicksV1};
/// let _ = op(RangeTicksV1, [("bars", minutes("X").unwrap())], []);
/// ```
///
/// ```compile_fail
/// use qmtl::{op, ticks, SubtractTicksV1};
/// let _ = op(SubtractTicksV1, [("lhs", ticks(3))], []);
/// ```
pub fn op<I, P, R: NamedOperation<I, P>>(
    reference: R,
    inputs: I,
    params: P,
) -> Result<Expr<R::Unit>> {
    reference.bind(inputs, params)
}

type Binary<'a, T> = [(&'a str, Expr<T>); 2];
fn operands<T>(inputs: Binary<T>) -> Result<(Expr<T>, Expr<T>)> {
    match inputs {
        [("lhs", a), ("rhs", b)] | [("rhs", b), ("lhs", a)] => Ok((a, b)),
        [(name @ ("lhs" | "rhs"), _), (other, _)] if name == other => {
            Err(refusal("duplicate_port", name))
        }
        [("lhs" | "rhs", _), (other, _)] => Err(refusal("invalid_port", other)),
        [(name, _), _] => Err(refusal("invalid_port", name)),
    }
}

#[derive(Clone, Copy, Debug)]
pub struct SubtractTicksV1;
#[derive(Clone, Copy, Debug)]
pub struct AddV1;
#[derive(Clone, Copy, Debug)]
pub struct GeV1;
#[derive(Clone, Copy, Debug)]
pub struct LeV1;
#[derive(Clone, Copy, Debug)]
pub struct AndV1;
#[derive(Clone, Copy, Debug)]
pub struct RangeTicksV1;

/// Supply both the count and the inclusive age limit by name.
///
/// ```
/// use qmtl::{op, minutes, RangeTicksV2};
/// let bars = minutes("X")?;
/// let width = op(RangeTicksV2, [("bars", bars.clone())], [("max_age_ms", 62000), ("count", 2)])?;
/// assert_eq!(width, bars.closed(2)?.allow_previous(62000)?.range_ticks());
/// # Ok::<(), qmtl::Failure>(())
/// ```
///
/// ```compile_fail
/// use qmtl::{op, minutes, RangeTicksV2};
/// let _ = op(RangeTicksV2, [("bars", minutes("X").unwrap())], [("count", 2)]);
/// ```
#[derive(Clone, Copy, Debug)]
pub struct RangeTicksV2;

macro_rules! binary {
    ($reference:ty, $unit:ty, $result:ty, |$a:ident, $b:ident| $body:expr) => {
        impl NamedOperation<Binary<'_, $unit>, [(); 0]> for $reference {
            type Unit = $result;
            fn bind(self, inputs: Binary<$unit>, _: [(); 0]) -> Result<Expr<Self::Unit>> {
                let ($a, $b) = operands(inputs)?;
                Ok($body)
            }
        }
    };
}
binary!(SubtractTicksV1, Ticks, Ticks, |a, b| a - b);
binary!(AddV1, Ticks, Ticks, |a, b| a + b);
binary!(AddV1, Lots, Lots, |a, b| a + b);
binary!(GeV1, Ticks, bool, |a, b| a.ge(b));
binary!(GeV1, Lots, bool, |a, b| a.ge(b));
binary!(LeV1, Ticks, bool, |a, b| a.le(b));
binary!(LeV1, Lots, bool, |a, b| a.le(b));
binary!(AndV1, bool, bool, |a, b| a & b);

impl NamedOperation<[(&str, Minutes); 1], [(&str, usize); 1]> for RangeTicksV1 {
    type Unit = Ticks;
    fn bind(
        self,
        [(name, bars)]: [(&str, Minutes); 1],
        [(param, count)]: [(&str, usize); 1],
    ) -> Result<Expr<Ticks>> {
        if name != "bars" {
            return Err(refusal("invalid_port", name));
        }
        if param != "count" {
            return Err(refusal("invalid_port", param));
        }
        Ok(bars.closed(count)?.range_ticks())
    }
}

impl NamedOperation<[(&str, Minutes); 1], [(&str, u64); 2]> for RangeTicksV2 {
    type Unit = Ticks;
    fn bind(
        self,
        [(name, bars)]: [(&str, Minutes); 1],
        params: [(&str, u64); 2],
    ) -> Result<Expr<Ticks>> {
        if name != "bars" {
            return Err(refusal("invalid_port", name));
        }
        let (count, age) = match params {
            [("count", n), ("max_age_ms", ms)] | [("max_age_ms", ms), ("count", n)] => (n, ms),
            [(a @ ("count" | "max_age_ms"), _), (b, _)] if a == b => {
                return Err(refusal("duplicate_port", a));
            }
            [("count" | "max_age_ms", _), (other, _)] | [(other, _), _] => {
                return Err(refusal("invalid_port", other));
            }
        };
        let n = usize::try_from(count).map_err(|_| refusal("invalid_size", "count"))?;
        Ok(bars.closed(n)?.allow_previous(age)?.range_ticks())
    }
}

impl NamedOperation<[(&str, Expr<Ticks>); 1], [(); 0]> for &Unary<Ticks, Ticks> {
    type Unit = Ticks;
    fn bind(self, inputs: [(&str, Expr<Ticks>); 1], _: [(); 0]) -> Result<Expr<Ticks>> {
        let [("delta", arg)] = inputs else {
            return Err(refusal("invalid_port", "edge"));
        };
        Ok(self.apply(arg))
    }
}
