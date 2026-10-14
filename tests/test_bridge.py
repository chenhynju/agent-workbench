import base64
import hashlib
import hmac
import json
import time
import uuid

from fastapi.testclient import TestClient

from app.api import app
from app.graph import build_graph
from app.worker import tick

SECRET = "integration-shared-secret-more-than-32-characters"
BODY = {
    "topic": "Research reliability",
    "evidence": [{"id": "E1", "title": "Spec", "text": "Approval is required."}],
}


def signed(
    method, path, body=None, tenant="org-a", actor="writer", scopes=None, visibility="all", expires=None
):
    context = (
        base64.urlsafe_b64encode(
            json.dumps(
                {
                    "tenant": tenant,
                    "actor": actor,
                    "scopes": scopes
                    if scopes is not None
                    else ["agent:read", "agent:create", "agent:approve", "agent:manage"],
                    "visibility": visibility,
                    "request_key": "bridge-key-001",
                    "expires": expires or int(time.time()) + 60,
                    "nonce": str(uuid.uuid4()),
                }
            ).encode()
        )
        .decode()
        .rstrip("=")
    )
    content = json.dumps(body).encode() if body is not None else b""
    material = "\n".join([method, path, hashlib.sha256(content).hexdigest(), context])
    headers = {
        "x-agent-context": context,
        "x-agent-signature": hmac.new(SECRET.encode(), material.encode(), hashlib.sha256).hexdigest(),
        "Content-Type": "application/json",
        "Idempotency-Key": "bridge-key-001",
    }
    return {"headers": headers, "content": content}


def test_bridge_separation_version_tenant_and_replay(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "bridge.db"))
    monkeypatch.setenv("AGENT_AUTH_MODE", "bridge")
    monkeypatch.setenv("AGENT_BRIDGE_SECRET", SECRET)
    monkeypatch.setenv("AGENT_MODE", "demo")
    with TestClient(app) as client:
        assert client.get("/api/runs", headers={"Authorization": "Bearer anything"}).status_code == 401
        request = signed("POST", "/api/runs", BODY)
        response = client.request("POST", "/api/runs", **request)
        assert response.status_code == 202
        run_id = response.json()["id"]
        assert client.request("POST", "/api/runs", **request).status_code == 401
        path = f"/api/runs/{run_id}"
        assert client.request("GET", path, **signed("GET", path, tenant="org-b")).status_code == 404
        assert (
            client.request("GET", path, **signed("GET", path, actor="other", visibility="self")).status_code
            == 404
        )
        assert client.request("GET", path, **signed("GET", path, scopes=[])).status_code == 403
        assert (
            client.request("GET", path, **signed("GET", path, expires=int(time.time()) - 10)).status_code
            == 401
        )
        graph, db = build_graph(str(tmp_path / "checkpoints"))
        try:
            tick(graph)
            result = client.request("GET", path, **signed("GET", path)).json()
            decision = {"approved": True, "report_hash": result["report_hash"]}
            approve_path = path + "/decision"
            assert (
                client.request("POST", approve_path, **signed("POST", approve_path, decision)).status_code
                == 403
            )
            wrong = {**decision, "report_hash": "0" * 64}
            assert (
                client.request(
                    "POST", approve_path, **signed("POST", approve_path, wrong, actor="reviewer")
                ).status_code
                == 409
            )
            assert (
                client.request(
                    "POST", approve_path, **signed("POST", approve_path, decision, actor="reviewer")
                ).status_code
                == 200
            )
            tick(graph)
            result = client.request("GET", path, **signed("GET", path)).json()
            assert result["status"] == "completed"
            event = next(e for e in result["events"] if e["stage"] == "human_decision")
            assert json.loads(event["detail"])["actor"] == "reviewer"
        finally:
            db.close()


def test_body_tamper_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "bridge.db"))
    monkeypatch.setenv("AGENT_AUTH_MODE", "bridge")
    monkeypatch.setenv("AGENT_BRIDGE_SECRET", SECRET)
    with TestClient(app) as client:
        args = signed("POST", "/api/runs", BODY)
        args["content"] = json.dumps({**BODY, "topic": "Tampered input"}).encode()
        assert client.request("POST", "/api/runs", **args).status_code == 401


def test_idempotency_header_tamper_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_DB", str(tmp_path / "bridge-key.db"))
    monkeypatch.setenv("AGENT_AUTH_MODE", "bridge")
    monkeypatch.setenv("AGENT_BRIDGE_SECRET", SECRET)
    monkeypatch.setenv("AGENT_MODE", "demo")
    with TestClient(app) as client:
        request = signed("POST", "/api/runs", BODY)
        request["headers"]["Idempotency-Key"] = "modified-key-002"
        assert client.request("POST", "/api/runs", **request).status_code == 401
