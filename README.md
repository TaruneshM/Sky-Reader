<h1 align="center">Sky Reader</h1>

<p align="center"><strong>Evidence-grounded agentic weather intelligence</strong></p>

<p align="center">
  Ask about current conditions, plan around a forecast, or compare two destinations.
  Sky Reader resolves places and local forecast windows, then checks weather claims against their sources before delivery.
</p>

<p align="center">
  <img alt="React 19" src="https://img.shields.io/badge/React-19-087EA4">
  <img alt="Python" src="https://img.shields.io/badge/Python-backend-3776AB">
  <img alt="FastAPI" src="https://img.shields.io/badge/API-FastAPI-007A70">
  <img alt="Open-Meteo" src="https://img.shields.io/badge/Weather-Open--Meteo-315F9D">
  <img alt="Neon PostgreSQL" src="https://img.shields.io/badge/Database-Neon%20Postgres%20%7C%20SQLite-00E599">
</p>

<p align="center">
  <a href="#architecture">Architecture</a> ·
  <a href="#multi-provider-llm-gateway">Provider gateway</a> ·
  <a href="#local-development">Quickstart</a> ·
  <a href="#testing-and-evaluation">Evaluation</a> ·
  <a href="#implementation-status">Status</a>
</p>

## Key capabilities

| Capability | What it supports |
| --- | --- |
| Weather chat and city lookup | Current observations, supported local forecast windows, and follow-ups that use confirmed context |
| Comparisons and planning | Supported destination pairs and relative time windows, with clothing, outdoor activity, and weather-risk guidance |
| Evidence and provenance | Claim statuses, supporting measurements, source information, and applicable risk findings in the workspace |
| Dual-engine persistence | Neon PostgreSQL on hosted deployments and SQLite for standalone development. Both persist sessions and scoped conversation state. |
| Atmospheric UI & Governance | Real-time animated atmospheric aurora background with dynamic floating currents, and accessible Terms & Conditions modal across auth, sidebar, and preferences |
| Account and guest workspaces | Scoped browser transcripts and server-side thread context with optimistic concurrency and revision checks |

## Why Sky Reader

Sky Reader uses a weather-specific planner to connect conversational questions to Open-Meteo measurements. It can answer supported requests directly from prepared facts, or use a language model to synthesize a more detailed explanation. It checks whether each answer is grounded and whether it covers the question before returning it.

The model gateway separates provider mechanics from weather planning and verification. Server configuration controls provider selection, and optional fallback shares a single request budget across providers.

## Architecture

React hosts the chat, city lookup, session controls, and audit views with a responsive atmospheric glass UI. FastAPI validates requests and exposes standalone weather, analysis, risk, and evidence routes. The chat agent coordinates the planner, weather service, evidence engine, and model gateway. Server-side state resides in Neon PostgreSQL on Vercel.

```mermaid
flowchart TB
    subgraph Client["Browser"]
        UI["React workspace"] <--> Local["Transcript and preferences"]
    end
    UI <--> API["FastAPI"]
    subgraph Server["Backend"]
        API <--> Threads["Authentication and thread services"]
        Threads <--> DB[("Neon PostgreSQL / SQLite")]
        API <--> Agent["Weather agent"]
        Agent <--> Planner["Request router and shared planner"]
        Planner <--> Weather["Weather service and TTL caches"]
        API -->|"Standalone weather routes"| Weather
        Agent <--> Evidence["Evidence engine and delivery checks"]
        Agent -->|"When synthesis is needed"| Gateway["LLM gateway"]
    end
    Weather <--> OM["Open-Meteo"]
    Gateway <--> Providers["Groq, Gemini, OpenRouter"]
```

## Request pipeline

The router extracts the intent, requested measurements, place, period, and relevant activity. The planner uses verified thread context for follow-ups. Typed geocoding distinguishes resolved, ambiguous, missing, and unavailable results, using explicit qualifiers and geocoder metadata to rank candidates. Weather lookups use confirmed coordinates and destination-local forecast windows. Geocoding, current weather, hourly forecasts, and daily forecasts have separate process-local caches.

The agent can render supported observations, forecasts, comparisons, and guidance deterministically. For model synthesis, it builds a compact evidence packet scoped to each destination and period, while retaining the original weather payload for verification.

