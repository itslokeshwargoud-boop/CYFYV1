"""Centralized exception handling for the API."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.services.deepseek import DeepSeekError

logger = logging.getLogger("cyfyclaw.errors")


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DeepSeekError)
    async def _handle_deepseek_error(_: Request, exc: DeepSeekError) -> JSONResponse:
        # 502: we are a gateway to the upstream DeepSeek-R1 endpoint.
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    @app.exception_handler(Exception)
    async def _handle_unexpected(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "An unexpected internal error occurred."},
        )
