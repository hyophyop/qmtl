//! Plan public Spot reception offline. Run with local PROJECT or connect PROFILE.
use qmtl::{Binance, Failure, Feed, Id, Reference, Session};
use serde_json::{Value, json};

fn plans(session: &Session) -> Result<Value, Failure> {
    let names = ["BTCUSDT", "ETHUSDT", "SOLUSDT"];
    let sources = [
        Binance::book_ticker("BTCUSDT"),
        Binance::book_ticker("BTCUSDT").connections(1)?,
        Binance::book_ticker("BTCUSDT").connections(4)?,
        Binance::book_ticker(names),
        Binance::book_ticker(names).connections(1)?,
        Binance::book_ticker(names).connections(4)?.shards(3)?,
    ];
    let mut results = vec![];
    for (i, source) in sources.into_iter().enumerate() {
        let request = Id::parse(&format!("market-example-{i}"))?;
        let plan = source.latest(1_000_000, 1)?;
        let reply = session.register_market(&request, &plan)?;
        let receipt = &reply.value()["receipt"];
        assert_eq!(
            session.lookup(Reference::Run(&reply.run))?.value()["receipt"],
            *receipt
        );
        results.push(json!({"plan":receipt["plan"],"graph":receipt["graph"],"active":reply.value()["progress"]["active"]}));
    }
    let first = Id::parse("market-example-0")?;
    let new = Binance::book_ticker("BTCUSDT")
        .connections(4)?
        .latest(1_000_000, 1)?;
    let conflict = session
        .register_market(&first, &new)
        .expect_err("changed topology must conflict");
    assert_eq!(conflict.error, "request_conflict");
    session.unsubscribe(Reference::Request(&first))?;
    let closed = session.resume(Reference::Request(&first))?;
    let history = session.market_history(Reference::Run(&closed.run), "BTCUSDT", 64, None)?;
    let page = &history.value()["progress"]["trace"]["page"];
    assert_eq!(page["rows"], json!([]));
    assert!(page["next"].is_null() && page["through"] == 0);
    let trail = session.trace(Reference::Request(&Id::parse("market-example-5")?))?;
    Ok(
        json!({"plans":results,"stopped":closed.value()["progress"]["state"],
              "trace":trail.value()["progress"]["trace"]["plan_version"]}),
    )
}

/// Print a stable historical cut, even if new observations arrive during the read.
fn history(session: &Session, request: &str, symbol: &str) -> Result<Value, Failure> {
    let id = Id::parse(request)?;
    let mut cursor = None;
    let mut rows = Vec::new();
    loop {
        let result = session.market_history(Reference::Request(&id), symbol, 2, cursor.as_ref())?;
        let page = &result.value()["progress"]["trace"]["page"];
        rows.extend_from_slice(page["rows"].as_array().ok_or_else(Failure::invalid)?);
        if page["next"].is_null() {
            return Ok(json!({"rows":rows,"digest":page["digest"],"through":page["through"]}));
        }
        cursor = Some(page["next"].clone());
    }
}

fn main() -> Result<(), Failure> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [mode, path, options @ ..] = args.as_slice() else {
        return Err(Failure::invalid());
    };
    let session = match mode.as_str() {
        "local" => Session::local(path, Feed::Guided)?,
        "connect" => Session::connect(path)?,
        _ => return Err(Failure::invalid()),
    };
    let output = match options {
        [] => plans(&session)?,
        [op, request, symbol] if op == "history" => history(&session, request, symbol)?,
        _ => return Err(Failure::invalid()),
    };
    session.close()?;
    println!("{output}");
    Ok(())
}
