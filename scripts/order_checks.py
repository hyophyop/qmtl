"""Bound order previews through a packaged client. No account or venue state."""

import hashlib
import json

from .dispatch_cases import case


def exercise(client, ready):
    assert "order-preview@1" in ready["features"]
    data, want = case("order_plans")
    snapshot = data["snapshot"]
    partial = snapshot | data["partial"]
    intents = data["intents"]

    def read(cut, key, name, **params):
        intent = intents[key]
        result = client.call("preview_orders", snapshot=cut, intent=intent, **params)
        payload = json.dumps([cut, intent], sort_keys=True, separators=(",", ":")).encode()
        assert result == {**want[name], "binding": hashlib.sha256(payload).hexdigest()}
        return result

    initial = read(snapshot, "long", "long")
    assert read(snapshot, "long", "long", previous=initial["binding"]) == initial
    read(partial, "long", "long")
    read(snapshot | {"open": []}, "weight", "weight")
    read(snapshot, "limit", "limit")
    read(snapshot, "same", "keep")
    result = read(partial, "two", "two_after_fill")
    read(snapshot, "empty", "cancel")
    read(snapshot, "untouched", "keep")
    for i in range(len(data["versions"])):
        versions = snapshot["versions"].copy()
        versions[i] += 1
        client.call("preview_orders", snapshot=snapshot | {"versions": versions}, intent=intents["long"],
                    previous=initial["binding"], expect=want["stale"])
    client.call("preview_orders", snapshot=snapshot, intent={"kind": "market"}, expect=want["unsupported"])
    return result
