"""Health and readiness endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app import __version__
from app.config import Settings, get_settings
from app.schemas import HealthResponse, LLMHealthResponse
from app.services.deepseek import DeepSeekService

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse)
async def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Liveness + DeepSeek-R1 configuration readiness (no network call).

    `status` is "healthy" when DeepSeek-R1 is configured, else "degraded" (not a
    failure, so the container stays up and the UI can guide the operator). Use
    `/health/llm` for an active probe of the Ollama server.
    """
    configured = settings.deepseek_configured
    return HealthResponse(
        status="healthy" if configured else "degraded",
        model="DeepSeek-R1",
        configured=configured,
        version=__version__,
    )


@router.get("/health/llm", response_model=LLMHealthResponse)
async def health_llm(
    settings: Settings = Depends(get_settings),
) -> LLMHealthResponse:
    """Active probe of the self-hosted DeepSeek-R1 engine on Ollama.

    Contacts Ollama's `/api/tags` to confirm the server is reachable and the
    configured model is present. `status` is "healthy" only when both hold.
    """
    engine = DeepSeekService(settings)
    result = await engine.health_check()
    healthy = bool(result["reachable"]) and bool(result["model_present"])
    return LLMHealthResponse(
        provider="ollama",
        model=settings.deepseek_model,
        status="healthy" if healthy else "unhealthy",
        base_url=settings.deepseek_base_url,
        detail=str(result.get("detail", "")),
    )
