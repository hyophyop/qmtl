//! Independent data DAG declarations. Importing the library has no effects.
#![forbid(unsafe_code)]
mod graph;
pub use graph::{Dag, Field, InvalidTags, Tags};
mod session;
pub use session::{AsyncSession, Failure, Feed, Id, Mode, Reference, Run, Session, State};
mod wire;
pub use wire::decode_message;
