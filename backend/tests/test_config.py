"""Configuration defaults point at self-hosted Ollama."""

from app.config import Settings


def test_defaults_target_ollama():
    s = Settings(_env_file=None)
    assert s.deepseek_base_url == "http://172.18.18.201:11434/v1"
    assert s.deepseek_model == "deepseek-r1:8b"
    assert s.deepseek_api_key == "dummy"


def test_configured_needs_no_key():
    s = Settings(_env_file=None, DEEPSEEK_API_KEY="")
    # Ollama needs no credential — model + base_url are sufficient.
    assert s.deepseek_configured is True


def test_startup_strict_defaults_true():
    s = Settings(_env_file=None)
    assert s.deepseek_startup_strict is True


def test_base_url_alias_accepted():
    s = Settings(_env_file=None, DEEPSEEK_API_URL="http://10.0.0.5:11434/v1")
    assert s.deepseek_base_url == "http://10.0.0.5:11434/v1"
