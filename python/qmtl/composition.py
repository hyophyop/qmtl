"""Immutable, serializable recording programs. Private state belongs to one run."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from itertools import chain

from qmtl_runtime.operation_rules import Port, Spec
from qmtl_runtime.transport import IDENTIFIER, decode, encode, fields, identifier

from .expressions import (
    PORTS,
    Expr,
    Quote,
    State,
    bid,
    check_quantity,
    choose,
    full,
    inventory,
    lots,
    minutes,
    number,
    parse_expr,
    port,
    quote,
    refuse,
    require,
    sources,
    ticks,
)
from .operations import Operation


@dataclass(frozen=True, slots=True)
class Fill:
    market: str

    def __post_init__(self):
        identifier(self.market)


@dataclass(frozen=True, slots=True)
class Expiry:
    ttl_ms: int

    def __post_init__(self):
        if number(self.ttl_ms, "ttl_ms") <= 0:
            refuse("invalid_size", "ttl_ms")


def fill(market):
    return Fill(market)


def timer(ttl_ms):
    return Expiry(ttl_ms)


@dataclass(frozen=True, slots=True)
class Rule:
    source: Quote
    on_fill: bool = False
    expiry: Expiry | None = None
    updates: tuple[tuple[State, Expr], ...] = ()
    peer: Quote | None = None
    resets: tuple[str, ...] | None = None
    _per_input: bool = field(default=False, kw_only=True)
    outputs: tuple[tuple[str, Expr], ...] = field(default=(), kw_only=True)

    def __post_init__(self):
        if (
            not isinstance(self.source, Quote)
            or type(self.on_fill) is not bool
            or self.expiry is not None
            and not isinstance(self.expiry, Expiry)
        ):
            refuse("unsupported_trigger", "triggers")
        if type(self._per_input) is not bool or (self._per_input and self.peer is None):
            refuse("unsupported_alignment", "markets")
        if self.peer is not None and (
            not isinstance(self.peer, Quote)
            or self.peer == self.source
            or self.on_fill
            or self.expiry
        ):
            refuse("unsupported_alignment", "markets")
        if not isinstance(self.updates, tuple) or len(self.updates) > 32:
            refuse("buffer_limit", "updates")
        keys = set()
        for item in self.updates:
            if not isinstance(item, tuple) or len(item) != 2 or not isinstance(item[0], State):
                refuse("invalid_input", "updates")
            slot, value = item
            if slot.name in keys:
                refuse("conflicting_write", slot.name)
            keys.add(slot.name)
            require(value, slot.unit, slot.name)
        if not isinstance(self.outputs, tuple):
            refuse("invalid_port", "outputs")
        if len(self.outputs) > 32:
            refuse("buffer_limit", "outputs")
        if self.outputs:
            names = {"buy"}
            for item in self.outputs:
                if not isinstance(item, tuple) or len(item) != 2:
                    refuse("invalid_port", "outputs")
                key, expr = item
                if not isinstance(key, str) or not IDENTIFIER.fullmatch(key):
                    refuse("invalid_port", key if isinstance(key, str) else "outputs")
                if key in names:
                    refuse("conflicting_write", key)
                if not isinstance(expr, Expr) or expr.unit not in ("bool", "ticks", "lots"):
                    refuse("type_mismatch", key)
                names.add(key)
            object.__setattr__(self, "outputs", tuple(sorted(self.outputs)))
        if self.resets is not None:
            if not self.expiry:
                refuse("unsupported_trigger", "expiry")
            if not isinstance(self.resets, tuple) or not self.resets:
                refuse("invalid_port", "reset_on_expiry")
            selected = set()
            for name in self.resets:
                if not isinstance(name, str):
                    refuse("invalid_port", "reset_on_expiry")
                if name in selected:
                    refuse("conflicting_write", name)
                if name not in keys:
                    refuse("foreign_state", name)
                selected.add(name)
            object.__setattr__(self, "resets", tuple(sorted(selected)))

    @property
    def triggers(self):
        return ["quote"] + (["fill"] if self.on_fill else []) + (["timer"] if self.expiry else [])

    def _index(self, name: str) -> int:
        for i, (slot, _) in enumerate(self.updates):
            if slot.name == name:
                return i
        refuse("foreign_state", name)

    def update(self, slot, value):
        return replace(self, updates=(*self.updates, (slot, value)))

    def choose(self, guard, yes, no):
        return self.emit(choose(guard, yes, no))

    def _align(self, peer: Quote, *, per_input: bool):
        if self.peer is not None or not isinstance(peer, Quote):
            refuse("unsupported_alignment", "markets")
        return replace(self, peer=peer, _per_input=per_input)

    def aligned(self, peer: Quote):
        return self._align(peer, per_input=False)

    def aligned_inputs(self, peer: Quote):
        """Require a matching occurrence time only when reading this peer."""
        return self._align(peer, per_input=True)

    def observe(self, name: str, value: Expr):
        """Report a scalar result without writing state or requesting an order."""
        return replace(self, outputs=(*self.outputs, (name, value)))

    def handle(self, f, *, state, inputs, slots):
        if slots != ("buy",):
            refuse("unauthorized_effect", "buy")
        if not isinstance(f, Operation) or not isinstance(inputs, tuple) or len(inputs) != 2:
            refuse("type_mismatch", "handler")
        return self.emit(Handler(f.spec, state, *inputs))

    def emit(self, value):
        return Program(self, value)


def on(q, *events):
    if not isinstance(q, Quote):
        refuse("unsupported_trigger", "quote")
    extra = False
    expiry = None
    for event in events:
        if isinstance(event, Fill) and event.market != q.market:
            refuse("foreign_state", "inventory")
        if isinstance(event, Fill) and not extra:
            extra = True
        elif isinstance(event, Expiry) and expiry is None:
            expiry = event
        else:
            refuse("unsupported_trigger", "triggers")
    return Rule(q, extra, expiry)


@dataclass(frozen=True, slots=True)
class Handler:
    spec: Spec
    slot: State
    eligible: Expr
    price: Expr

    def __post_init__(self):
        if not isinstance(self.spec, Spec) or not isinstance(self.slot, State):
            refuse("type_mismatch", "handler")
        if self.slot.unit != "bool":
            refuse("type_mismatch", self.slot.name)
        self.spec.require(Port.HANDLER)
        require(self.eligible, "bool", "eligible")
        require(self.price, "ticks", "price")

    def walk(self):
        return chain(self.eligible.walk(), self.price.walk())

    def window(self, bars):
        return replace(self, eligible=self.eligible.window(bars), price=self.price.window(bars))

    def wire(self):
        return dict(
            op="handle@1",
            slot="buy",
            handler=self.spec.wire(),
            state=[self.slot.name, self.slot.initial],
            inputs=[self.eligible.wire(), self.price.wire()],
        )


@dataclass(frozen=True, slots=True)
class ClosedBar:
    """Read only the close of the confirmed revision delivered by this event."""

    market: str

    def __post_init__(self):
        identifier(self.market)

    @property
    def close(self):
        return Expr("read", f"{self.market}.close")

    def target(self, amount: Expr) -> Program:
        return Program(self, amount)


@dataclass(frozen=True, slots=True)
class EitherQuotes:
    """Each quote triggers a judgment, subject to both receive deadlines."""

    primary: Quote
    peer: Quote
    ttl_ms: int

    def __post_init__(self):
        if (
            not isinstance(self.primary, Quote)
            or not isinstance(self.peer, Quote)
            or self.peer == self.primary
        ):
            refuse("unsupported_alignment", "markets")
        if number(self.ttl_ms, "ttl_ms") <= 0:
            refuse("invalid_size", "ttl_ms")

    @property
    def market(self):
        return self.primary.market

    def choose(self, guard: Expr, yes: Expr, no: Expr) -> Program:
        return self.emit(choose(guard, yes, no))

    def emit(self, patch: Expr) -> Program:
        return Program(self, patch)


def closed_bar(market: str) -> ClosedBar:
    return ClosedBar(market)


def on_either(primary: Quote, peer: Quote, *, ttl_ms: int) -> EitherQuotes:
    return EitherQuotes(primary, peer, ttl_ms)


def _event_inputs(rule, value):
    if isinstance(rule, ClosedBar):
        require(value, "lots", "target")
        check_quantity(value, 0, "target")
        names = {rule.market}
        allowed = ("close",)
    else:
        require(value, "partial", "buy")
        names = {rule.market, rule.peer.market}
        allowed = ("ask", "bid")
    required = set()
    seen = set()
    for node in value.walk():
        if node.tag == "is_fill":
            refuse("unsupported_trigger", "fill")
        if node.tag == "previous":
            refuse("foreign_state", node.args[0])
        if node.tag == "read":
            name = node.args[0]
            market, _, field = name.partition(".")
            if market not in names or field not in allowed:
                refuse("invalid_port", name)
            # Expr already checked the read and the market names came from the rule.
            seen.add(market)
            required.add((name, *PORTS[field]))
    if seen != names:
        if isinstance(rule, ClosedBar):
            refuse("missing_port", rule.market + ".close")
        refuse("unsupported_alignment", "markets")
    return required


def _event_rule(markets, triggers, d):
    if d["op"] == "on_close@1":
        fields(d, {"op", "output"})
        if len(markets) != 1:
            refuse("unsupported_alignment", "markets")
        if triggers != ["bar"]:
            refuse("unsupported_trigger", "triggers")
        return closed_bar(markets[0]).target(parse_expr(d["output"], "target"))
    fields(d, {"op", "slot", "output", "ttl_ms"})
    if d["slot"] != "buy":
        refuse("unauthorized_effect", str(d["slot"]))
    if len(markets) != 2:
        refuse("unsupported_alignment", "markets")
    if triggers != ["quote"]:
        refuse("unsupported_trigger", "triggers")
    pair = on_either(quote(markets[0]), quote(markets[1]), ttl_ms=d["ttl_ms"])
    return pair.emit(parse_expr(d["output"], "buy"))


@dataclass(frozen=True, slots=True)
class Program:
    rule: Rule | ClosedBar | EitherQuotes
    output: Expr | Handler
    _shared: bool = field(default=False, kw_only=True)
    _inputs: tuple[tuple[str, str, str], ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        if type(self._shared) is not bool or (
            self._shared and (not isinstance(self.rule, Rule) or isinstance(self.output, Handler))
        ):
            refuse("unsupported_operation", "share_calls")
        inputs = (
            _event_inputs(self.rule, self.output)
            if isinstance(self.rule, (ClosedBar, EitherQuotes))
            else self._quote_inputs()
        )
        if "label" in self.markets():
            # Report the same expression site on local construction and import.
            if isinstance(self.rule, Rule):
                for slot, value in self.rule.updates:
                    parse_expr(value.wire(), slot.name)
                for key, value in self.rule.outputs:
                    parse_expr(value.wire(), key)
            if isinstance(self.output, Handler):
                parse_expr(self.output.eligible.wire(), "eligible")
                parse_expr(self.output.price.wire(), "price")
            else:
                site = "target" if isinstance(self.rule, ClosedBar) else "buy"
                parse_expr(self.output.wire(), site)
        object.__setattr__(self, "_inputs", tuple(sorted(inputs)))

    def _quote_inputs(self):
        if not isinstance(self.rule, Rule):
            refuse("invalid_input", "triggers")
        if isinstance(self.output, Handler):
            if self.rule.outputs:
                refuse("invalid_port", "outputs")
            if self.rule.updates:
                refuse("conflicting_write", self.output.slot.name)
            if self.rule.triggers != ["quote"] or self.rule.peer:
                refuse("unsupported_trigger", "triggers")
            slots = {self.output.slot.name: self.output.slot.unit}
        else:
            require(self.output, "full", "buy")
            slots = {s.name: s.unit for s, _ in self.rule.updates}
        peer = self.rule.peer
        peer_consumed = False
        has_call = False
        required = set()
        for node in self._walk(for_validation=True):
            if node.tag == "op":
                has_call = True
            if node.tag == "is_fill" and not self.rule.on_fill:
                refuse("unsupported_trigger", "fill")
            if node.tag == "previous":
                name = node.args[0]
                if name not in slots:
                    refuse("foreign_state", name)
                if slots[name] != node.unit:
                    refuse("type_mismatch", name)
            if node.tag == "read":
                name = node.args[0]
                market, _, field = name.partition(".")
                if field == "close":
                    refuse("invalid_port", name)
                # Expr checked the port on construction. Check its owner once here.
                required.add((name, *PORTS[field]))
                if market == self.market:
                    continue
                if self.rule._per_input and field == "minute":
                    refuse("invalid_port", name)
                if field == "inventory":
                    refuse("foreign_state", "inventory")
                if not peer or market != peer.market or field not in ("ask", "bid"):
                    refuse("unsupported_alignment", "markets")
                peer_consumed = True
            if peer and not self.rule._per_input and node.tag in ("rangeTicks@1", "rangeTicks@2"):
                refuse("unsupported_alignment", "markets")
        if self._shared and not has_call:
            refuse("missing_port", "edge")
        if peer and not peer_consumed:
            refuse("unsupported_alignment", "markets")
        return required

    @property
    def market(self):
        return self.rule.source.market if isinstance(self.rule, Rule) else self.rule.market

    def markets(self) -> tuple[str, ...]:
        """Ordered primary and optional peer, including roles with no direct reads."""
        if isinstance(self.rule, ClosedBar) or self.rule.peer is None:
            return (self.market,)
        return self.market, self.rule.peer.market

    def with_markets(self, primary: str, peer: str | None = None) -> Program:
        """Rebind input roles simultaneously without changing state or operation names."""
        old = self.markets()
        new = (primary,) if peer is None else (primary, peer)
        for name in new:
            identifier(name)
        if len(old) != len(new) or primary == peer:
            refuse("unsupported_alignment", "markets")
        if old == new:
            return self
        names = dict(zip(old, new, strict=True))
        reads = {}
        for key, _, _ in self._inputs:
            market, _, field = key.partition(".")
            reads[key] = Expr("read", names[market] + "." + field)

        def rebind(term: Expr) -> Expr:
            if term.tag == "read":
                return reads[term.args[0]]
            # A constant or previous-state read never depends on a market.
            if not term.depth:
                return term
            return Expr(term.tag, *(rebind(x) if isinstance(x, Expr) else x for x in term.args))

        if isinstance(self.rule, ClosedBar):
            rule = closed_bar(primary)
        elif isinstance(self.rule, EitherQuotes):
            rule = replace(self.rule, primary=quote(primary), peer=quote(peer))
        else:
            rule = replace(
                self.rule,
                source=quote(primary),
                peer=quote(peer) if peer is not None else None,
                updates=tuple((s, rebind(e)) for s, e in self.rule.updates),
                outputs=tuple((k, rebind(e)) for k, e in self.rule.outputs),
            )
        output = self.output
        if isinstance(output, Handler):
            output = replace(output, eligible=rebind(output.eligible), price=rebind(output.price))
        else:
            output = rebind(output)
        return replace(self, rule=rule, output=output)

    def expressions(self):
        return self._walk(for_validation=False)

    def _walk(self, *, for_validation: bool):
        yield from self.output.walk()
        if not isinstance(self.rule, Rule):
            return
        # Reusing the same immutable expression cannot add a port or a call
        # requirement. Public traversal still exposes every occurrence.
        seen = set()
        for _, expr in chain(self.rule.updates, self.rule.outputs):
            if for_validation:
                if expr.tag in ("bool", "ticks", "lots") or id(expr) in seen:
                    continue
                seen.add(id(expr))
            yield from expr.walk()

    def expand(self):
        return self

    def window(self, bars):
        if not any(
            x.tag in ("rangeTicks@1", "rangeTicks@2")
            for x in self._walk(for_validation=True)
        ):
            refuse("missing_port", "range.bars")
        updates = tuple((s, e.window(bars)) for s, e in self.rule.updates)
        outputs = tuple((k, e.window(bars)) for k, e in self.rule.outputs)
        rule = replace(self.rule, updates=updates, outputs=outputs)
        return replace(self, rule=rule, output=self.output.window(bars))

    def _editable(self, site: str) -> tuple[Rule, Expr]:
        if not isinstance(self.rule, Rule) or not isinstance(self.output, Expr):
            refuse("invalid_port", site)
        return self.rule, self.output

    def update_for(self, name: str) -> tuple[State, Expr]:
        """Return the private slot (including its initial value) and next-value expression."""
        rule, _ = self._editable("updates")
        return rule.updates[rule._index(identifier(name))]

    def add_update(self, slot: State, value: Expr) -> Program:
        """Add one write. Reusing an existing name is an error."""
        rule, _ = self._editable("updates")
        return replace(self, rule=rule.update(slot, value))

    def replace_update(self, slot: State, value: Expr) -> Program:
        """Replace the named initial value and write without adding an unknown slot."""
        rule, _ = self._editable("updates")
        if not isinstance(slot, State):
            refuse("invalid_input", "updates")
        i = rule._index(slot.name)
        if rule.updates[i][0].unit != slot.unit:
            refuse("type_mismatch", slot.name)
        updates = (*rule.updates[:i], (slot, value), *rule.updates[i + 1 :])
        return replace(self, rule=replace(rule, updates=updates))

    def output_for(self, name: str) -> Expr:
        """Return the whole managed buy output, including its empty branches."""
        _, output = self._editable("buy")
        if identifier(name) != "buy":
            refuse("unauthorized_effect", name)
        return output

    def with_output(self, name: str, value: Expr) -> Program:
        """Replace the whole managed output, rechecking its input dependencies."""
        self.output_for(name)
        return replace(self, output=require(value, "full", name))

    def with_condition(self, condition: Expr) -> Program:
        """Replace the top-level choice's condition and recheck its inputs."""
        if not isinstance(self.output, Expr) or self.output.tag != "choose":
            refuse("invalid_port", "choose.if")
        _, yes, no = self.output.args
        return replace(self, output=choose(condition, yes, no))

    def closed_target(self) -> tuple[ClosedBar, Expr]:
        """Return the confirmed bar and its entire target, including zero."""
        if not isinstance(self.rule, ClosedBar) or not isinstance(self.output, Expr):
            refuse("invalid_port", "target")
        return self.rule, self.output

    def either_change(self) -> tuple[EitherQuotes, Expr]:
        """Return both ordered quote sources, their deadline and the partial output."""
        if not isinstance(self.rule, EitherQuotes) or not isinstance(self.output, Expr):
            refuse("invalid_port", "buy")
        return self.rule, self.output

    def with_target_fallback(self, value: Expr) -> Program:
        """Keep the outer condition and its true target."""
        bar, target = self.closed_target()
        if target.tag != "choose":
            refuse("invalid_port", "target")
        guard, yes, _ = target.args
        return bar.target(choose(guard, yes, value))

    def offset_bids(self, offset: Expr) -> Program:
        """Shift each proposed price without turning a keep into a bid."""
        pair, change = self.either_change()
        require(offset, "ticks", "buy.price")

        def shift(node):
            if node.tag == "choose":
                guard, yes, no = node.args
                return choose(guard, shift(yes), shift(no))
            if node.tag == "partial_bid":
                slot, price, size = node.args
                return Expr(node.tag, slot, price + offset, size)
            return node

        return pair.emit(shift(change))

    def with_events(self, *events):
        if not isinstance(self.rule, Rule):
            refuse("unsupported_trigger", "triggers")
        changed = on(self.rule.source, *events)
        return replace(
            self, rule=replace(self.rule, on_fill=changed.on_fill, expiry=changed.expiry)
        )

    def share_calls(self) -> Program:
        """Use one result per identical registered expression and frozen event."""
        return replace(self, _shared=True)

    def separate_calls(self) -> Program:
        """Restore independent calls for each occurrence."""
        return replace(self, _shared=False)

    def reset_on_expiry(self, *names: str) -> Program:
        """Restore just these private slots when the current quote expires."""
        if not isinstance(self.rule, Rule) or isinstance(self.output, Handler):
            refuse("unsupported_trigger", "expiry")
        return replace(self, rule=replace(self.rule, resets=names))

    def wire(self):
        ports = [list(row) for row in self._inputs]
        if isinstance(self.rule, ClosedBar):
            return dict(
                ir=3,
                markets=[self.market],
                ports=ports,
                triggers=["bar"],
                decision=dict(op="on_close@1", output=self.output.wire()),
            )
        if isinstance(self.rule, EitherQuotes):
            return dict(
                ir=3,
                markets=[self.market, self.rule.peer.market],
                ports=ports,
                triggers=["quote"],
                decision=dict(
                    op="on_either@1", slot="buy", ttl_ms=self.rule.ttl_ms, output=self.output.wire()
                ),
            )
        d = (
            self.output.wire()
            if isinstance(self.output, Handler)
            else dict(
                op="compose@1",
                slot="buy",
                updates=sorted(s.assignment(v) for s, v in self.rule.updates),
                output=self.output.wire(),
            )
        )
        if self._shared:
            d["share_calls"] = "identical@1"
        if self.rule.expiry:
            d.update(ttl_ms=self.rule.expiry.ttl_ms, expiry=["invalidate", "withdraw"])
            if self.rule.resets:
                d["reset_on_expiry"] = list(self.rule.resets)
        if self.rule.peer:
            d["alignment"] = "same_time_inputs" if self.rule._per_input else "same_time"
        if self.rule.outputs:
            d["outputs"] = [[k, e.unit, e.wire()] for k, e in self.rule.outputs]
        return dict(
            ir=3,
            markets=list(self.markets()),
            ports=ports,
            triggers=self.rule.triggers,
            decision=d,
        )

    def export(self) -> bytes:
        return encode(self.wire())

    @classmethod
    def read(cls, payload: bytes) -> Program:
        if not isinstance(payload, bytes):
            refuse("invalid_input", "strategy")
        return cls._from_wire(decode(payload))

    @classmethod
    def _from_wire(cls, raw) -> Program:
        if not isinstance(raw, dict) or raw.get("ir") != 3:
            refuse("unsupported_schema", "ir")
        fields(raw, {"ir", "markets", "triggers", "ports", "decision"})
        markets = raw["markets"]
        if not isinstance(markets, list) or len(markets) not in (1, 2):
            refuse("unsupported_alignment", "markets")
        market = identifier(markets[0])
        d = raw["decision"]
        if not isinstance(d, dict):
            refuse("invalid_input", "decision")
        if "share_calls" in d and (d.get("op") != "compose@1" or d["share_calls"] != "identical@1"):
            refuse("unsupported_operation", "share_calls")
        if d.get("op") in ("on_close@1", "on_either@1"):
            result = _event_rule(markets, raw["triggers"], d)
            result._ports(raw["ports"])
            return result
        if d.get("op") == "handle@1":
            fields(d, {"op", "slot", "state", "handler", "inputs"})
        elif d.get("op") == "compose@1":
            fields(
                d,
                {"op", "slot", "output", "updates"},
                {"ttl_ms", "expiry", "alignment", "reset_on_expiry", "share_calls", "outputs"},
            )
        elif d.get("op") in ("target@1", "quotes@1", "cross@1"):
            refuse("unsupported_schema", "ir")
        else:
            refuse("unsupported_operation", "decision")
        if d["slot"] != "buy":
            refuse("unauthorized_effect", "buy")
        triggers = raw["triggers"]
        if not isinstance(triggers, list) or not all(isinstance(x, str) for x in triggers):
            refuse("unsupported_trigger", "triggers")
        expiry = None
        if "expiry" in d or "ttl_ms" in d:
            if d.get("expiry") != ["invalidate", "withdraw"] or "ttl_ms" not in d:
                refuse("unsupported_trigger", "expiry")
            expiry = timer(d["ttl_ms"])
        rule = Rule(quote(market), "fill" in triggers, expiry)
        if sorted(triggers) != sorted(rule.triggers):
            refuse("unsupported_trigger", "triggers")
        if len(markets) == 2 and d.get("alignment") == "same_time":
            rule = rule.aligned(quote(markets[1]))
        elif len(markets) == 2 and d.get("alignment") == "same_time_inputs":
            rule = rule.aligned_inputs(quote(markets[1]))
        elif len(markets) != 1 or "alignment" in d:
            refuse("unsupported_alignment", "markets")
        if d["op"] == "handle@1":
            if not all(isinstance(d[k], list) and len(d[k]) == 2 for k in ("state", "inputs")):
                refuse("invalid_input", "handler")
            ok, price = d["inputs"]
            result = rule.handle(
                Operation(Spec.read(d["handler"])),
                state=State(*d["state"]),
                inputs=(parse_expr(ok, "eligible"), parse_expr(price, "price")),
                slots=("buy",),
            )
        else:
            result = cls._compose(d, rule)
        result._ports(raw["ports"])
        return result

    @classmethod
    def _compose(cls, d, rule):
        if not isinstance(d["updates"], list) or len(d["updates"]) > 32:
            refuse("buffer_limit", "updates")
        updates = []
        for row in d["updates"]:
            if not isinstance(row, list) or len(row) != 3:
                refuse("invalid_input", "updates")
            k, initial, value = row
            updates.append((State.read(k, initial), parse_expr(value, k)))
        resets = None
        if "reset_on_expiry" in d:
            if not isinstance(d["reset_on_expiry"], list):
                refuse("invalid_port", "reset_on_expiry")
            resets = tuple(d["reset_on_expiry"])
        outputs = []
        if "outputs" in d:
            entries = d["outputs"]
            if not isinstance(entries, list) or not entries:
                refuse("invalid_port", "outputs")
            if len(entries) > 32:
                refuse("buffer_limit", "outputs")
            for row in entries:
                if not isinstance(row, list) or len(row) != 3 or not isinstance(row[0], str):
                    refuse("invalid_port", "outputs")
                key, unit, expr = row
                outputs.append((key, require(parse_expr(expr, key), unit, key)))
        if updates or resets is not None or outputs:
            rule = replace(rule, updates=tuple(updates), resets=resets, outputs=tuple(outputs))
        return cls(rule, parse_expr(d["output"], "buy"), _shared="share_calls" in d)

    def _ports(self, inputs):
        provided = sources(inputs)
        for name, (source, unit) in provided.items():
            _, expected, kind = port(name)
            if source != expected:
                refuse("invalid_port", name)
            if unit != kind:
                refuse("type_mismatch", name)
        mismatch = provided.keys() ^ {row[0] for row in self._inputs}
        if mismatch:
            refuse("invalid_port", min(mismatch))


def expanded(maker, bars=60):
    if maker.operation is not None:
        refuse("unsupported_operation", "filter")
    q = quote(maker.market)
    width = minutes(maker.market).closed(bars).range_ticks()
    ok = (
        (q.difference(maker.lhs, maker.rhs) >= ticks(maker.minimum))
        & (width <= ticks(maker.maximum))
        & (inventory(maker.market) + lots(maker.lots) <= lots(maker.ceiling))
    )
    rule = Rule(
        q, maker.ttl_ms is not None, timer(maker.ttl_ms) if maker.ttl_ms is not None else None
    )
    return rule.choose(ok, full(bid("buy", q.bid, lots(maker.lots))), full())
