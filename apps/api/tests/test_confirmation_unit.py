from app.monitor.confirmation import digest


def test_confirmation_scope_digest_stable() -> None:
    scope = {"action": "batch_start", "merchant_id": "m1", "platforms": ["a", "b"], "runs": 3}
    assert digest(scope) == digest({**scope})
    assert digest(scope) != digest({**scope, "runs": 4})
