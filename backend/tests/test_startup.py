"""Startup validation: strict raises; non-strict starts degraded."""

import pytest
from fastapi.testclient import TestClient

import app.config as config_mod
import app.services.deepseek as deepseek_mod
from app.main import app


def _reload_settings(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    config_mod.get_settings.cache_clear()


def test_strict_startup_raises_when_unreachable(monkeypatch):
    async def down(self):
        return {"reachable": False, "model_present": False, "models": [], "detail": "conn refused"}

    monkeypatch.setattr(deepseek_mod.DeepSeekService, "health_check", down)
    _reload_settings(monkeypatch, DEEPSEEK_STARTUP_STRICT="true")

    with pytest.raises(RuntimeError):
        with TestClient(app):
            pass
    config_mod.get_settings.cache_clear()


def test_nonstrict_startup_starts_degraded(monkeypatch):
    async def down(self):
        return {"reachable": False, "model_present": False, "models": [], "detail": "conn refused"}

    monkeypatch.setattr(deepseek_mod.DeepSeekService, "health_check", down)
    _reload_settings(monkeypatch, DEEPSEEK_STARTUP_STRICT="false")

    with TestClient(app) as c:  # should NOT raise
        assert c.get("/health").status_code == 200
    config_mod.get_settings.cache_clear()
