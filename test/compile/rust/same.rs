#![forbid(unsafe_code)]
mod scope {
    use std::marker::PhantomData;
    pub struct View<'c>(u64, i64, PhantomData<fn(&'c ()) -> &'c ()>);
    pub fn with_cut<R>(id: u64, ticks: i64, f: impl for<'c> FnOnce(View<'c>) -> R) -> R {
        f(View(id, ticks, PhantomData))
    }
    pub fn combine<'c>(x: &View<'c>, y: &View<'c>, z: &View<'c>) -> [u64; 3] {
        assert_eq!(x.1, y.1);
        [x.0, y.0, z.0]
    }
}
use scope::{combine, with_cut};
fn main() {
    let ids = with_cut(42, 5, |q42| with_cut(41, 5, |_q41| combine(&q42, &q42, &q42)));
    println!("{ids:?}");
}
