import json
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from app.providers import (
    Profile,
    ProviderAuthenticationError,
    ProviderConfigurationError,
    completion,
    routing_snapshot,
)
from app.store import connection, init
from app.usage import BudgetExceeded, call_context, reserve, settle


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENT_DATABASE_URL", raising=False)
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "ledger.db"))
    init()
    return Profile(
        "default", "https://api.deepseek.com/chat/completions", "deepseek-flash", "disabled", "1", "2"
    )


def test_concurrent_budget_reservation_and_settlement(ledger, monkeypatch):
    monkeypatch.setenv("AGENT_MONTHLY_TOKEN_LIMIT", "1600")
    barrier = threading.Barrier(2)

    def call(index):
        barrier.wait()
        try:
            return reserve(
                {"run_id": f"run-{index}", "tenant": "org", "stage": "writer"}, ledger, {"max_tokens": 10}
            )
        except BudgetExceeded:
            return None

    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(call, [1, 2]))
    assert sum(x is not None for x in outcomes) == 1
    reservation = next(x for x in outcomes if x)
    settle(reservation, "succeeded", {"prompt_tokens": 100, "completion_tokens": 10})
    settle(reservation, "failed")  # A repeated settle cannot erase a paid call.
    with connection() as db:
        row = db.execute("SELECT * FROM model_calls").fetchone()
    assert row["charged_tokens"] == 110 and row["charged_micro_usd"] == 120
    assert row["status"] == "succeeded"


def test_unknown_usage_keeps_reservation(ledger):
    reservation = reserve({"run_id": "run", "tenant": "org"}, ledger, {"max_tokens": 10})
    settle(reservation, "uncertain", error="timeout")
    with connection() as db:
        row = db.execute("SELECT * FROM model_calls").fetchone()
    assert row["charged_tokens"] > 1000 and not row["usage_known"]


def test_missing_prices_with_money_limit_denied(ledger, monkeypatch):
    monkeypatch.setenv("AGENT_MONTHLY_BUDGET_USD", "5")
    unknown = Profile("default", ledger.url, ledger.model)
    with pytest.raises(BudgetExceeded):
        reserve({"run_id": "run", "tenant": "org"}, unknown, {"max_tokens": 10})


@pytest.mark.parametrize(
    "name,url,option",
    [
        ("default", "https://api.deepseek.com/chat/completions", {"thinking": {"type": "disabled"}}),
        (
            "qwen",
            "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
            {"enable_thinking": False},
        ),
        (
            "chatglm",
            "https://open.bigmodel.cn/api/paas/v4/chat/completions",
            {"thinking": {"type": "disabled"}},
        ),
    ],
)
def test_provider_payload_contracts(name, url, option, monkeypatch):
    from app import providers

    prefix = providers.PREFIXES[name]
    monkeypatch.setenv("MODEL_KEY" if name == "default" else prefix + "_API_KEY", "test-secret")
    profile = Profile(name, url, "contract-model", "disabled")
    token = call_context.set({"stage": "retrieve", "routing": {"retrieve": profile.snapshot()}})
    captured = {}

    class Client:
        def __init__(self, **kwargs):
            assert kwargs["follow_redirects"] is False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, endpoint, **kwargs):
            captured.update(kwargs["json"])
            return httpx.Response(
                200,
                request=httpx.Request("POST", endpoint),
                json={
                    "choices": [{"message": {"content": "{}"}}],
                    "usage": {"prompt_tokens": 2, "completion_tokens": 2},
                },
            )

    monkeypatch.setattr(providers.httpx, "Client", Client)
    try:
        completion({"max_tokens": 500})
        assert all(captured[k] == v for k, v in option.items())
        assert "test-secret" not in json.dumps(profile.snapshot())
    finally:
        call_context.reset(token)


def test_invalid_profile_denied_before_network(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "default")
    monkeypatch.setenv("MODEL_KEY", "test")
    monkeypatch.setenv("MODEL_URL", "https://127.0.0.1/chat/completions")
    monkeypatch.setenv("MODEL_NAME", "test")
    with pytest.raises(ProviderConfigurationError):
        routing_snapshot()


def test_auth_failure_is_sanitized(monkeypatch):
    from app import providers

    monkeypatch.setenv("MODEL_KEY", "do-not-leak")
    monkeypatch.setenv("MODEL_URL", "https://provider.example/chat/completions")
    monkeypatch.setenv("MODEL_NAME", "test")
    monkeypatch.setenv("MODEL_THINKING", "")

    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, endpoint, **kwargs):
            return httpx.Response(401, request=httpx.Request("POST", endpoint), json={"error": "do-not-leak"})

    monkeypatch.setattr(providers.httpx, "Client", Client)
    with pytest.raises(ProviderAuthenticationError) as error:
        completion({"max_tokens": 500})
    assert "do-not-leak" not in str(error.value)
