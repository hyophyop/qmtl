#![forbid(unsafe_code)]
pub fn remaining(cap: i64, used: i64) -> i64 { cap - used + 1 }
