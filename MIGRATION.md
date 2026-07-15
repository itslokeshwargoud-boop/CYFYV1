# Migration Summary — Self-Hosted DeepSeek-R1 on Ollama

CyfyClaw now communicates **exclusively** with a self-hosted DeepSeek-R1 model
served by Ollama. No hosted inference provider (HuggingFace, OpenAI, DeepSeek
Cloud, Anthropic, Azure, OpenRouter, LiteLLM) is used anywhere.

## What changed

- **Transport target.** `DeepSeekService` (`backend/app/services/deepseek.py`)
  points at the Ollama OpenAI-compatible endpoint. Business logic (prompts,
  12-section output contract, reasoning suppression, streaming) is unchanged —
  only the transport configuration and readiness checks changed.
- **Configuration.** Defaults are now the Ollama server:
  `DEEPSEEK_BASE_URL=http://172.18.18.201:11434/v1`, `DEEPSEEK_MODEL=deepseek-r1:8b`,
  `DEEPSEEK_API_KEY=dummy` (never sent as an auth header).
- **No credential required.** `configured` no longer depends on a key; the
  `Authorization` header is sent only if a real (non-`dummy`) key is set.
- **Startup validation** (`app/main.py` lifespan). On boot the app probes
  Ollama `/api/tags` for reachability + model presence. With
  `DEEPSEEK_STARTUP_STRICT=true` (default) it refuses to start with a descriptive
  error; `false` starts in degraded mode.
- **New endpoint** `GET /health/llm` → `{provider, model, status, base_url, detail}`
  actively probing Ollama. `GET /health` remains a no-network liveness check.
- **Robustness.** Bounded retry/backoff on transient upstream failures
  (429/503, connect timeouts) before the first token; graceful, sanitized error
  event when Ollama is offline; structured DeepSeek-R1 logging.
- **Tests added** (`backend/tests/`, `requirements-dev.txt`): Ollama mocked; all
  pass.
- **Docs** (`README.md`, `.env.example`) rewritten for Ollama (pull, verify,
  change models). `docker-compose.yml` annotated for reaching the Ollama host.

## Files changed / added / removed

- Changed: `backend/app/config.py`, `backend/app/main.py`,
  `backend/app/services/deepseek.py`, `backend/app/api/routes_health.py`,
  `backend/app/schemas.py`, `.env.example`, `docker-compose.yml`, `README.md`.
- Added: `backend/tests/*`, `backend/requirements-dev.txt`, `backend/pytest.ini`,
  `MIGRATION.md`.
- Removed earlier (prior refactors): `providers.py`, `llm_client.py`,
  `orchestrator.py`, and all Kimi/Moonshot/dual-agent code.

## Validation checklist

- [x] App talks only to the Ollama server (`DEEPSEEK_BASE_URL`); no hosted
      provider in source (only negative/removal mentions remain in docs).
- [x] `DEEPSEEK_MODEL=deepseek-r1:8b`, `DEEPSEEK_BASE_URL=.../v1`, key optional.
- [x] `GET /health/llm` returns `{provider:"ollama", model, status, base_url}`.
- [x] Startup validation raises a descriptive error when strict and Ollama is
      unreachable / model missing; degraded start when non-strict.
- [x] Streaming preserved; retry/backoff + graceful offline failure + logging.
- [x] Backend compiles; **24/24 tests pass**; frontend `tsc` + `next build` pass.
- [x] Existing features preserved (analyze, prompt templates, detection library,
      multi-turn conversation).

## Verification limits

`/health/llm` and end-to-end inference could **not** be exercised against
`172.18.18.201` from the build environment (private IP, not routable here). On
your network, verify with:

```bash
curl http://172.18.18.201:11434/api/tags        # model list; expect deepseek-r1:8b
curl http://<backend-host>:8000/health/llm      # expect status: healthy
```
