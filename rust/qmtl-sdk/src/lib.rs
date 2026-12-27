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
