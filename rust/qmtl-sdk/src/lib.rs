//! Independent data DAG declarations. Importing the library has no effects.
#![forbid(unsafe_code)]
pub mod forecast;
mod market;
pub use market::{Binance, BookTicker, Market, Symbols};
mod graph;
pub use graph::{Dag, Field, InvalidTags, Tags};
mod session;
pub use session::authoring::{Data, DataRef, Plan, Stage, Submission, World, WorldRun};
pub use session::{AsyncSession, Failure, Feed, Id, Mode, Reference, Run, Session, State};
mod wire;
pub use wire::decode_message;

mod strategy;
pub use strategy::campaign::{Backfill, Campaign, Execution, Load, Recovery};
pub use strategy::composition::*;
pub use strategy::{
    Expression, Placement, Primitive, Recording, Registration, Strategy, Trial, TrialKind,
};