```mermaid
flowchart TB
    Q["Question and trusted thread context"] --> P["Route and plan place, period, and intent"]
    P -->|"Unresolved or unsupported"| S["Clarification or safe limitation"]
    P -->|"Invalid request or typed provider failure"| X["API error"]
    P -->|"Resolved"| W["Fetch scoped weather and prepare evidence"]
    W -->|"Provider failure"| X
    W --> D{"Deterministic answer available?"}
    D -->|"Yes"| F["Render and verify facts and risks"]
    D -->|"Synthesis needed"| M["Send bounded evidence prompt via gateway"]
    M -->|"Terminal provider failure"| X
    M --> V["Audit draft, check completeness, and apply final gate"]
    F -->|"Verified"| R["Return answer and proof"]
    V -->|"Verified draft or recovery"| R
    V -->|"Unable to verify"| S
    R --> T["Commit applicable thread revision and render in React"]
    S --> T
```

## Multi-provider LLM gateway

| Provider | Adapter and controls | Verification status |
|---|---|---|
| Groq | Default adapter and default model `openai/gpt-oss-120b`. Existing SDK calls are normalized into bounded assistant messages. | One Stage 1.7D live synthesis passed. |
| Gemini | Google GenerateContent REST adapter. Tool state and supported thought signatures remain request-local and provider-specific. | Mocked adapter and fallback coverage. Live HTTP 404. |
| OpenRouter | Chat Completions REST adapter. Explicit free-model allowlist, zero prompt and completion price ceilings, and provider-side fallback disabled. | Mocked adapter and fallback coverage. Live HTTP 404. |

Provider selection is configured on the server or set explicitly by a backend caller. Fallback is off by default. Eligible failures include throttling, selected service errors, clear connection failures, and timeouts on the first replay-safe model turn. Authentication, malformed output, evidence rejection, and exhausted budgets do not trigger migration. Later tool turns and corrections remain pinned to the responding provider. Normal chat weather retrieval is planner-owned; tool schemas remain available to the injected executor compatibility path.

All model attempts share request-local token reservations, attempt counts, round and correction caps, and a monotonic model deadline. Reported usage reconciles estimates. Omitted usage remains unknown. See the [gateway configuration and limits](backend/llm_gateway/README.md).

```mermaid
flowchart TB
    A["Agent requests model synthesis"] --> R{"Server routing mode"}
    R -->|"Default or explicit selection"| P["Pin one provider"]
    R -->|"Opt-in fallback"| O["Build enabled priority list"]
    P --> B{"Shared attempt, token, and deadline budget"}
    O --> B
    B -->|"Exhausted"| E["Typed failure"]
    B -->|"Available"| D["Call selected adapter"]
    D -.- G["Groq SDK"]
    D -.- M["Gemini REST"]
    D -.- Z["OpenRouter REST, free-only controls"]
    D -->|"Success"| S["Normalize output and pin later turns"]
    D -->|"Failure"| F{"Replay-safe transient failure and next provider?"}
    F -->|"Yes, fallback enabled"| N["Rebuild from original context"]
    N --> B
    F -->|"No"| E
```

## Evidence verification and safety

The evidence engine represents observations, forecast points, and derived findings separately. Evidence items carry a city, period, units, source, and ID. The whole-draft audit checks extracted claims against those items. Completeness checks whether the supported claims cover the requested measurements, city, period, and relevant hazards or advice.

The final gate checks individual weather-shaped clauses, including statements the claim extractor may have missed. Stage 1.7E can establish an anchor from an audited explicit-city observation and use it for supported continuations such as humidity, apparent temperature, and wind. Inherited claims still require matching measurements, units, location, and time scope. Ambiguous cities, mixed observation and forecast scope, and unclassified prose constrain inheritance.

```mermaid
flowchart TB
    A["Model draft and trusted weather evidence"] --> B["Whole-draft audit and bounded correction if eligible"]
    B --> C{"Grounded draft covers the request?"}
    C -->|"No"| L["Safe limitation or audited deterministic comparison"]
    C -->|"Yes"| G{"Final clause-level evidence gate"}
    G -->|"Pass"| D["Audit delivered text and attach proof"]
    G -->|"Reject"| R{"Eligible single-city current-temperature recovery?"}
    R -->|"No"| L
    R -->|"Yes"| F["Render a fresh answer from the verified observation"]
    F --> V{"Final gate, audit, and measurement coverage pass?"}
    V -->|"Yes"| U["Deliver grounded limited answer"]
    V -->|"No"| L
```

