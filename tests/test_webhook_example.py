"""The sample receiver in examples/ accepts what the outbox worker signs, and nothing else."""

import importlib
import json


def test_sample_receiver_matches_the_worker(monkeypatch):
    from fastapi.testclient import TestClient

    from verity import outbox
    monkeypatch.setenv("WEBHOOK_SECRET", "s3cret")
    mod = importlib.reload(importlib.import_module("examples.webhook_receiver"))
    c = TestClient(mod.app)
    body = json.dumps({"event": "order.placed", "idempotency_key": "k1", "data": {}}).encode()
    h = {"X-Verity-Signature": outbox.sign(body, "s3cret"), "Idempotency-Key": "k1"}
    assert c.post("/verity", content=body, headers=h).json() == {"ok": True}
    assert c.post("/verity", content=body, headers=h).json()["duplicate"] is True
    assert c.post("/verity", content=body, headers=h | {"X-Verity-Signature": outbox.sign(body, "other")}).status_code == 401
