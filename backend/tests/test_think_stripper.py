"""Reasoning-suppression unit tests (pure functions, no network)."""

from app.services.deepseek import ThinkStripper, _extract_content


def test_strips_think_span_single_chunk():
    s = ThinkStripper()
    out = s.feed("<think>secret reasoning</think>Final answer")
    out += s.flush()
    assert out == "Final answer"


def test_strips_think_span_across_chunk_boundaries():
    s = ThinkStripper()
    parts = ["Hello <thi", "nk>hidden", " chain</thin", "k> world"]
    out = "".join(s.feed(p) for p in parts) + s.flush()
    assert "hidden" not in out
    assert out.strip() == "Hello  world".strip() or out == "Hello  world"


def test_passthrough_without_think():
    s = ThinkStripper()
    out = s.feed("plain text") + s.flush()
    assert out == "plain text"


def test_extract_content_reads_delta_content():
    chunk = '{"choices":[{"delta":{"content":"tok"}}]}'
    assert _extract_content(chunk) == "tok"


def test_extract_content_ignores_reasoning_field():
    # reasoning_content must never surface as visible output.
    chunk = '{"choices":[{"delta":{"reasoning_content":"cot","content":""}}]}'
    assert _extract_content(chunk) == ""


def test_extract_content_handles_malformed_json():
    assert _extract_content("not-json") == ""
