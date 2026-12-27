use qmtl::{Lots, Result, Strategy, Ticks, full, lots, on, quote, state, ticks};

#[test]
fn edit_and_reopen_both_units_without_coercing_the_seed() -> Result<()> {
    let q = quote("X")?;
    let clip = state("clip", Lots(i64::MIN))?;
    let last = state("last", Ticks(i64::MAX))?;
    let original = on(&q).update(&clip, &lots(2)).emit(full([]))?;
    let both = original.add_update(&last, q.bid())?;
    let imported = Strategy::read(&both.export()?)?;
    let (prior, next) = imported.update_as::<Ticks>("last")?;
    assert_eq!(prior.initial(), Ticks(i64::MAX));
    assert_eq!(next, q.bid());
    let (held, size) = imported.update_as::<Lots>("clip")?;
    assert_eq!(held.initial(), Lots(i64::MIN));
    assert_eq!(size, lots(2));
    let updated = imported.replace_update(&held, held.value() + size)?;
    assert_eq!(updated.update_as::<Lots>("clip")?.1, clip.value() + lots(2));
    assert_eq!(updated.update_as::<Ticks>("last")?.1, q.bid());
    assert_eq!(Strategy::read(&updated.export()?)?, updated);
    Ok(())
}

#[test]
fn the_name_of_an_unread_slot_cannot_change_its_unit() -> Result<()> {
    let clip = state("clip", Lots(1))?;
    let wrong = state("clip", Ticks(1))?;
    let rule = on(&quote("X")?).update(&clip, &lots(2)).emit(full([]))?;
    let saved = rule.export()?;
    for err in [
        rule.update_for("clip").unwrap_err(),
        rule.update_as::<Ticks>("clip").unwrap_err(),
        rule.replace_update(&wrong, ticks(1)).unwrap_err(),
        rule.add_update(&state("last", Ticks(1))?, wrong.value())
            .unwrap_err(),
    ] {
        assert_eq!(err.error, "type_mismatch");
        assert_eq!(err.context.unwrap()["port"], "clip");
    }
    assert_eq!(rule.export()?, saved);
    Ok(())
}
