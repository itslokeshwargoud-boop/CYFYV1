"""DeepSeekService HTTP behaviour against a mocked Ollama server."""

import httpx
import respx

from app.config import Settings
from app.services.deepseek import DeepSeekService

TAGS = "http://172.18.18.201:11434/api/tags"
CHAT = "http://172.18.18.201:11434/v1/chat/completions"


def _svc(**over) -> DeepSeekService:
    return DeepSeekService(Settings(_env_file=None, **over))


def test_ollama_tags_url_strips_v1():
    assert _svc().ollama_tags_url == TAGS


def test_headers_omit_auth_for_dummy():
    assert "Authorization" not in _svc(DEEPSEEK_API_KEY="dummy")._headers()


def test_headers_include_auth_for_real_key():
    h = _svc(DEEPSEEK_API_KEY="s3cret")._headers()
    assert h.get("Authorization") == "Bearer s3cret"


@respx.mock
async def test_health_check_model_present():
    respx.get(TAGS).mock(
        return_value=httpx.Response(200, json={"models": [{"name": "deepseek-r1:8b"}]})
    )
    r = await _svc().health_check()
    assert r["reachable"] and r["model_present"]


@respx.mock
async def test_health_check_model_absent():
    respx.get(TAGS).mock(
        return_value=httpx.Response(200, json={"models": [{"name": "llama3:8b"}]})
    )
    r = await _svc().health_check()
    assert r["reachable"] and not r["model_present"]


@respx.mock
async def test_health_check_unreachable():
    respx.get(TAGS).mock(side_effect=httpx.ConnectError("refused"))
    r = await _svc().health_check()
    assert not r["reachable"] and not r["model_present"]


@respx.mock
async def test_stream_parses_and_strips_reasoning():
    body = (
        'data: {"choices":[{"delta":{"content":"<think>hidden"}}]}\n\n'
        'data: {"choices":[{"delta":{"content":"</think>Hello "}}]}\n\n'
        'data: {"choices":[{"delta":{"content":"world"}}]}\n\n'
        "data: [DONE]\n\n"
    )
    respx.post(CHAT).mock(return_value=httpx.Response(200, text=body))
    out = "".join([tok async for tok in _svc().stream([{"role": "user", "content": "hi"}])])
    assert "hidden" not in out
    assert out == "Hello world"
