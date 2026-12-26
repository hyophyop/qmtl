//! Run with either local PROJECT or connect PROFILE.
use qmtl::forecast::{
    Account, Feature, Limit, Model, Policy, Prediction, Quote, Series, Side, Size, Standing,
    Status, Study,
};
use qmtl::{Failure, Feed, Id, Reference, Session};
use serde_json::{Value, json};

fn study(session: &Session) -> Result<Value, Failure> {
    let source = Series::new("X", "demo", 1)?;
    let history = [
        Quote::new(1, 100, 101, 102, 100, 101)?,
        Quote::new(2, 150, 151, 152, 101, 103)?,
        Quote::new(3, 200, 201, 202, 100, 101)?,
        Quote::new(4, 250, 251, 252, 102, 105)?,
        Quote::new(5, 300, 301, 302, 103, 105)?,
        Quote::new(6, 350, 351, 352, 102, 103)?,
        Quote::new(7, 400, 401, 402, 101, 103)?,
        Quote::new(8, 450, 451, 452, 102, 105)?,
        Quote::new(9, 500, 501, 502, 100, 104)?,
        Quote::new(10, 550, 560, 575, 100, 105)?,
    ];
    let fit = Id::parse("example-fit")?;
    let forecast = Id::parse("example-forecast")?;
    let grade = Id::parse("example-grade")?;
    let trained = session.study(
        &fit,
        &Study::fit(&source, &history, 600, Feature::spread())?,
    )?;
    let limit = Limit::new(102, 640)?;
    let policy = Policy::new(1000, 3500, 6500, limit, Some(Size::new(1, 8)?))?;
    let pending = Standing::new(Status::Live, Side::Buy, 2, limit)?;
    let account = Account::new(605, 3, 5, 5, Some(pending))?;
    let now = Quote::new(11, 600, 602, 604, 103, 104)?;
    let input = Study::forecast(
        &source,
        &Model::from_run(&trained)?,
        now,
        610,
        &policy,
        &account,
    )?;
    let decided = session.study(&forecast, &input)?;
    let later = Quote::new(12, 650, 652, 655, 104, 105)?;
    let evaluation = Study::grade(&source, &Prediction::from_run(&decided)?, later, 660)?;
    session.study(&grade, &evaluation)?;
    let trace = |id| {
        session
            .trace(Reference::Request(id))
            .map(|run| run.into_value())
    };
    Ok(json!({"fit":trace(&fit)?,"forecast":trace(&forecast)?,"grade":trace(&grade)?}))
}

fn main() -> Result<(), Failure> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [mode, path] = args.as_slice() else {
        return Err(Failure::invalid());
    };
    let session = match mode.as_str() {
        "local" => Session::local(path, Feed::Guided)?,
        "connect" => Session::connect(path)?,
        _ => return Err(Failure::invalid()),
    };
    let result = study(&session)?;
    session.close()?;
    println!("{result}");
    Ok(())
}
