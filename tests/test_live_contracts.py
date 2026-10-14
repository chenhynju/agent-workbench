import json

import httpx
import pytest

from app.graph import build_graph, select_evidence


class StubClient:
    response = None

    def __init__(self, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def post(self, url, **kwargs):
        return self.response


@pytest.mark.parametrize(
    "name,ids,valid",
    [("evidence_search", ["E1"], True), ("shell", ["E1"], False), ("evidence_search", ["E9"], False)],
)
def test_tool_permission_boundary(monkeypatch, name, ids, valid):
    monkeypatch.setenv("MODEL_URL", "https://model.invalid/v1/chat/completions")
    monkeypatch.setenv("MODEL_KEY", "test")
    monkeypatch.setenv("MODEL_NAME", "test-model")
    monkeypatch.setattr("app.providers.httpx.Client", StubClient)
    StubClient.response = httpx.Response(
        200,
        request=httpx.Request("POST", "https://model.invalid"),
        json={
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {"function": {"name": name, "arguments": json.dumps({"evidence_ids": ids})}}
                        ]
                    }
                }
            ]
        },
    )
    evidence = [{"id": "E1", "title": "test", "text": "fact"}]
    if valid:
        assert select_evidence("topic", evidence) == evidence
    else:
        with pytest.raises(ValueError):
            select_evidence("topic", evidence)


def test_bounded_review_repair(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "business.db"))
    monkeypatch.setenv("AGENT_MODE", "live")
    from app.store import init

    init()
    counters = {"writer": 0, "review": 0}

    def model(role, payload, schema):
        if "Plan research" in role:
            return {"steps": ["Research"]}
        if "research writer" in role:
            counters["writer"] += 1
            return {
                "title": "Topic",
                "summary": "Report",
                "claims": [{"text": "Fact", "evidence_ids": ["E1"]}],
                "limitations": [],
            }
        counters["review"] += 1
        return {"accepted": counters["review"] > 1, "feedback": "Revise first draft"}

    monkeypatch.setattr("app.graph.model_json", model)
    monkeypatch.setattr("app.graph.select_evidence", lambda topic, evidence: evidence)
    graph, db = build_graph(str(tmp_path / "checkpoints.db"))
    try:
        result = graph.invoke(
            {
                "run_id": "test",
                "topic": "Topic",
                "evidence": [{"id": "E1", "title": "Source", "text": "Fact"}],
            },
            {"configurable": {"thread_id": "test"}},
        )
        assert result["__interrupt__"]
        assert counters == {"writer": 2, "review": 2}
    finally:
        db.close()


@pytest.mark.parametrize("value,expected", [("", {}), ("disabled", {"thinking": {"type": "disabled"}})])
def test_provider_thinking_options(monkeypatch, value, expected):
    from app.graph import model_options

    monkeypatch.setenv("MODEL_THINKING", value)
    assert model_options() == expected


def test_invalid_thinking_option(monkeypatch):
    from app.graph import model_options

    monkeypatch.setenv("MODEL_THINKING", "invalid")
    with pytest.raises(ValueError):
        model_options()