## Grounded recovery and graceful degradation

When a prepared single-city current-temperature draft fails the final gate, recovery can render a fresh city-explicit answer from exactly one verified observation. Sky Reader rechecks the replacement without another LLM call. The answer states that the detailed explanation could not be verified, and the explanatory completeness result remains false. Compound, multi-city, forecast, and safety requests are outside this recovery path.

The planner can ask for a location clarification or explain forecast limits. Typed provider failures can exit without a successful thread write.

## Conversations and persistence

React maintains the visible transcript and preferences in browser storage. For server-side persistence, Sky Reader features a dual-engine architecture:

1. **Hosted PostgreSQL.** The first database-backed request initializes the four tables and their indexes. A transaction-scoped advisory lock serializes simultaneous cold starts. Each operation closes its connection. A configured database failure returns a generic HTTP 503 on database-backed routes.
2. **Local SQLite.** With the standalone development server and no PostgreSQL URL, FastAPI initializes `backend/skyreader.db` with foreign keys enabled. A failed connection to a configured PostgreSQL database leaves SQLite untouched.

### Database Sessions & Schema

Neon Serverless PostgreSQL stores three distinct session models alongside user accounts:

| Table | Session Type | What It Stores | Expiry Lifecycle |
|---|---|---|---|
| `sessions` | **User Account Sessions** | Cryptographic 32-byte bearer auth tokens (`token`, `user_id`, `created_at`, `expires_at`) | 7–14 days (revoked on logout or expiration) |
| `guest_sessions` | **Guest Sessions** | Anonymous access identifiers with secure one-way credential hashes (`id`, `credential_hash`, `expires_at`) | Temporary / tab-scoped |
| `conversation_threads` | **Chat context** | Verified planner state (`state_json`), revision, timestamps, and account or guest ownership. Visible transcripts live in browser storage. | 30 days after the last successful write |
| `users` | **User Profiles** | Registered accounts with PBKDF2 password hashes, salts, created timestamps, and saved cities | Permanent |

A manual diagnostic exercises a temporary account on a disposable development database and removes that account afterward.

```bash
python backend/test_neon.py
```

```mermaid
sequenceDiagram
    participant UI as React workspace
    participant API as FastAPI
    participant DB as Neon PostgreSQL / SQLite
    participant A as Weather agent
    UI->>API: Send credential, thread ID, revision, and recent messages
    API->>DB: Resolve session and check thread owner and revision
    alt Owner or revision check fails
        API-->>UI: Error or revision conflict
    else Trusted context loaded
        API->>A: Plan and answer with scoped context
        alt Raised provider failure
            A-->>API: Typed error
            API-->>UI: Error without thread commit
        else Deliverable response or safe limitation
            A-->>API: Response, proof when available, proposed context
            API->>DB: Recheck owner and revision before saving
            alt Write conflict
                API-->>UI: Revision conflict
            else Commit succeeds
                API-->>UI: Response and new revision
                UI->>UI: Append to browser transcript
            end
        end
    end
```

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite, JavaScript, CSS Keyframe atmospheric animations, Lucide icons |
| API and application models | Python, FastAPI, Pydantic, HTTPX |
| Weather | Open-Meteo geocoding and forecast APIs, process-local TTL caches |
| LLM | Groq SDK, Gemini REST, OpenRouter Chat Completions |
| Evidence | Python claim extraction, validation, completeness checks, and proof metadata |
| Persistence | Neon PostgreSQL (`psycopg2-binary`), SQLite for local development, browser storage for the UI transcript |
| Verification | pytest, Node test runner, ESLint, Vite build, mocked provider and frozen evaluation suites |

## Local development

Use Python 3.12 and a supported Node.js LTS release at or above 22.12 for the following workflow. The examples use a POSIX shell.

### 1. Clone and install backend dependencies

```bash
git clone https://github.com/TaruneshM/Sky-Reader.git
cd Sky-Reader
python3.12 -m venv backend/venv
source backend/venv/bin/activate
python -m pip install -r backend/requirements.txt
```

On Windows, activate the environment using the script in `backend\venv\Scripts` appropriate to your shell.

### 2. Configure the backend

Open-Meteo and eligible deterministic weather paths require no LLM credentials. For model-assisted synthesis with the default provider, create the ignored `backend/.env` file locally and replace the placeholder with your Groq key.

