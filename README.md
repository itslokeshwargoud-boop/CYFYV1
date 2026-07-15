# CyfyClaw

**AI Detection Engineering Platform for Enterprise SOCs.**

CyfyClaw helps SOC analysts and Detection Engineers optimize Datadog Security
Monitoring rules. Its single objective: **reduce false positives as much as
possible without reducing detection coverage.** It never recommends changes
merely to lower alert volume.

- **Frontend:** Next.js 14 (App Router) · TypeScript · Tailwind CSS · lucide-react · Framer Motion
- **Backend:** FastAPI · Pydantic v2 · httpx · Server-Sent Events streaming
- **Reasoning engine:** **DeepSeek-R1 on self-hosted Ollama** — the platform's
  single, exclusive AI model. The backend talks only to your Ollama server over
  its OpenAI-compatible API; nothing is hardcoded and no hosted inference
  provider (HuggingFace, OpenAI, DeepSeek Cloud, etc.) is used. There is no
  second model and no fallback.

---

## How it works

The backend sends your rule to DeepSeek-R1 with a system prompt that drives a
private, multi-stage detection-engineering review (intent → condition review →
realistic false positives → adversarial self-challenge → optimization → final
recommendation). DeepSeek-R1's chain-of-thought is stripped server-side, so you
only ever see the final answer, formatted in 12 fixed sections:

1. Executive Summary · 2. Rule Purpose · 3. Detection Logic Review ·
4. MITRE ATT&CK Mapping · 5. False Positive Analysis · 6. Fine-Tuning
Recommendations · 7. Production-Ready Tuned Rule · 8. Engineering Explanation ·
9. Operational Impact · 10. Risks and Trade-offs · 11. Confidence Level ·
12. Final Recommendation

Section 11 includes an explicit numeric `Confidence Score: NN/100`.

> **Verify before deploying.** CyfyClaw is a decision-support tool. Every tuned
> rule should be reviewed by a human before it reaches production.

---

## Architecture

Every submitted rule is analysed by DeepSeek-R1 and streamed back token-by-token.

```
Application (frontend)
        │
        ▼
/api/analyze  (FastAPI)
        │
        ▼
DeepSeekService  →  Ollama (/v1/chat/completions)  →  DeepSeek-R1
```

**Streaming.** Rather than returning one blocking JSON blob, `/api/analyze`
streams Server-Sent Events so the answer fills in live:

```
data: {"type":"meta","content":""}
data: {"type":"token","content":"## 1. Executive Summary…"}
data: {"type":"done","content":""}
```

If the request fails (Ollama unreachable, model missing), the stream emits an
`error` event with a user-safe message. Transient connection failures (HTTP
429/503, timeouts) are retried with backoff before the first token.

**Service implementation.** All streaming, reasoning suppression, retry/backoff,
health checks and error handling live in a single concrete class,
`DeepSeekService` (`backend/app/services/deepseek.py`). There is no base class,
abstraction layer or registry — by design, so the architecture cannot
accidentally grow a second model or reach a hosted provider. The model tag and
base URL come from the environment, so you can repoint at any Ollama host without
code changes.

**Readiness.** `GET /health` is a no-network liveness/config check;
`GET /health/llm` actively probes Ollama's `/api/tags` and reports
`{provider, model, status, base_url}`. On startup the app runs the same probe and
(by default) refuses to boot if Ollama is unreachable or the model is absent.

**This platform exclusively uses DeepSeek-R1 on self-hosted Ollama** as its
reasoning engine.

---

## Repository layout

```
cyfyclaw/
├── backend/                 # FastAPI service
│   ├── app/
│   │   ├── api/             # routes: health, templates, analyze
│   │   ├── core/            # error handlers
│   │   ├── services/        # deepseek (DeepSeekService), prompts,
│   │   │                    #   seed library
│   │   ├── config.py        # env-driven settings (nothing hardcoded)
│   │   ├── schemas.py       # Pydantic request/response models
│   │   └── main.py          # app factory + startup validation
│   ├── tests/               # pytest suite (Ollama mocked)
│   ├── Dockerfile
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/                # Next.js app
│   ├── app/                 # layout, page, globals.css
│   ├── components/          # Sidebar, ChatWorkspace, PromptBox, Markdown, …
│   ├── lib/                 # api client, zustand store, types
│   ├── Dockerfile
│   └── package.json
├── nginx/cyfyclaw.conf      # reverse proxy + SSE config for Ubuntu VPS
├── scripts/                 # dev.sh, smoke_test.sh
├── docker-compose.yml
├── .env.example
├── LICENSE
└── README.md
```

---

## 1. Environment variables

Copy `.env.example` to `.env` and fill it in. **Secrets live only in the backend
environment and are never exposed to the browser.**

