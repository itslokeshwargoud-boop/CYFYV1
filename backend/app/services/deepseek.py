"""DeepSeek-R1 service — the platform's single, exclusive AI engine.

This module is intentionally concrete: there is one class, :class:`DeepSeekService`,
bound to DeepSeek-R1 running on a self-hosted Ollama server. There is no
abstraction layer, no base class to subclass, and no registry — the architecture
cannot accidentally grow a second model or reach a hosted inference provider.

Ollama exposes an OpenAI-compatible ``/v1/chat/completions`` API and requires no
credential, so the service targets the Ollama base URL directly. It also uses
Ollama's native ``/api/tags`` endpoint for reachability and model-presence
checks. It:

  * sends prompts and streams the answer,
  * suppresses DeepSeek-R1's chain-of-thought (inline ``<think>...</think>`` and
    separate ``reasoning`` / ``reasoning_content`` fields) so only the final
    answer is surfaced,
  * retries transient connection failures (HTTP 429/503, timeouts) with backoff
    BEFORE the first token — never mid-stream, so output is never duplicated,
  * sanitizes upstream errors into user-safe messages,
  * emits structured DeepSeek-R1 request/stream/error logs.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator

import httpx

from app.config import Settings

logger = logging.getLogger("cyfyclaw.deepseek")

_THINK_OPEN = "<think>"
_THINK_CLOSE = "</think>"

# Transient upstream statuses worth a bounded retry before streaming starts.
_RETRYABLE_STATUS = {429, 503}
_MAX_RETRIES = 2
_BACKOFF_BASE_SECONDS = 0.75


class DeepSeekError(RuntimeError):
    """Raised when DeepSeek-R1 cannot fulfill a request."""


class ThinkStripper:
    """Streaming state machine that removes <think>...</think> spans.

    Handles tags split across chunk boundaries by buffering only the small
    tail that could be the start of a partial tag.
    """

    def __init__(self) -> None:
        self._in_think = False
        self._buffer = ""

    def feed(self, text: str) -> str:
        """Consume a chunk; return the portion safe to emit to the user."""
        self._buffer += text
        out: list[str] = []

        while self._buffer:
            if self._in_think:
                idx = self._buffer.find(_THINK_CLOSE)
                if idx == -1:
                    self._buffer = self._buffer[-(len(_THINK_CLOSE) - 1):]
                    break
                self._buffer = self._buffer[idx + len(_THINK_CLOSE):]
                self._in_think = False
            else:
                idx = self._buffer.find(_THINK_OPEN)
                if idx == -1:
                    keep = len(_THINK_OPEN) - 1
                    if len(self._buffer) > keep:
                        out.append(self._buffer[:-keep] if keep else self._buffer)
                        self._buffer = self._buffer[-keep:] if keep else ""
                    break
                out.append(self._buffer[:idx])
                self._buffer = self._buffer[idx + len(_THINK_OPEN):]
                self._in_think = True

        return "".join(out)

    def flush(self) -> str:
        """Emit any remaining safe buffer at end of stream."""
        if self._in_think:
            return ""
        remaining, self._buffer = self._buffer, ""
        return remaining


class DeepSeekService:
    """CyfyClaw's DeepSeek-R1 reasoning engine (deepseek-ai/DeepSeek-R1)."""

    def __init__(self, settings: Settings) -> None:
        self._token = settings.deepseek_api_key
        self._model_id = settings.deepseek_model
        self._base_url = settings.deepseek_base_url
        self._temperature = settings.deepseek_temperature
        self._max_tokens = settings.deepseek_max_tokens
        self._timeout = settings.deepseek_timeout_seconds
        self._url = self._base_url.rstrip("/") + "/chat/completions"
        # Ollama's native endpoints (e.g. /api/tags) live at the server root, not
        # under /v1. Derive the root by stripping a trailing /v1 segment.
        self._ollama_root = re.sub(r"/v1/?$", "", self._base_url.rstrip("/"))

    @property
    def base_url(self) -> str:
        return self._base_url

    @property
    def ollama_tags_url(self) -> str:
        return self._ollama_root + "/api/tags"

    # ---- introspection ----
    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def configured(self) -> bool:
        # Ollama needs no credential — model + base URL are sufficient.
        return bool(self._model_id) and bool(self._base_url)

    def _model_matches(self, name: str) -> bool:
        """True if an Ollama tag name is our configured model.

        Exact match preferred; also tolerates an implicit ``:latest`` tag.
        """
        if name == self._model_id:
            return True
        if ":" not in self._model_id:
            return name.split(":", 1)[0] == self._model_id
        return False

    # ---- request construction ----
    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        # Self-hosted Ollama ignores auth; only send a bearer token if a real
        # (non-placeholder) key is configured, e.g. for a secured reverse proxy.
        if self._token and self._token.lower() != "dummy":
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    # ---- health / readiness ----
    async def health_check(self) -> dict:
        """Probe the Ollama server: reachability + model presence.

        Returns a dict: ``reachable``, ``model_present``, ``models`` (available
        tag names) and a human-readable ``detail``. Never raises.
        """
        url = self.ollama_tags_url
        try:
            async with httpx.AsyncClient(timeout=min(self._timeout, 10.0)) as client:
                resp = await client.get(url, headers=self._headers())
            if resp.status_code >= 400:
                return {
                    "reachable": True,
                    "model_present": False,
                    "models": [],
                    "detail": f"Ollama /api/tags returned HTTP {resp.status_code}.",
                }
            data = resp.json()
            names = [m.get("name", "") for m in data.get("models", [])]
            present = any(self._model_matches(n) for n in names)
            return {
                "reachable": True,
                "model_present": present,
                "models": names,
                "detail": (
                    "ok"
                    if present
                    else f"Model '{self._model_id}' not found. Available: {names}"
                ),
            }
        except (httpx.HTTPError, ValueError) as exc:
            return {
                "reachable": False,
                "model_present": False,
                "models": [],
                "detail": f"Cannot reach Ollama at {self._ollama_root}: {exc}",
            }

    def _payload(self, messages: list[dict], *, temperature: float | None) -> dict:
        return {
            "model": self._model_id,
            "messages": messages,
            "temperature": temperature if temperature is not None else self._temperature,
            "max_tokens": self._max_tokens,
            "stream": True,
        }

    async def stream(
        self, messages: list[dict], *, temperature: float | None = None
    ) -> AsyncIterator[str]:
        """Yield visible answer tokens as they arrive (reasoning suppressed)."""
        if not self.configured:
            raise DeepSeekError(
                "DeepSeek-R1 is not configured. Set DEEPSEEK_MODEL and "
                "DEEPSEEK_BASE_URL (your Ollama server) in the backend environment."
            )

        payload = self._payload(messages, temperature=temperature)
        stripper = ThinkStripper()
        logger.info("DeepSeek-R1 request started (model=%s)", self._model_id)

        emitted_chars = 0
        started = False

        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await self._open_stream_with_retry(client, payload)
                try:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode("utf-8", "replace")
                        logger.error(
                            "DeepSeek-R1 upstream %s: %s", resp.status_code, body[:500]
                        )
                        raise DeepSeekError(
                            _friendly_upstream_error(resp.status_code, body)
                        )

                    if not started:
                        logger.info("DeepSeek-R1 streaming started")
                        started = True

                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data = line[len("data:"):].strip()
                        if data == "[DONE]":
                            break
                        piece = _extract_content(data)
                        if piece:
                            emit = stripper.feed(piece)
                            if emit:
                                emitted_chars += len(emit)
                                yield emit
                finally:
                    await resp.aclose()

            tail = stripper.flush()
            if tail:
                emitted_chars += len(tail)
                yield tail

            # Basic token accounting. NOTE: this is a coarse ~chars/4 estimate,
            # not a real tokenizer count — treat it as indicative only.
            logger.info(
                "DeepSeek-R1 reasoning completed (%d chars, ~%d tokens est.)",
                emitted_chars,
                emitted_chars // 4,
            )

        except httpx.TimeoutException as exc:
            logger.warning("DeepSeek-R1 request failed: timeout")
            raise DeepSeekError(
                "DeepSeek-R1 timed out. Try again or reduce input size."
            ) from exc
        except httpx.HTTPError as exc:
            logger.warning("DeepSeek-R1 request failed: %s", exc)
            raise DeepSeekError(
                f"Network error contacting DeepSeek-R1: {exc}"
            ) from exc

    async def _open_stream_with_retry(
        self, client: httpx.AsyncClient, payload: dict
    ) -> httpx.Response:
        """Open the streaming response, retrying transient failures with backoff.

        Retries happen ONLY here, before any token is yielded, so a retry can
        never duplicate already-streamed output. Non-retryable statuses (e.g.
        401/404) are returned immediately for the caller to surface.
        """
        attempt = 0
        while True:
            try:
                req = client.build_request(
                    "POST", self._url, headers=self._headers(), json=payload
                )
                resp = await client.send(req, stream=True)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if attempt >= _MAX_RETRIES:
                    raise
                delay = _BACKOFF_BASE_SECONDS * (2 ** attempt)
                logger.warning(
                    "DeepSeek-R1 connect failed (%s); retry %d/%d in %.1fs",
                    exc, attempt + 1, _MAX_RETRIES, delay,
                )
                await asyncio.sleep(delay)
                attempt += 1
                continue

            if resp.status_code in _RETRYABLE_STATUS and attempt < _MAX_RETRIES:
                await resp.aclose()
                delay = _BACKOFF_BASE_SECONDS * (2 ** attempt)
                logger.warning(
                    "DeepSeek-R1 upstream %s; retry %d/%d in %.1fs",
                    resp.status_code, attempt + 1, _MAX_RETRIES, delay,
                )
                await asyncio.sleep(delay)
                attempt += 1
                continue

            return resp


def _extract_content(data: str) -> str:
    """Pull visible delta text from an SSE chunk, ignoring reasoning fields."""
    try:
        obj = json.loads(data)
    except json.JSONDecodeError:
        return ""
    choices = obj.get("choices") or []
    if not choices:
        return ""
    delta = choices[0].get("delta") or {}
    # `reasoning_content` / `reasoning` (DeepSeek-R1 chain-of-thought) are
    # intentionally ignored — only the final answer is surfaced.
    return delta.get("content") or ""


def _friendly_upstream_error(status: int, body: str) -> str:
    if status in (401, 403):
        return (
            "Authentication failed. Ollama itself needs no credential; if you "
            "front it with a secured proxy, set a matching DEEPSEEK_API_KEY."
        )
    if status == 404:
        return (
            "Model not found on the Ollama server. Pull it with "
            "'ollama pull deepseek-r1:8b' and confirm DEEPSEEK_MODEL matches a "
            "tag listed by /api/tags."
        )
    if status == 429:
        return "Rate limited by the model provider. Please retry shortly."
    if status == 503:
        return (
            "DeepSeek-R1 is warming up or temporarily unavailable (HTTP 503). "
            "Retry shortly."
        )
    return f"Model provider returned HTTP {status}."
