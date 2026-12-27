"""Independent ledger and clock for the quote/fill strategy authoring contract."""

import json
from dataclasses import dataclass, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "contracts/fixtures/reactions.json").read_bytes())
SOURCE, EXPECTED = FIXTURE["input"], FIXTURE["expected"]
RULE = SOURCE["declaration"]
SUCCESS = EXPECTED["rows"]


@dataclass(frozen=True)
class Frame:
    version: int = 0
    armed: bool = False
    cold: bool = True
    filled: bool = False
    inventory: int = SOURCE["inventory"]
    reserved: int = 0
    working: str | None = None
    cancel: str | None = None
    timer: tuple[int, int] | None = None
    fills: frozenset[str] = frozenset()
    head: int = SOURCE["first_order"]

    def record(self, intent, command=None):
        assert self.inventory + self.reserved <= SOURCE["capacity"]
        assert (self.working is None) == (self.reserved == 0)
        return self, [
            intent,
            self.version,
            self.armed,
            self.cold,
            self.filled,
            self.inventory,
            self.reserved,
            command,
        ]

    def clear(self, intent):
        if self.working is None or self.cancel:
            return self.record(intent)
        key = f"C{self.head}"
        post = replace(self, cancel=key, head=self.head + 1)
        return post.record(intent, [key, "cancel", self.working])


def apply(prior, event, reset):
    match event:
        case ["quote", t, seq, bid, ask]:
            frame = replace(
                prior,
                armed=ask - bid >= 5,
                cold=False,
                version=prior.version + 1,
                timer=(seq, t + 100),
            )
            if not prior.armed:
                return frame.clear("empty")
            if frame.working:
                return frame.record("bid")
            key = f"O{frame.head}"
            return replace(frame, reserved=2, working=key, head=frame.head + 1).record(
                "bid", [key, "new", "X", bid, 2]
            )
        case ["fill", _, key, ident, n]:
            assert key == prior.working
            if ident in prior.fills:
                return prior.record("duplicate")
            assert 0 < n < prior.reserved
            inventory = prior.inventory + n
            assert inventory >= 1
            frame = replace(
                prior,
                filled=True,
                inventory=inventory,
                reserved=prior.reserved - n,
                cold=False,
                fills=prior.fills | {ident},
                version=prior.version + 1,
            )
            return frame.clear("empty")
        case ["cancel_final", _, key, cumulative]:
            assert key == prior.cancel and 2 - prior.reserved == cumulative
            cleared = replace(prior, reserved=0, working=None, cancel=None)
            return cleared.record("confirmed")
        case ["advance", t] | ["timer", t, _]:
            if prior.timer is None or (len(event) == 3 and prior.timer[0] != event[2]):
                return prior.record("superseded" if len(event) == 3 else "no_trigger")
            if len(event) == 2 and t < prior.timer[1]:
                return prior.record("no_trigger")
            assert t == prior.timer[1]
            frame = replace(prior, timer=None)
            if reset:
                frame = replace(frame, armed=False, cold=True, version=prior.version + 1)
            return frame.clear("withdraw")
    raise AssertionError(event)


def replay(events, reset=True):
    frame = Frame()
    for event in events:
        if frame.timer and frame.timer[1] < event[1]:
            seq, end = frame.timer
            frame, row = apply(frame, ["timer", end, seq], reset)
            yield row
        frame, row = apply(frame, event, reset)
        yield row


def test_fill_uses_posted_inventory_and_expiry_only_resets_its_own_slots():
    assert RULE["triggers"] == ["quote", "fill", "timer"]
    d = RULE["decision"]
    assert d["ttl_ms"] == 100 and d["expiry"] == ["invalidate", "withdraw"]
    assert d["reset_on_expiry"] == ["armed", "cold"]
    assert {key: init for key, init, _ in d["updates"]} == {
        "armed": False,
        "cold": True,
        "filled": False,
    }
    assert d["output"][:2] == ["choose", ["is_fill"]]
    assert d["output"][2][:3] == [
        "choose",
        ["ge@1", ["read", "X.inventory"], ["lots", 1]],
        ["empty"],
    ]
    assert d["output"][3] == [
        "choose",
        ["previous", "armed"],
        ["bid", "buy", ["read", "X.bid"], ["lots", 2]],
        ["empty"],
    ]
    events = SOURCE["events"]
    assert list(replay(events)) == SUCCESS
    assert SUCCESS[SOURCE["stop_after"] - 1][0:5] == ["withdraw", 4, False, True, True]
    assert len([row for row in SUCCESS if row[-1]]) == 4
    assert EXPECTED["extra_commands"] == EXPECTED["live_orders"] == 0


def test_swap_same_time_rows_and_change_the_reset_independently():
    events = SOURCE["events"]
    assert [r[0] for r in SUCCESS[6:9]] == EXPECTED["expiry_first"]
    same = [events[i - 1] for i in SOURCE["same_time_order"]]
    assert {e[1] for e in same} == {110}
    alternate = [*events[:6], *same, *events[9:]]
    for name, rows in (("quote_first", replay(alternate)), ("no_reset", replay(events, False))):
        change = list(rows)[6:9]
        assert [r[0] for r in change] == EXPECTED[name]
        assert [r[1] for r in change] == EXPECTED[name + "_versions"]
        assert change[0 if name == "quote_first" else 2][-1] == ["O10", "new", "X", 4, 2]


def test_clock_past_due_inserts_a_single_earlier_expiry():
    events = SOURCE["events"]
    t = SOURCE["late_next_quote_ms"]
    future = ["quote", t, *events[8][2:]]
    rows = list(replay([*events[:6], future]))
    quote = events[1]
    assert quote[1] + 100 < t and len(rows) == 8
    assert rows == [*SUCCESS[:7], SUCCESS[8]]
    assert EXPECTED["automatic"] == dict(
        at_ms=quote[1] + 100, timer=quote[2], version=rows[6][1], next_intent=rows[7][0]
    )