| Variable | Where | Purpose |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | backend | Not needed for Ollama. Keep as `dummy` (never sent as an auth header). Set a real value only if you front Ollama with a secured proxy. |
| `DEEPSEEK_MODEL` | backend | Ollama model tag. Default `deepseek-r1:8b`. |
| `DEEPSEEK_BASE_URL` | backend | Ollama OpenAI-compatible API root; `/chat/completions` is appended automatically. `DEEPSEEK_API_URL` is accepted as an alias. Default `http://172.18.18.201:11434/v1`. |
| `DEEPSEEK_TEMPERATURE` / `DEEPSEEK_MAX_TOKENS` / `DEEPSEEK_TIMEOUT` | backend | Generation controls. `DEEPSEEK_TIMEOUT_SECONDS` is also accepted. |
| `DEEPSEEK_STARTUP_STRICT` | backend | Refuse to start if Ollama is unreachable / model missing (default `true`). Set `false` for degraded start. |
| `API_PORT`, `LOG_LEVEL`, `FRONTEND_URL` | backend | Server + CORS. |
| `NEXT_PUBLIC_API_BASE_URL` | frontend (build-time) | Where the browser reaches the API. Contains no secret. |

> **Migration note (self-hosted Ollama).** CyfyClaw now talks only to your
> Ollama server. Any hosted-provider settings (HuggingFace `HF_TOKEN`, OpenAI /
> Anthropic / OpenRouter / LiteLLM / Azure keys and base URLs) have no place
> here — delete them from your `.env`. The only AI settings are the three below.

### Running DeepSeek-R1 on Ollama

