"""CyfyClaw API application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import routes_chat, routes_health, routes_templates
from app.config import get_settings, loaded_env_files
from app.core.errors import register_exception_handlers
from app.logging_config import configure_logging
from app.services.deepseek import DeepSeekService

logger = logging.getLogger("cyfyclaw")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Validate the self-hosted DeepSeek-R1 (Ollama) engine on startup.

    Confirms the Ollama server is reachable and the configured model is present.
    When DEEPSEEK_STARTUP_STRICT is true (default) a failure raises and prevents
    startup; otherwise the app starts in degraded mode and /api/analyze returns
    a clean error until Ollama is available.
    """
    settings = get_settings()
    engine = DeepSeekService(settings)
    result = await engine.health_check()

    if result["reachable"] and result["model_present"]:
        logger.info(
            "DeepSeek-R1 (Ollama) ready: model '%s' present at %s",
            settings.deepseek_model,
            settings.deepseek_base_url,
        )
    else:
        msg = (
            "Startup check for self-hosted DeepSeek-R1 failed: "
            f"{result['detail']} "
            f"(base_url={settings.deepseek_base_url}, model={settings.deepseek_model})"
        )
        if settings.deepseek_startup_strict:
            logger.error(msg)
            raise RuntimeError(
                msg
                + " — set DEEPSEEK_STARTUP_STRICT=false to start in degraded mode."
            )
        logger.warning("%s — starting in DEGRADED mode.", msg)

    yield


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="CyfyClaw API",
        version=__version__,
        description="AI Detection Engineering Platform for Enterprise SOCs.",
        docs_url="/docs",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    app.include_router(routes_health.router)
    app.include_router(routes_templates.router, prefix="/api")
    app.include_router(routes_chat.router, prefix="/api")

    env_files = loaded_env_files()
    if env_files:
        logger.info("Loaded environment from: %s", ", ".join(env_files))
    else:
        logger.info(
            "No .env file found; reading configuration from the process "
            "environment only (normal under Docker/systemd)."
        )
    logger.info("CORS allow_origins: %s", settings.cors_origins)
    logger.info(
        "DeepSeek-R1 engine (Ollama): model=%s base_url=%s",
        settings.deepseek_model,
        settings.deepseek_base_url,
    )

    return app


app = create_app()
