"""API-layer tests with the DeepSeek engine mocked (no network)."""

import json

import pytest
from fastapi.testclient import TestClient

import app.services.deepseek as deepseek_mod
from app.main import app


@pytest.fixture
def client():
    # Plain TestClient (no context manager) skips the lifespan startup probe.
    return TestClient(app)


def test_health_liveness(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["model"] == "DeepSeek-R1"
    assert body["status"] in {"healthy", "degraded"}


def test_health_llm_shape(client, monkeypatch):
    async def fake_health(self):
        return {"reachable": True, "model_present": True, "models": ["deepseek-r1:8b"], "detail": "ok"}

    monkeypatch.setattr(deepseek_mod.DeepSeekService, "health_check", fake_health)
    r = client.get("/health/llm")
    assert r.status_code == 200
    body = r.json()
    assert body == {
        "provider": "ollama",
        "model": "deepseek-r1:8b",
        "status": "healthy",
        "base_url": "http://172.18.18.201:11434/v1",
        "detail": "ok",
    }


def test_health_llm_unhealthy_when_unreachable(client, monkeypatch):
    async def fake_health(self):
        return {"reachable": False, "model_present": False, "models": [], "detail": "down"}

    monkeypatch.setattr(deepseek_mod.DeepSeekService, "health_check", fake_health)
    assert client.get("/health/llm").json()["status"] == "unhealthy"


def test_templates_and_detections(client):
    assert len(client.get("/api/templates").json()) > 0
    assert len(client.get("/api/detections").json()) > 0


def test_analyze_streams_tokens(client, monkeypatch):
    async def fake_stream(self, messages, *, temperature=None):
        for tok in ["## 1. ", "Executive ", "Summary"]:
            yield tok

    monkeypatch.setattr(deepseek_mod.DeepSeekService, "stream", fake_stream)
    with client.stream(
        "POST", "/api/analyze", json={"messages": [{"role": "user", "content": "rule"}]}
    ) as s:
        frames = [
            json.loads(l[5:].strip())
            for l in s.iter_lines()
            if l and l.startswith("data:")
        ]
    types = [f["type"] for f in frames]
    assert types[0] == "meta" and types[-1] == "done"
    assert "token" in types
    # One engine, one stream — no agent/reviewer/provider/model fields.
    assert {k for f in frames for k in f} == {"type", "content"}
    text = "".join(f["content"] for f in frames if f["type"] == "token")
    assert text == "## 1. Executive Summary"
