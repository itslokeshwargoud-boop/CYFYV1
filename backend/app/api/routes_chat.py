"""Detection-engineering analysis endpoint (SSE streaming).

The single /api/analyze endpoint runs CyfyClaw's DeepSeek-R1 engine and streams
its answer as Server-Sent Events:

  {"type": "meta",  "content": ""}       # stream opened (lifecycle marker)
  {"type": "token", "content": <text>}   # streamed answer tokens
  {"type": "error", "content": <msg>}    # the request failed
  {"type": "done",  "content": ""}       # stream complete

There is one engine and one stream; each event carries only `{type, content}`.
DeepSeek-R1's internal chain-of-thought is suppressed; only the final answer is
streamed.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.config import Settings, get_settings
from app.schemas import AnalyzeRequest
from app.services.deepseek import DeepSeekError, DeepSeekService
from app.services.prompts import build_messages

logger = logging.getLogger("cyfyclaw.chat")
router = APIRouter(tags=["analysis"])


def _sse(event_type: str, content: str) -> str:
    """Serialize a Server-Sent Event line."""
    return f"data: {json.dumps({'type': event_type, 'content': content})}\n\n"


async def _event_stream(
    settings: Settings, request: AnalyzeRequest
) -> AsyncIterator[str]:
    history = [m.model_dump(mode="json") for m in request.messages]

    engine = DeepSeekService(settings)
    messages = build_messages(history)

    # Lifecycle marker: stream opened. Carries no payload beyond {type, content}.
    yield _sse("meta", "")

    try:
        async for token in engine.stream(messages, temperature=request.temperature):
            yield _sse("token", token)
    except DeepSeekError as exc:
        logger.warning("DeepSeek-R1 request failed: %s", exc)
        yield _sse("error", str(exc))
    except Exception:  # noqa: BLE001 - never leak internals to the client
        logger.exception("Unexpected error during analysis")
        yield _sse("error", "An unexpected error occurred.")

    yield _sse("done", "")


@router.post("/analyze")
async def analyze(
    request: AnalyzeRequest, settings: Settings = Depends(get_settings)
) -> StreamingResponse:
    """Run a DeepSeek-R1 detection-engineering analysis.

    Returns an SSE stream of `{type, content}` events.
    """
    return StreamingResponse(
        _event_stream(settings, request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
