use qmtl::{
    AddV1, AndV1, Failure, GeV1, LeV1, RangeTicksV1, Strategy, SubtractTicksV1, bid, full,
    inventory, lots, minutes, on, op, quote, ticks,
};

pub fn named(count: usize, reverse: bool) -> Result<Strategy, Failure> {
    let q = quote("X")?;
    let (lhs, rhs) = if reverse {
        (q.bid(), q.ask())
    } else {
        (q.ask(), q.bid())
    };
    let spread = op(SubtractTicksV1, [("rhs", rhs), ("lhs", lhs)], [])?;
    let width = op(RangeTicksV1, [("bars", minutes("X")?)], [("count", count)])?;
    let held = op(AddV1, [("rhs", lots(1)), ("lhs", inventory("X")?)], [])?;
    let wide = op(GeV1, [("lhs", spread), ("rhs", ticks(5))], [])?;
    let calm = op(LeV1, [("rhs", ticks(12)), ("lhs", width)], [])?;
    let room = op(LeV1, [("lhs", held), ("rhs", lots(2))], [])?;
    let market = op(AndV1, [("rhs", calm), ("lhs", wide)], [])?;
    let ok = op(AndV1, [("lhs", market), ("rhs", room)], [])?;
    on(&q).choose(ok, full([bid("buy", q.bid(), lots(1))?]), full([]))
}
