"""Boundary and exact arithmetic checks for the isolated M13 decoders."""

import json
import struct
from dataclasses import replace
from decimal import Decimal, localcontext

import pytest
from qmtl_runtime.channel_codec import Channel, Full, Market, Projection, predict, spot
from qmtl_runtime.transport import LIMIT, Failure, decode

from scripts.channel_study import FIXTURE, message, study

DATA = json.loads(FIXTURE.read_text(), parse_float=Decimal)
INPUT = DATA["input"]
MARKET = Market(931, 2)
BINARY = bytes.fromhex(INPUT["binance"]["sbe_hex"]["41"])
JSON = message(INPUT["binance"]["json"]["41"]).encode()
TOP = message(INPUT["predict"]["top"][0]).encode()
FULL = message(INPUT["predict"]["full"][0]).encode()


def test_contract_outputs_are_independently_reconstructed():
    report = study()
    assert report["result"] == DATA["expected"]
    assert report["field_evidence"] == "unmeasured"
    for channel, costs in report["input_costs"].items():
        assert costs["count"] == {"sbe": 6, "json": 4, "top": 2, "full": 2}[channel]
        assert costs["bytes"] > 0
        for key in ("parse_ns", "normalize_ns", "copy_ns", "copied_bytes"):
            assert costs[key] is None


def test_json_and_exact_sbe_do_not_require_caller_decimal_precision():
    with localcontext() as ctx:
        ctx.prec = 1
        a, empty = spot(JSON, Channel.JSON, "BTCUSDT")
        b, at = spot(BINARY, Channel.SBE, "BTCUSDT")
        assert empty is None and at == 1700000000000041 and a == b
        assert a.bid == Decimal("99.90") and a.ask_size == Decimal("2.5")
        changed = bytearray(BINARY)
        struct.pack_into("<b", changed, 25, -17)
        struct.pack_into("<q", changed, 34, 1234567890123456789)
        row, _ = spot(bytes(changed), Channel.SBE, "BTCUSDT")
        assert row.bid_size == Decimal("12.34567890123456789")
        raw = TOP.replace(b"0.41,30", b"0.41,30.1234567890123456789")
        assert predict(raw, Channel.TOP, MARKET).bid.size == Decimal("30.1234567890123456789")


@pytest.mark.parametrize("offset", [0, 2, 4, 6, 24, 25, 58, 59])
def test_sbe_header_sentinel_and_scope_fail_closed(offset):
    raw = bytearray(BINARY)
    raw[offset] = 128
    with pytest.raises(Failure):
        spot(bytes(raw), Channel.SBE, "BTCUSDT")


def test_all_binary_truncations_trailing_bytes_and_wrong_types_are_rejected():
    for raw in [BINARY[:n] for n in range(len(BINARY))] + [
        BINARY + b"\0",
        JSON,
        None,
        b"x" * (LIMIT + 1),
    ]:
        with pytest.raises(Failure):
            spot(raw, Channel.SBE, "BTCUSDT")
    for offset in (8, 16, 26, 34, 42, 50):
        raw = bytearray(BINARY)
        struct.pack_into("<q", raw, offset, -1)
        with pytest.raises(Failure):
            spot(bytes(raw), Channel.SBE, "BTCUSDT")
    with pytest.raises(Failure, match="wrong_scope"):
        spot(JSON, Channel.JSON, "BTCUSD")
    with pytest.raises(Failure):
        spot(JSON.replace(b'"u":41', b'"u":41,"u":41'), Channel.JSON, "BTCUSDT")
    with pytest.raises(Failure):
        spot(JSON, Channel.TOP, "BTCUSDT")


@pytest.mark.parametrize(
    "invalid",
    [
        b"0",
        b"1",
        b"1.001",
        b"0.411",
        b"false",
        b"null",
        b'"0.41"',
        b"NaN",
        b"Infinity",
        b"-0.41",
        b"1e-90000000",
        b"1e999999999999999999999999999",
        b"0." + b"1" * 82,
    ],
)
def test_predict_levels_must_be_exact_binary_market_prices(invalid):
    with pytest.raises(Failure):
        predict(TOP.replace(b"0.41", invalid), Channel.TOP, MARKET)


def test_top_without_depth_or_inferred_timestamp_and_pending_not_added_to_book():
    raw = TOP.replace(b"[0.41,30]", b"null")
    book = predict(raw, Channel.TOP, MARKET)
    assert isinstance(book, Projection) and book.bid is None and book.ask.size == 10
    assert not hasattr(book, "source_us")
    pending = FULL.replace(b'"asks":[]', b'"asks":[[0.42,8]]')
    book = predict(pending, Channel.FULL, MARKET)
    assert isinstance(book, Full)
    assert book.pending.asks[0].size == 8 and book.projection.ask.size == 10
    assert book.levels.bids[1].size == 20
    assert book.source_us == 1700000000001000
    assert predict(TOP, Channel.TOP, MARKET) == book.projection
    with pytest.raises(Failure):
        decode(TOP)  # No weakening of the integer-only command protocol.


def test_last_settlement_is_its_own_evidence():
    last = b'{"id":"913","marketId":931,"price":"0.42","kind":"LIMIT","side":"Ask","outcome":"Yes"}'
    book = predict(TOP.replace(b"null", last), Channel.TOP, MARKET)
    assert book.last.id == "913" and book.last.price == Decimal("0.42")
    assert book.ask.size == 10
    with pytest.raises(Failure, match="wrong_scope"):
        predict(TOP.replace(b"null", last.replace(b"931", b"932")), Channel.TOP, MARKET)


@pytest.mark.parametrize(
    "a,b",
    [
        (b'"version":1', b'"version":2'),
        (b'"marketId":931', b'"marketId":931,"marketId":931'),
        (b"book/931", b"book/932"),
        (b'"type":"M"', b'"type":"R"'),
        (b'"marketId":931', b'"marketId":931.0'),
        (b'"version":1', b'"version":true'),
        (b"[0.40,20]", b"[0.41,1]"),
        (b"[0.40,20]", b"[0.50,1]"),
        (b"[0.45,7]", b"[0.32,7]"),
        (b"1700000000001", b"9223372036854776"),
        (b'"bids":[]', b'"bids":null'),
        (b'"asks":[]', b'"asks":[[0.43,0]]'),
        (b'"orderCount":4', b'"orderCount":-1'),
        (b"[0.41,30]", b"[0.41]"),
    ],
)
def test_wrong_topic_schema_scope_and_depth(a, b):
    assert a in FULL
    with pytest.raises(Failure):
        predict(FULL.replace(a, b), Channel.FULL, MARKET)


def test_precision_and_channel_are_bound_before_use():
    body = TOP.replace(b"0.41", b"0.411")
    assert predict(body, Channel.TOP, replace(MARKET, precision=3)).bid.price == Decimal(".411")
    with pytest.raises(Failure):
        predict(body, Channel.TOP, MARKET)
    with pytest.raises(Failure):
        predict(FULL, Channel.TOP, MARKET)
    with pytest.raises(Failure):
        predict(TOP, Channel.FULL, MARKET)
    with pytest.raises(Failure):
        predict(TOP, Channel.JSON, MARKET)
    with pytest.raises(Failure):
        Market(931, True)