```dotenv
GROQ_API_KEY=<your-groq-api-key>

# Optional for standalone development. Omit this setting to use SQLite locally.
NEON_DATABASE_URL=postgresql://[user]:[password]@[endpoint].neon.tech/[dbname]?sslmode=require
```

Server process variables also work. Store credentials only in backend configuration. Optional settings include `GROQ_MODEL`, `LLM_PROVIDER`, `LLM_ENABLED_PROVIDERS`, `LLM_FALLBACK_ENABLED`, and `LLM_PROVIDER_ORDER`. Secondary-provider configuration requires explicit model and key settings through `GEMINI_MODEL` and `GEMINI_API_KEY`, or `OPENROUTER_MODEL` and `OPENROUTER_API_KEY`. See the [gateway configuration guide](backend/llm_gateway/README.md).

### 3. Start FastAPI

From the repository root with the virtual environment active:

```bash
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

The API provides [interactive docs](http://127.0.0.1:8000/docs) and a [health route](http://127.0.0.1:8000/health).

### 4. Start React

In a second terminal from the repository root:

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open the local Vite app. The browser requests relative `/api/...` paths and Vite proxies them to FastAPI on `127.0.0.1:8000`. A public `VITE_API_URL` override also works for a split deployment. [Local frontend](http://127.0.0.1:5173) · [Frontend guide](frontend/README.md)

### API surface

| API routes | Purpose |
|---|---|
| `POST /api/agent/chat` | Chat with optional thread identity and expected revision |
| `GET /api/weather?location=...` | Dashboard city lookup, current weather and hourly forecast |
| `GET /api/weather/analysis`, `GET /api/weather/risks` | Weather analysis and risk assessment |
| `POST /api/evidence/validate`, `GET /api/evidence/summary` | Standalone claim validation and evidence inspection |
| `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`, `POST /api/auth/logout` | Account and bearer-session lifecycle |
| `POST` and `DELETE /api/guest/session` | Issue or revoke a guest credential |
| `POST` and `DELETE /api/chat/threads`, `DELETE /api/chat/threads/{thread_id}` | Create or clear owner-scoped thread state |
| `GET /api/health` | Process liveness without a database, weather or LLM request |

Direct FastAPI and Render access retain `/`, `/health`, `/weather`, `/weather/analysis`, `/weather/risks`, `/agent/chat`, and the two `/evidence/*` aliases. FastAPI also serves its default OpenAPI and documentation paths directly. The local weather diagnostic `/api/diag` returns 404 on hosted deployments.

## Deploy with Vercel Services and Neon

1. Create a Neon database and a role with permission to create tables and indexes in its application schema. Select **Pooled connection** in Neon's Connect dialog. Use separate database branches or databases and credentials for Preview and Production to isolate user data. Existing data requires an explicit migration plan if you switch databases. [Neon connection pooling](https://neon.com/docs/connect/connection-pooling)
2. Import the repository as **one Vercel project** with the **repository root** as its Root Directory. Keep system environment variables enabled. Use the checked-in service definitions and their framework build defaults. The frontend lockfile is in `frontend/` and the Python service installs `backend/requirements.txt`. [Vercel Services](https://vercel.com/docs/services)
3. Add the database connection string as a sensitive server variable in each target environment. Include the database name, TCP hostname, and `sslmode=require`, `verify-ca`, or `verify-full`. Keep the provider's additional TLS parameters. Leave `VITE_API_URL` unset for this deployment.
4. Confirm the service names and public routes before deploying a preview. From an unlinked checkout, `vercel dev --local` runs the two services locally. Use disposable database credentials if exercising hosted storage there. Standalone Vite and Uvicorn remain the zero-configuration SQLite workflow.
5. After preview verification, promote the approved revision using the Production environment settings. Keep secrets in the project environment and out of build logs.

The public router sends `/api` and `/api/*` to **backend** with the original path intact. FastAPI owns JSON errors for unknown API paths. **frontend** receives the remaining requests, serves static assets and rewrites SPA deep links to `/index.html`. Browser requests use the public origin. All database and provider connections originate in FastAPI, so the service configuration needs no private bindings. [Routing configuration](vercel.json) · [Vercel Services routing](https://vercel.com/docs/services/routing) · [Vite deep links](https://vercel.com/docs/frameworks/frontend/vite#using-vite-to-make-spas)

### Environment settings

| Name | Scope and use |
| --- | --- |
| `NEON_DATABASE_URL` | Required hosted PostgreSQL connection. `DATABASE_URL` and `POSTGRES_URL` are accepted alternatives in that order. Supply one. |
| `GROQ_API_KEY` | Needed for Groq-assisted responses. Deterministic weather and signup can operate independently. |
| `LLM_PROVIDER`, `LLM_ENABLED_PROVIDERS`, `LLM_PROVIDER_ORDER`, `LLM_FALLBACK_ENABLED` | Optional server-only gateway selection. The default is Groq with fallback disabled. |
| `GROQ_MODEL`, `GROQ_FAST_MODEL`, `GEMINI_MODEL`, `OPENROUTER_MODEL` | Optional model selection. Secondary providers also require their corresponding `GEMINI_API_KEY` or `OPENROUTER_API_KEY` and explicit enablement. OpenRouter is restricted to approved free models. |
| `GROQ_TIMEOUT_SECONDS`, `GEMINI_TIMEOUT_SECONDS`, `OPENROUTER_TIMEOUT_SECONDS` | Optional positive provider timeouts up to 120 seconds, subject to the shared request budget. |
| `SKYREADER_CHAT_REQUESTS_PER_IP_PER_MINUTE`, `SKYREADER_CHAT_REQUESTS_PER_MINUTE` | Optional positive integer process-local limits, default 12 and 60. |
| `SKYREADER_CORS_ORIGINS` | Optional comma-separated exact frontend origins for split deployments. Leave empty for same-origin Vercel. Standalone dev also allows localhost and 127.0.0.1 on ports 5173 and 5174. |
| `VITE_API_URL` | Optional **public** API base for a separately hosted frontend. Vite embeds it at build time. Set only the public URL. All secrets and internal URLs belong in server configuration. |
| `SKYREADER_ENABLE_DEMO` | Local development only. Hosted deployments disable the known demo login, including existing demo sessions. |

For the existing Render service, retain the repository-root Uvicorn entry point and set Neon credentials. Set the frontend's public API base to your Render HTTPS URL and allow its exact frontend origin in Render. [Render configuration](render.yaml)

### Serverless limits and preview verification

The agent's default request budget allows four model attempts, three tool rounds, one correction and a 60-second model deadline. Weather preparation and PostgreSQL cold starts add time. Check the function duration in the target project's plan and measure a slow forecast request in Preview. PostgreSQL connects with a five-second timeout. Timeouts during provider calls can still end a request before delivery. [Vercel function duration](https://vercel.com/docs/functions/configuring-functions/duration)

Weather caches and chat/lifecycle rate limits are per instance. Scaling can duplicate provider calls and exceed the nominal per-process quota. The current client-IP limiter also depends on the proxy's peer address. Configure edge protection and provider spend limits before broad public access. Account bearer tokens are stored directly in the sessions table, guest credentials are hashed, and visible transcripts remain on the browser that created them. Restrict database and backup access. A shared limiter and hashed account sessions remain separate hardening work.

- Refresh `/login`, `/signup`, `/chat`, and a saved `/chat/<id>`. Verify the SPA opens, assets load, and a signed-in account sees only its own history.
- Check that `GET /api/health` returns 200 JSON, an unknown `/api/*` returns 404 JSON, and `GET /api/auth/me` without credentials returns 401.
- On the Preview database, register a test account, sign in, refresh and sign out. Open a separate guest session and verify it cannot access the account's thread. Confirm a new thread advances its revision and a stale update receives 409.
- With approved provider access, check dashboard weather and one grounded chat answer. Inspect the browser Network panel for requests to the same public origin. Verify account continuity across function instances and check logs for generic errors.
- On an isolated preview with an unavailable test database, confirm a database-backed operation returns 503 and health still returns 200.

## Testing and evaluation

Install `pytest` into the activated backend environment for offline regression work. Run the backend and frozen suite from the repository root with mocked providers. On a memory-constrained Linux host, use a verified cgroup with `MemoryHigh=512M`, `MemoryMax=768M`, and `MemorySwapMax=0`, and run checks sequentially with a bounded timeout. Avoid legacy live integration scripts when verifying offline.

```bash
python -m pip install pytest
export PYTHON_DOTENV_DISABLED=1
unset NEON_DATABASE_URL DATABASE_URL POSTGRES_URL GROQ_API_KEY GEMINI_API_KEY OPENROUTER_API_KEY
python -m pytest \
  backend/tests backend/test_analysis.py backend/test_phase4.py
python -m backend.evaluation.stage163.run \
  --output /tmp/skyreader-stage163-results.json
```

From the frontend directory:

```bash
npm test
npm run lint
npm run build
```

The table reports **Stage 1.7E offline verification**. The focused batch overlaps the backend suite.

| Check | Offline result |
| --- | ---: |
| Backend regression | 428 passed (100%) |
| Focused regression | 79 passed |
| Frozen evaluation size | 120 cases |
| Answer completeness | 101/120 |
| Required hazard coverage | 12/12 |
| Both-city measurement coverage | 7/8 |
| Grounded audited outputs | 88/88 |
| Unaudited numerical weather answers | 0 |

These results describe specific mocked fixtures and scoring denominators. The [frozen evaluation report](backend/evaluation/stage163/REPORT.md) documents the corpus and rubric. The [evaluation subsystem guide](backend/evaluation/README.md) describes the historical benchmark tooling.

## Implementation status

| Area | Milestone and verification |
| --- | --- |
| Database architecture | PostgreSQL with on-demand schema initialization, revision-checked writes, and standalone SQLite development. The deployment tests can exercise a disposable PostgreSQL server using `SKYREADER_TEST_PG_SOCKET`. |
| Terms & Conditions modal | Implemented across 5 access points (sign-in top bar, form footer, new ID first-login auto-prompt, sidebar footer button, and preferences view), covering Open-Meteo disclaimers, AI boundaries, and privacy governance. |
| UI & Visual dynamics | Hardware-accelerated animated atmospheric aurora background with dynamic floating light currents, undulating ribbon, cloud drift, and live 60 FPS meteorological particle canvases. |
| Multi-provider gateway | Implemented. Opt-in sequential fallback is mock-tested. |
| Groq live synthesis | One approved Stage 1.7D run using a fixed Lisbon observation passed the whole-draft audit, final evidence gate, and delivered-answer completeness without recovery. See the [live report](backend/evaluation/stage17c/17D-GROQ-LIVE-REPORT.md). |
| Grounded recovery | Stage 1.7D implementation is mock-tested. |
| Semantic evidence gate | Stage 1.7E observation anchors and continuations are offline verified. |
| Gemini and OpenRouter | The approved production-adapter requests returned HTTP 404. Live generation remains unresolved. See the [diagnostic retest](backend/evaluation/stage17c/DIAGNOSTIC-RETEST-REPORT.md) and [root-cause investigation](backend/evaluation/stage17c/FIX2-REPORT.md). |

Responses are limited by available forecasts, geocoder coverage, provider model access, and quotas. Conservative clause validation can withhold a draft that contains some supported facts. The live Groq result covers one synthesis sample. Broader production reliability and high-severity live weather coverage remain unverified.

## Development roadmap

1. Diagnose Gemini model access and OpenRouter free-route availability.
2. Expand representative end-to-end reliability and live hazard coverage.
3. Use the regression corpus and approval-gated validation harnesses to verify changes to routing, evidence coverage, and provider integration.

The [architecture audit](backend/evaluation/stage17c/ARCHITECTURE-AUDIT.md) documents the findings behind Stage 1.7D and Stage 1.7E.

## Project structure

```text
Sky-Reader/
├── backend/
│   ├── main.py                  FastAPI endpoints and API contracts
│   ├── database.py              Neon PostgreSQL and SQLite dual-engine database setup
│   ├── test_neon.py             Neon connection & auth lifecycle diagnostic script
│   ├── conversation_store.py    Thread ownership, revisions and persisted context
│   ├── agent/                   Routing, planner, state, prompts, budgets and final gate
│   ├── weather/                 Open-Meteo clients, caches, models, analysis and risk
│   ├── evidence/                Evidence items, claim extraction, audit and proof
│   ├── llm_gateway/             Provider configuration, adapters and normalized messages
│   ├── evaluation/              Historical benchmarks, frozen suite and live harnesses
│   ├── tests/                   Backend regression tests (428 test cases)
│   └── requirements.txt
└── frontend/
    ├── src/
    │   ├── App.jsx              Workspace composition and API origin
    │   ├── components/          Chat, city lookup, audit, risk, login & terms modal
    │   └── utils/               Auth session, chat threads and browser persistence
    ├── tests/                   Node-based frontend regressions
    └── package.json
```
