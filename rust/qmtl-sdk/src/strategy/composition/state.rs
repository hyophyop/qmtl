//! Literal initializers are distinct from expressions that sample a prior cut.
use super::{Expr, Id, Lots, Result, Ticks, refusal};
use serde_json::{Value, json};

#[derive(Clone, Copy, Eq, PartialEq)]
pub(crate) enum Seed {
    Flag(bool),
    Price(Ticks),
    Size(Lots),
}

impl Seed {
    pub(crate) fn read(site: &str, value: &Value) -> Result<Self> {
        let wrong = || refusal("type_mismatch", site);
        if let Some(flag) = value.as_bool() {
            return Ok(Self::Flag(flag));
        }
        let [Value::String(kind), Value::Number(n)] =
            value.as_array().ok_or_else(wrong)?.as_slice()
        else {
            return Err(wrong());
        };
        let number = || n.as_i64().ok_or_else(|| refusal("overflow", site));
        match kind.as_str() {
            "ticks" => Ok(Self::Price(Ticks(number()?))),
            "lots" => Ok(Self::Size(Lots(number()?))),
            _ => Err(wrong()),
        }
    }
}

mod sealed {
    use super::*;
    pub trait Storage: Copy {
        const UNIT: &'static str;
        fn parse(name: &str, value: &Value) -> Result<Self>;
        fn literal(self) -> Value;
        fn reference(name: &str) -> Value;
    }

    impl Storage for bool {
        const UNIT: &'static str = "bool";
        fn parse(name: &str, value: &Value) -> Result<Self> {
            match Seed::read(name, value)? {
                Seed::Flag(v) => Ok(v),
                _ => Err(refusal("type_mismatch", name)),
            }
        }
        fn literal(self) -> Value {
            self.into()
        }
        fn reference(name: &str) -> Value {
            json!(["previous", name])
        }
    }

    macro_rules! amount {
        ($unit:ty, $variant:ident, $tag:literal) => {
            impl Storage for $unit {
                const UNIT: &'static str = $tag;
                fn parse(name: &str, value: &Value) -> Result<Self> {
                    match Seed::read(name, value)? {
                        Seed::$variant(v) => Ok(v),
                        _ => Err(refusal("type_mismatch", name)),
                    }
                }
                fn literal(self) -> Value {
                    json!([$tag, self.0])
                }
                fn reference(name: &str) -> Value {
                    json!(["previous", name, $tag])
                }
            }
        };
    }
    amount!(Ticks, Price, "ticks");
    amount!(Lots, Size, "lots");
}

/// The three types that have a literal seed and may store a prior value.
pub trait StateUnit: sealed::Storage {}
impl StateUnit for bool {}
impl StateUnit for Ticks {}
impl StateUnit for Lots {}

/// A named slot. Its value always refers to the preceding event.
///
/// ```
/// use qmtl::{state, Ticks, lots, bid};
/// let last = state("last", Ticks(0))?;
/// let order = bid("buy", last.value(), lots(1))?;
/// # Ok::<(), qmtl::Failure>(())
/// ```
///
/// ```compile_fail
/// use qmtl::{state, ticks};
/// let _ = state("last", ticks(1));
/// ```
///
/// ```compile_fail,E0308
/// use qmtl::{state, Ticks, lots, on, quote};
/// let slot = state("last", Ticks(1)).unwrap();
/// let _ = on(&quote("X").unwrap()).update(&slot, &lots(1));
/// ```
#[derive(Clone, Debug)]
pub struct Previous<T = bool>(Id, T);

pub fn state<T: StateUnit>(name: &str, initial: T) -> Result<Previous<T>> {
    Ok(Previous(Id::parse(name)?, initial))
}

impl<T: StateUnit> Previous<T> {
    pub(super) fn read(key: Id, value: &Value) -> Result<Self> {
        let initial = T::parse(key.as_str(), value)?;
        Ok(Self(key, initial))
    }

    pub fn name(&self) -> &str {
        self.0.as_str()
    }

    pub fn initial(&self) -> T {
        self.1
    }

    pub fn value(&self) -> Expr<T> {
        Expr::new(T::reference(self.name()))
    }

    pub(super) fn assignment(&self, expression: Expr<T>) -> Value {
        Value::Array(vec![
            self.name().into(),
            self.initial().literal(),
            expression.0,
        ])
    }
}
