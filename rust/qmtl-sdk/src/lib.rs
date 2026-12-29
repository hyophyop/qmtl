//! Independent data DAG declarations. Importing the library has no effects.
#![forbid(unsafe_code)]
pub mod forecast;
mod market;
pub use market::{Binance, BookTicker, Market, Symbols};
mod graph;
pub use graph::{Dag, Field, InvalidTags, Tags};
mod session;
pub use session::authoring::{Data, DataRef, Plan, Stage, Submission, World, WorldRun};
pub use session::{
    AsyncSession, Failure, Feed, Id, Mode, Reference, Run, RunReference, Session, State,
};
mod wire;
pub use wire::decode_message;

mod strategy;
/// Build a portable function. Only the checked expression is registered.
///
/// ```
/// use qmtl::{operation, Result, Ticks};
/// #[operation("desk.half", version = 1)]
/// fn half(x: Ticks) -> Result<Ticks> { Ok(Ticks(x.0.div_euclid(2))) }
/// assert_eq!(half.calculate(Ticks(-3)), Ticks(-2));
/// ```
///
/// ```compile_fail
/// use qmtl::{operation, Result, Ticks};
/// #[operation("desk.misround", version = 1)]
/// fn wrong(x: Ticks) -> Result<Ticks> { Ok(Ticks(x.0 / 2)) }
/// ```
///
/// ```compile_fail
/// use qmtl::{operation, Result, Ticks};
/// #[operation("desk.effect", version = 1)]
/// fn effect(x: Ticks) -> Result<Ticks> {
///     println!("extra effect");
///     Ok(Ticks(x.0.div_euclid(2)))
/// }
/// ```
///
/// ```compile_fail
/// use qmtl::{operation, Result, Ticks, Full};
/// #[operation("desk.extra", version = 1)]
/// fn extra(prev: bool, ok: bool, price: Ticks) -> Result<(bool, Full)> {
///     let wanted = if prev && ok { Full::bid("sell", price, 1)? } else { Full::empty() };
///     Ok((ok, wanted))
/// }
/// ```
///
/// A function with the same signature can change the answer. Use the constructors
/// from the SDK and the standard library, including when re-exporting them.
///
/// ```compile_fail,E0308
/// use qmtl::{operation, Result};
/// type Ticks = qmtl::Ticks;
/// fn Ticks(n: i64) -> Ticks { qmtl::Ticks(n + 1) }
/// #[operation("desk.half_edge", version = 1)]
/// fn half(x: Ticks) -> Result<Ticks> { Ok(Ticks(x.0.div_euclid(2))) }
/// ```
///
/// ```compile_fail,E0308
/// use qmtl::{operation, Result, Ticks};
/// fn Ok(x: Ticks) -> Result<Ticks> { Result::Ok(Ticks(x.0 + 2)) }
/// #[operation("desk.half_edge", version = 1)]
/// fn half(x: Ticks) -> Result<Ticks> { Ok(Ticks(x.0.div_euclid(2))) }
/// ```
///
/// Use the SDK order and observation types for both branches of a handler.
///
/// ```compile_fail,E0308
/// use qmtl::{operation, Result, Ticks};
/// struct Full(qmtl::Full);
/// impl Full {
///     fn bid(s: &str, p: Ticks, n: i64) -> Result<Self> { qmtl::Full::bid(s, p, n+1).map(Self) }
///     fn empty() -> Self { Self(qmtl::Full::empty()) }
/// }
/// #[operation("desk.confirm_bid", version = 1)]
/// fn confirm(prev: bool, ok: bool, px: Ticks) -> Result<(bool, Full)> {
///     let want = if prev && ok { Full::bid("buy", px, 1)? } else { Full::empty() };
///     Ok((ok, want))
/// }
/// ```
///
/// ```compile_fail,E0308
/// use qmtl::{operation, Full, Result, Ticks};
/// enum Observed<T> { Ready(T), Other }
/// #[operation("lab.watch", version = 1)]
/// fn watch(prev: bool, input: Observed<bool>, px: Ticks) -> Result<(bool, Full)> {
///     let Observed::Ready(ok) = input else { return Ok((false, Full::empty())); };
///     let want = if prev && ok { Full::bid("buy", px, 1)? } else { Full::empty() };
///     Ok((ok, want))
/// }
/// ```
///
/// An observed handler must make an explicit choice on a missing input.
///
/// ```compile_fail
/// use qmtl::{operation, Result, Ticks, Full, Observed};
/// #[operation("desk.retain", version = 1)]
/// fn retain(prev: bool, input: Observed<bool>, price: Ticks) -> Result<(bool, Full)> {
///     let Observed::Ready(ok) = input else { return Ok((prev, Full::empty())); };
///     let want = if prev && ok { Full::bid("buy", price, 1)? } else { Full::empty() };
///     Ok((ok, want))
/// }
/// ```
///
/// ```compile_fail
/// use qmtl::{Handler, Observed, Ticks};
/// fn ambiguous(handler: Handler<Observed<bool>>) {
///     handler.calculate(true, false, Ticks(4));
/// }
/// ```
pub use qmtl_operation::operation;
pub use strategy::campaign::{Backfill, Campaign, Execution, Load, Recovery};
pub use strategy::composition::*;
pub type Result<T, E = Failure> = std::result::Result<T, E>;
pub use strategy::{
    Expression, Placement, Primitive, Recording, Registration, Strategy, Trial, TrialKind,
};