CyfyClaw expects DeepSeek-R1 to be served by [Ollama](https://ollama.com) at the
`DEEPSEEK_BASE_URL` you configure (default `http://172.18.18.201:11434/v1`).

```bash
# On the Ollama server
ollama pull deepseek-r1:8b       # pull the model tag CyfyClaw expects
ollama serve                     # if not already running as a service
```

Verify the server is up and the model is present:

```bash
curl http://172.18.18.201:11434/api/tags
# -> JSON listing installed models; "deepseek-r1:8b" must appear in "models".
```

On startup, the backend performs this same check automatically (reachability +
model presence). With `DEEPSEEK_STARTUP_STRICT=true` (default) it refuses to
start and logs a descriptive error if the server is unreachable or the model is
missing; set it to `false` to start in degraded mode instead.

### Changing the model later

Pull a different tag on the Ollama host and point `DEEPSEEK_MODEL` at it — no
code change:

```bash
ollama pull deepseek-r1:14b
# .env
DEEPSEEK_MODEL=deepseek-r1:14b
```

The engine remains DeepSeek-R1; only the tag/size changes. `DEEPSEEK_BASE_URL`
can target any Ollama host on your network.

### Reasoning suppression

DeepSeek-R1 "thinks" before answering, emitting chain-of-thought inline as
`<think>…</think>` or in a `reasoning_content` field. CyfyClaw strips inline
`<think>` spans and ignores separate reasoning fields, so users see **only the
final answer**.

---

## 2. Local setup (no Docker)

Requirements: **Python 3.11+** and **Node 20+**.

```bash
git clone <your-repo-url> cyfyclaw && cd cyfyclaw
cp .env.example .env          # then edit .env: set DEEPSEEK_BASE_URL to your Ollama server
./scripts/dev.sh              # starts backend :8000 and frontend :3000
```

Or run each side manually:

```bash
# Backend
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
set -a; . ../.env; set +a
uvicorn app.main:app --reload --port 8000
# API docs: http://localhost:8000/docs

# Frontend (new terminal)
cd frontend
npm install
echo "NEXT_PUBLIC_API_BASE_URL=http://localhost:8000" > .env.local
npm run dev
# App: http://localhost:3000
```

Smoke-test the backend: `./scripts/smoke_test.sh http://localhost:8000`

---

## 3. GitHub setup

```bash
cd cyfyclaw
git init
git add .
git commit -m "Initial commit: CyfyClaw"
git branch -M main
git remote add origin git@github.com:<you>/cyfyclaw.git
git push -u origin main
```

`.gitignore` already excludes `.env`, `node_modules/`, `.next/`, and virtualenvs.
**Never commit `.env`.**

---

## 4. Docker deployment (single host)

Requires Docker + the Docker Compose plugin.

```bash
cp .env.example .env    # set DEEPSEEK_BASE_URL (Ollama) + NEXT_PUBLIC_API_BASE_URL (public API URL)
docker compose up --build -d
# frontend :3000, backend :8000
docker compose logs -f
```

`NEXT_PUBLIC_API_BASE_URL` is **baked into the frontend at build time**. If you
change it, rebuild the frontend image (`docker compose build frontend`).

---

## 5. Backend deployment — Ubuntu VPS

```bash
# On the server (Ubuntu 22.04/24.04)
sudo apt update && sudo apt install -y docker.io docker-compose-plugin nginx
git clone <your-repo-url> cyfyclaw && cd cyfyclaw
cp .env.example .env      # set DEEPSEEK_BASE_URL (Ollama); set NEXT_PUBLIC_API_BASE_URL=https://your-domain
docker compose up --build -d
```

### Nginx + HTTPS

```bash
sudo cp nginx/cyfyclaw.conf /etc/nginx/sites-available/cyfyclaw.conf
# edit server_name to your domain
sudo ln -s /etc/nginx/sites-available/cyfyclaw.conf /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx

# TLS via Let's Encrypt
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d your-domain.example.com
```

The provided Nginx config disables proxy buffering on `/api` and `/health` so the
streaming (SSE) responses flush token-by-token. Because it serves the frontend
and proxies the API on one origin, CORS is not needed in this setup.

---

## 6. Frontend deployment — Vercel

The frontend deploys to Vercel as a standard Next.js project.

1. Push the repo to GitHub.
2. In Vercel → **New Project** → import the repo.
3. Set **Root Directory** to `frontend`.
4. Add environment variable **`NEXT_PUBLIC_API_BASE_URL`** = your public backend
   URL (e.g. `https://api.your-domain.com`).
5. Deploy.

The backend must be reachable over HTTPS from the browser, and its `FRONTEND_URL`
must include your Vercel origin (for CORS) — e.g.
`FRONTEND_URL=https://cyfyclaw.vercel.app`.

> There is no AI credential to protect (Ollama needs none). Keep the backend — and thus the Ollama server address — off the public frontend.

---

## 7. Vultr deployment

Vultr is a standard Ubuntu VPS target — the steps in **§5** apply as-is:

1. Deploy a Vultr Cloud Compute instance (Ubuntu 24.04, ≥2 GB RAM).
2. Point a DNS A record at the instance IP.
3. SSH in, install Docker + Nginx, clone the repo, set `.env`, `docker compose up -d`.
4. Configure `nginx/cyfyclaw.conf` and run certbot for HTTPS.

A common split is: **frontend on Vercel**, **backend on Vultr** (which reaches your Ollama server).

---

## 8. Production checklist

- [ ] `.env` is set on the backend host and **not** committed.
- [ ] Ollama server (`DEEPSEEK_BASE_URL`) is reachable from the backend host/container.
- [ ] `DEEPSEEK_MODEL` verified against the current provider list (no HTTP 404).
- [ ] `FRONTEND_URL` (CORS) lists every origin the browser will use.
- [ ] `NEXT_PUBLIC_API_BASE_URL` points at the public HTTPS API URL.
- [ ] TLS enabled (certbot) and HTTP→HTTPS redirect turned on in Nginx.
- [ ] `/health/llm` returns `"status":"healthy"` (Ollama reachable + model present).
- [ ] SSE streaming works end-to-end (buffering disabled at the proxy).
- [ ] Rate limiting / auth added at the proxy if exposed publicly (see note below).
- [ ] Container logs shipped to your SIEM.

---

## 9. Troubleshooting

| Symptom | Likely cause / fix |
| --- | --- |
| `/health/llm` shows `"unhealthy"` | Ollama unreachable or model missing. Check `DEEPSEEK_BASE_URL`, run `curl <base>/../api/tags`, and `ollama pull deepseek-r1:8b`. The `detail` field explains which. |
| Analyze shows an error | The model id/provider or key is wrong (see the error text). |
| Backend won't start (RuntimeError at boot) | Strict startup check failed — Ollama unreachable or model missing. Fix it, or set `DEEPSEEK_STARTUP_STRICT=false` to start degraded. |
| HTTP 404 from analyze | Model not present on Ollama — `ollama pull deepseek-r1:8b` and confirm `DEEPSEEK_MODEL` matches an `/api/tags` entry. |
| Analyze is slow / times out | DeepSeek-R1 on CPU can be slow; raise `DEEPSEEK_TIMEOUT`, or run Ollama on a GPU host. |
| Answer appears all at once, not streaming | Proxy is buffering — confirm `proxy_buffering off` on `/api`. |
| CORS error in browser console | Add the frontend origin to `FRONTEND_URL` and restart the backend. |
| Frontend can't reach API | `NEXT_PUBLIC_API_BASE_URL` wrong; rebuild the frontend after changing it. |
| Reasoning text (`<think>…`) leaks into output | Should be stripped server-side; if a provider streams reasoning in a non-standard field, open an issue. |

---

## Testing

The backend ships a pytest suite that mocks Ollama (no server required):

```bash
cd backend
pip install -r requirements-dev.txt
pytest
```

Coverage includes reasoning suppression, config defaults, the `DeepSeekService`
HTTP behaviour against a mocked `/v1/chat/completions` and `/api/tags`, the
`/health/llm` probe, the `/api/analyze` stream contract, and strict-vs-degraded
startup validation.

---

## Security notes

- No authentication is built in (by design — it opens straight into the
  workspace). **If you expose CyfyClaw publicly, add auth and rate limiting at the
  reverse proxy or in front of it.**
- The backend is the only component that holds the model credential.
- Uploaded/pasted rule content is sent to the configured model provider. Review
  that provider's data-handling terms against your data-classification policy
  before pasting sensitive detection logic or logs.

## License

MIT — see [LICENSE](./LICENSE).
# CYFYV1
