# CareerAdapt AI

**Version:** `6.9.0` · **Academic Context:** Computational Thinking Course Project, VNUHCM – University of Science (HCMUS) · **Public Deployment Guide:** [`docs/TRIEN_KHAI.md`](docs/TRIEN_KHAI.md)

CareerAdapt AI is an evidence-based competency assessment and personalized learning-roadmap platform for **Data Analyst** skill development. Rather than relying on self-reported proficiency claims or opaque LLM scoring, the system combines Job Description (JD) skill mapping, sandboxed practical diagnostic tasks, a deterministic rule engine, prerequisite-aware DAG weekly scheduling, spaced repetition, and a guardrailed AI study assistant.

---

## Table of Contents

1. [System Scope & Scientific Disclaimer](#system-scope--scientific-disclaimer)
2. [Quick Start & Local Installation](#quick-start--local-installation)
3. [System Architecture & Repository Structure](#system-architecture--repository-structure)
4. [Deterministic Assessment & Scheduling Methodology](#deterministic-assessment--scheduling-methodology)
5. [Interactive Workspaces](#interactive-workspaces)
6. [Guardrailed AI Assistant & Hybrid Knowledge Retrieval](#guardrailed-ai-assistant--hybrid-knowledge-retrieval)
7. [Authentication, Security, Sandboxing & Privacy](#authentication-security-sandboxing--privacy)
8. [Internationalization & UI Design](#internationalization--ui-design)
9. [Configuration Reference](#configuration-reference)
10. [Testing & Continuous Integration](#testing--continuous-integration)
11. [Known Limitations & Threats to Validity](#known-limitations--threats-to-validity)

---

## System Scope & Scientific Disclaimer

- **Two-Interface Architecture:**
  - **Main Hub:** Dashboard, *Career Adapt Process*, *Career Adapt Plan* (Skill Gap Overview, JD Alignment, Learning Roadmap, Progress & Leaderboard, Salary Insights, Reminders), Resource Catalog, and Profile/Account settings.
  - **Dedicated Process Workspace:** Step-gated progression through Self-Assessment → Target JD Selection → Single-Attempt Practical Diagnostic Exam → Score & Gap Evaluation → Weekly Roadmap Generation → Mandatory Final Comprehensive Assessment.
- **Track Implementation Scope:** Currently implemented for the **Data Analyst** track (`DATA_ANALYST`). *Backend Developer* and *QA Tester* appear in the UI strictly as labeled simulation previews and are rejected by the server if a learner attempts to start a process on them.
- **Validity Disclaimer:** CareerAdapt AI is an academic prototype and **does not** issue accredited industry certifications or guarantee internship/employment placement. Evaluation outcomes strictly reflect the rubrics and task scope measured within the platform; proficiency thresholds, skill weights, and priority constants represent engineering baselines rather than psychometrically calibrated hiring standards.

---

## Quick Start & Local Installation

### Prerequisites

- **Python** `3.10+` (`3.12` or `3.13` recommended)
- **Git**

### Clone & Run Locally

```bash
git clone https://github.com/ntphuoc2518-hcmus/CareerAdapt_AI.git
cd CareerAdapt_AI
```

- **Windows (one-click launcher):** Double-click `start.bat`. The script creates `.venv`, installs dependencies, starts the FastAPI/Uvicorn server, and opens the login page.
- **Windows (manual), macOS, and Linux:**

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
python run.py
```

For reproducible environments matching the pinned lockfile (`requirements.lock`) or browser E2E tooling (`requirements-dev.lock` / `requirements-dev.txt`):

```bash
pip install -r requirements.lock
pip install -r requirements-dev.txt
```

### Accessing the Application

- **Web Application:** `http://127.0.0.1:8000/login` (public registration creates learner accounts; create an administrator account via `python -m backend.create_admin`).
- **Interactive OpenAPI Specification:** `http://127.0.0.1:8000/docs` (automatically disabled when `CAREERADAPT_ENV=production`).
- **Zero-Configuration Offline Mode:** No `.env` file is required for local development. When omitted, the server runs with `LLM_PROVIDER=mock`, initializing `data/careeradapt.sqlite3` and `data/accounts.sqlite3` from seed files (`data/*.json`, `data/*.csv`) while preserving full deterministic grading, DAG scheduling, and rule-based explanations. To enable Gemini, copy `.env.example` to `.env`, set `LLM_PROVIDER=gemini` and `LLM_API_KEY`, and never commit `.env` to Git.
- **Automatic Database Migrations & Backups:** First startup on upgraded schemas automatically creates pre-migration backups (`data/careeradapt.sqlite3.pre-v2.bak`, `data/careeradapt.sqlite3.pre-ai1.bak`) and performs additive, non-destructive migrations. Legacy `data/learner_state_v1.json` records (if present) are imported once without altering the original file.

### Creating an Administrator Account

Public registration on `/login` exclusively provisions learner (`student`) accounts. To create an administrator (`admin`) account locally without recording credentials in shell history, run the interactive CLI utility:

```bash
python -m backend.create_admin
# Windows (.venv): .\.venv\Scripts\python.exe -m backend.create_admin
```

Follow the five prompts:

1. **Admin email:** A valid, unused email address. Use a dedicated email separate from any learner Google/Facebook OAuth account, as external OAuth sign-in is restricted exclusively to `student` accounts.
2. **Username:** `4–24` ASCII characters (`a-z`, `0-9`, `.`, `_`, starting with a letter, ending with a letter or digit, no consecutive dots/underscores). Press `Enter` to accept the suggested default derived from the email prefix; reserved admin handles such as `admin` or `quantri` are allowed via CLI.
3. **Full name:** `2–100` characters.
4. **Password & confirmation:** At least `8` characters including at least one uppercase letter and one special character (must not contain the account's name or email; terminal input is hidden while typing).

**Signing in:** After creation, the CLI prints the exact `Username`, `Email`, and `Full name`. Administrators sign in at `/login` strictly with **username + password**.

---

## System Architecture & Repository Structure

```text
backend/
  main.py                     FastAPI application, security headers, CSRF binding, SPA serving
  config.py                   Environment variables, quotas, policy constants
  database.py                 SQLite schema, transactions, unique constraints, schema migrations
  store.py                    Write-through runtime state persisted to SQLite with per-user file locks
  accounts.py                 Argon2id auth, username/email policies, session & password-reset management
  email_validator.py          Fast (<60ms) UDP RFC 1035 DNS MX validation, domain/disposable checks
  gmail_otp.py                Gmail 6-digit OTP sign-in and password-reset code persistence
  google_auth.py              Google OAuth 2.0 client integration
  mailer.py                   Pooled SMTP/IMAP delivery, HTML/plain templates, fast bounce detection
  career_process.py           Process state machine, step gating, archived resets, goal switching
  exam_service.py             Single-attempt exam lifecycle: authoritative timer, auto-save, submit
  final_assessment.py         Mandatory end-of-course practical exam & completion gate
  grading_queue.py            Asynchronous lease-backed background grading queue with crash recovery
  targeting.py                Active JD target resolution, gap & priority calculation
  learning_journey.py         Week/lesson progression, study heartbeats, progress stats, replanning
  learning_cycle_service.py   Spaced review scheduler, inactivity detection, mini-test generation
  lesson_checks.py            Post-lesson completion checks and cooldown enforcement
  assessment_policy.py        Centralized scoring thresholds, cooldowns, and readiness gates
  assessment_reliability.py   Read-only evidence provenance and confidence classification
  contributions.py            Four-eyes peer-reviewed question authoring & dataset validation
  background.py               Scheduled tasks: reminders, interrupted-grading recovery, link checks
  engine/
    jd_parser.py              PDF/DOCX/TXT JD parsing and deterministic skill-weight mapping
    deterministic_grader.py   Legacy DA01-DA03 verifiers
    exam_grader.py            Difficulty-tiered item bank, per-item verifiers, level caps
    rubric_engine.py          Weighted scoring, pass thresholds (70%), critical-fault gating
    sql_sandbox.py            Single-use subprocess SQL execution sandbox
    sql_sandbox_worker.py     Isolated read-only SQLite dataset worker
    python_sandbox.py         Restricted Python execution subprocess (resource limits & audit hooks)
    gap_coverage.py           Mathematical Coverage, Gap, Attainment, Priority & Readiness engine
    roadmap_planner.py        Resource-backed activity selection and week allocation
    dag_scheduler.py          Prerequisite DAG cycle verification and deadline-constrained scheduling
    link_checker.py           External resource URL verification with SSRF/private-IP blocking
    test_engine.py            Objective question bank and deterministic mini-test grading
  ai_service/
    gateway.py                Unified LLM gateway (chat, schema-validated JSON, tools, embeddings, retries)
    llm_grader.py             Hybrid grading orchestration (deterministic verifier + AI feedback)
    assessment_provider.py    Strict-schema assessment commentary provider
    knowledge.py              Versioned knowledge store, chunking, hybrid lexical + cosine retrieval
    career_context.py         9 account-scoped read-only context tools for the AI Assistant
    tool_registry.py          Declarative tool schemas and runtime argument validation
    guardrails.py             Exam lockouts (423), rate/token quotas, citation & numeric verification
    assistant.py              Multi-turn study assistant, page-context binding, rolling summarization
    task_engine.py            7 structured AI explainer tasks with rule-based fallbacks
    security.py               PII anonymization and prompt-injection/citation defense
  api/                        Modular FastAPI routers (auth, career_process, jds, roadmaps, admin, etc.)
frontend/                     Buildless ES modules, custom CSS token system, local vendor/, zero CDNs
data/                         Seed catalogs: skills, JDs, resources, exam banks, i18n catalogs
deploy/ & sandbox/            Caddyfile reverse proxy & rootless Python/SQL Docker sandbox image
scripts/                      Seed integrity verifier, SQLite online backups, i18n catalog extractor
tests/                        Unit, integration, security, sandbox, audit, i18n, and Playwright E2E suites
```

---

## Deterministic Assessment & Scheduling Methodology

All grading decisions, verified skill levels, competency gaps, readiness gates, and schedules are computed deterministically on the backend. Neither an LLM nor the client browser can modify scores or bypass progression constraints.

### 1. Process State Machine & Non-Destructive Goal Switching
- Each account may hold **at most one unarchived Career Adapt process** at any time (enforced via a unique partial SQLite index).
- Step transitions are server-enforced: endpoints for self-reporting, JD confirmation, exam submission, and roadmap generation reject out-of-order requests.
- After completing diagnostic assessment, learners may switch their target JD via `POST /api/v1/career-process/change-goal` (preserving verified skill levels, exam history, and completed lessons) or revert an uncommitted goal change via `POST /api/v1/career-process/change-goal/cancel`. A full reset archives the prior process before starting anew.

### 2. Diagnostic Exam & Verified Level Mapping (`0–3`)
- **Structure & Difficulty:** Exactly one practical task is sampled per skill required by the target JD ($1$ to $6$ non-overlapping tasks). Task difficulty matches the **JD target level** ($1$: Basic, $2$: Intermediate, $3$: Advanced)—independent of self-reported levels—across an 18-archetype bank instantiated over 4 distinct datasets (`A–D`). Re-taking after a reset selects an unseen dataset variant.
- **Exam Integrity:** Single attempt per process, server-authoritative countdown timer, periodic auto-save, and automatic forced submission upon the 3rd window/tab departure event.
- **Score-to-Level Mapping:**
  - $\ge 70\%$ with zero critical faults $\rightarrow$ confirms the task's full target level.
  - $40\% \le \text{score} < 70\%$ $\rightarrow$ assigns one level below the task target.
  - Partial credit on an Advanced (Level 3) task $\rightarrow$ Level $1$; blank submission $\rightarrow$ Level $0$; critical fault $\rightarrow$ capped at Level $1$; Basic (Level 1) tasks cannot verify above Level $1$.
- **Written-Response Anti-Gaming Heuristics:** Conceptual credit requires at least 3 original learner tokens beyond matched keywords. Five-word verbatim prompt copies, 4-word repeated filler phrases across sentences, and keyword-only lists ($\ge 3$ concepts with fewer unique non-keyword tokens than concepts) are ignored. Responses missing required computed quantitative evidence are capped at Level $1$.
- **Provenance & Mistake Diagnostics:** Centralized policy constants (`backend/assessment_policy.py`) are exposed via `GET /me/assessment-policy`, evidence reliability levels (`High`/`Medium`/`Low`) via `GET /me/assessment-reliability`, and exact failed test cases from the latest practical attempt are surfaced directly on lesson pages (`backend/mistakes.py`).

### 3. Competency Metrics (`backend/engine/gap_coverage.py`)

Let $S$ be the JD skill catalog with non-negative normalized weights $w_s$, target levels $L_{\text{target}}(s) \in \{1,2,3\}$, and let $E \subseteq S$ denote the subset of skills with valid assessment evidence and verified levels $L_{\text{current}}(s) \in \{0,1,2,3\}$ (unassessed skills remain `UNASSESSED` rather than `0`):

$$\text{Coverage} = \sum_{s \in E} w_s$$

$$\text{Gap}(s) = \begin{cases} \max\!\big(0,\, L_{\text{target}}(s) - L_{\text{current}}(s)\big) & \text{if } s \in E \\ \text{None} & \text{if } s \notin E \end{cases}$$

$$\text{Attainment}(s) = \min\!\left(\frac{L_{\text{current}}(s)}{L_{\text{target}}(s)},\, 1.0\right), \quad s \in E$$

$$\text{Readiness} = 100 \times \frac{\sum_{s \in E} w_s \cdot \text{Attainment}(s)}{\text{Coverage}} \quad \text{(unlocked iff } \text{Coverage} \ge 0.80 \text{ and } \{\text{SQL}, \text{DATA\_QUALITY}\} \subseteq E\text{)}$$

$$\text{Priority}(s) = \frac{w_s \cdot \big(\text{Gap}(s) / L_{\text{target}}(s)\big)}{\max(\text{EstimatedHours}(s),\, 0.25)}$$

Ties in learning priority are deterministically broken by: (1) core skill status, (2) higher JD weight, and (3) lexicographical `skill_code`.

### 4. DAG Weekly Scheduling, Learning Cycle & Mandatory Final Assessment
- **Prerequisite DAG & Hour Budgets (`dag_scheduler.py`, `roadmap_planner.py`):** Unassessed skills schedule diagnostic assessment ahead of remediation. Activities require approved, reachable resources and are split only when marked splittable. Weekly study-hour budgets are strictly respected—unschedulable activities are never silently dropped and instead appear with explicit reason codes (`NO_APPROVED_RESOURCE`, `INSUFFICIENT_HOURS`, `EXCEEDS_WEEKLY_BUDGET`, etc.).
- **Lesson Completion & Spaced Review:** Study timers run via server-verified session heartbeats. Completion checks via objective tests can verify skills up to Level $2$ (enforcing a 6-hour cooldown after failure); Level $3$ confirmation requires practical execution at intake or in the final assessment. Spaced-repetition mini-tests reward mastery (+1 level max, capped cleanly) and never downgrade verified levels. Learners falling behind schedule receive overdue indicators and can trigger non-destructive forward replanning via `POST /api/v1/me/journey/replan`.
- **Mandatory Final Comprehensive Assessment (`final_assessment.py`):** Completing all weekly lessons unlocks a mandatory end-of-course JD-aligned practical exam (requiring $\ge 70/100$ and $\ge 80\%$ JD coverage). Passing officially completes the roadmap (`COMPLETED`).

### 5. Asynchronous Grading Queue & Question Contributions
- **Background Grading (`grading_queue.py`):** Exam submissions lock answers immediately and enqueue grading jobs (`SUBMITTED → GRADING → GRADED`) executed by a bounded worker thread pool (`CAREERADAPT_GRADING_WORKERS`) with SQLite lease recovery for interrupted runs.
- **Four-Eyes Authoring Workflow (`contributions.py`):** Authorized contributors can author new exam items that must pass automated validation (scoring $100/100$ on reference solutions across all 4 datasets, $< 40$ on typical flawed solutions, valid schema, and duplicate rejection) followed by an independent peer-admin checklist review. Exam assembly draws randomly across approved items while excluding items written by the examinee.

---

## Interactive Workspaces

Each task in `data/exam_items_v5.json` specifies a `workspace` attribute rendered by `frontend/js/workspaces.js`:

| `workspace` | Interactive Environment & Capabilities |
|---|---|
| `sql` | Embedded SQL editor, live table schema explorer, dataset preview, real SQLite execution results & errors |
| `python` | Embedded Python editor, isolated execution output, console stdout/stderr capture, DataFrame tables, Matplotlib chart previews |
| `report` | Markdown report editor with formatting toolbar, live preview, word counter, auto-save, and structured section templates |
| `data_quality` | Interactive tabular dataset viewer with filtering, sorting, automatic anomaly row highlighting, and structured response editor |
| `visualization` | Interactive chart builder with live preview paired with analytical commentary workspace |

All workspaces serialize to a unified plain-text payload for consistent auto-save, submission, concurrency checking, and deterministic grading. Python execution grading (`py_parses`, `py_runs`, `section: output`) verifies syntax, clean runtime completion, and printed stdout outputs—ignoring values written inside source comments. Editor dependencies are bundled in `frontend/js/vendor/` to comply with strict zero-CDN Content Security Policy (CSP) headers.

---

## Guardrailed AI Assistant & Hybrid Knowledge Retrieval

- **Unified Gateway & Hybrid Search:** `backend/ai_service/gateway.py` standardizes chat completions, strict JSON-schema outputs, tool calling, embedding generation (`gemini-embedding-2`), retry/backoff handling, and per-user/global token accounting (`AI_DAILY_TOKENS_PER_USER`, `AI_DAILY_TOKENS_TOTAL`, plus provider quota tracking in `ai_quota.py` and `AI_THINKING_HEADROOM_TOKENS` for thinking models).
- **Approved Knowledge Retrieval (`knowledge.py`):** Combines lexical matching and cosine similarity (`MIN_COSINE = 0.64`) over versioned, administrator-approved chunks. Exam banks, rubrics, blueprints, and private user records are strictly excluded from ingestion.
- **Account-Scoped Read-Only Tools (`career_context.py`, `tool_registry.py`):** The assistant has access only to 9 read-only tools scoped strictly to the authenticated session user—it has no database write access, cannot accept arbitrary account IDs, and cannot generate SQL.
- **Guardrails & Deterministic Fallbacks (`guardrails.py`, `security.py`, `task_engine.py`):**
  - Requests during an active exam, graded assessment, or recently opened mini-test (last 30 minutes) are rejected with `423 Locked`.
  - User inputs and tool results undergo PII anonymization prior to external API calls; responses undergo citation verification and numeric consistency checks.
  - When API keys are absent or provider rate/token limits are hit, task explainers and study guidance fall back transparently to rule-based deterministic outputs labeled in the UI.

---

## Authentication, Security, Sandboxing & Privacy

- **Authentication & Session Management (`accounts.py`, `auth_routes.py`, `gmail_otp.py`, `email_validator.py`, `google_auth.py`):**
  - Passwords hashed with **Argon2id** (`pwdlib[argon2]`); primary login enforces strict `4–24` character username + password validation.
  - **Google OAuth 2.0** sign-in and **Gmail 6-digit OTP** sign-in / in-page password reset, backed by pooled warm SMTP/IMAP sockets (`mailer.py`), fast `<60ms` RFC 1035 UDP DNS MX pre-validation, typo/disposable domain blocking, and rapid mailbox bounce detection.
  - Active session counter per user with one-click revocation of all other signed-in devices (`POST /api/v1/auth/sessions/revoke-others`).
- **Execution Sandboxing (`python_sandbox.py`, `sql_sandbox_worker.py`, `sandbox/`):**
  - `process` mode (default): Single-use subprocesses with scrubbed environments, isolated temporary working directories containing read-only task datasets, `8s` CPU / `20s` wall-clock timeout, `900 MB` memory cap, single-process limit, and Python `sys.addaudithook` restrictions blocking network sockets, external filesystem writes, and subprocess spawning. Only one code run per learner executes concurrently (SQLite lease).
  - `docker` mode (`CAREERADAPT_SANDBOX=docker`): Isolates learner SQL/Python inside an unprivileged, read-only, `--network none` container (`careeradapt-sandbox:1`) with strict CPU, RAM, and PID limits.
- **Concurrency, Integrity & Privacy:**
  - Optimistic multi-tab concurrency control (`409 Conflict` on stale writes) and informational paste-delta telemetry ($\ge 300$ characters added in one save, non-punitive).
  - Session-bound double-submit CSRF tokens, `Strict` `HttpOnly` cookies, HSTS in production, strict `CARERADAPT_ALLOWED_HOSTS` checking, and trusted reverse-proxy `X-Forwarded-For` parsing.
  - Legacy submission payloads auto-prune after 90 days; learners can export all personal data in JSON (`GET /api/v1/me/export`), share verified skill badges via opt-in revocable public links (`/api/v1/me/public-profile`), purge learning data (`DELETE /api/v1/me/data`), or permanently self-delete student accounts (`DELETE /api/v1/auth/me`).

---

## Internationalization & UI Design

- **Adaptive Themes:** Light, Dark, and System-synced themes stored per browser.
- **Bilingual Support (Vietnamese / English):**
  - Vietnamese serves as the canonical data source across databases and admin forms.
  - English renders via a non-destructive presentation translation layer (`frontend/js/translate.js` + `frontend/js/lang/en.json`), preventing accidental overwriting of canonical records with translated strings.
  - Sensitive exam banks and grading templates are translated exclusively on the server (`backend/i18n.py`, `data/i18n/sensitive_en.json`) behind admin-only APIs so exam prompts never leak into public JS bundles.
  - Completeness and placeholder parity are enforced continuously by `scripts/i18n_extract.py` and `tests/test_i18n.py`.
- **Design System Enforcement:** `tests/test_design_system.py` enforces tokenized typography, color, motion, and z-index scales (`frontend/css/tokens.css`), zero duplicate CSS declarations within selectors, and zero sub-pixel typography artifacts.

---

## Configuration Reference

Copy `.env.example` to `.env` to override defaults (never commit `.env`):

| Variable | Description & Default |
|---|---|
| `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL` | AI backend (`mock`, `gemini`, or `openai` for grading feedback only). Default `mock` runs offline with full deterministic grading & rule-based explanations; Gemini defaults to `gemini-3.5-flash-lite`. |
| `AI_EMBEDDING_MODEL` | Vector model for semantic knowledge search (default `gemini-embedding-2`; changing models triggers re-embedding). |
| `LLM_MAX_RETRIES`, `LLM_TIMEOUT_SECONDS`, `AI_REQUEST_DEADLINE_SECONDS` | Retry count (`2`), per-call timeout (`20.0s`), and end-to-end turn deadline (`45s`). |
| `AI_CHAT_PER_MINUTE`, `AI_DAILY_TOKENS_PER_USER`, `AI_DAILY_TOKENS_TOTAL` | Per-minute request limit (`8`, HTTP `429` on exceed) and daily user/system token caps (`500,000` / `5,000,000`). |
| `AI_MAX_TOOL_ROUNDS`, `AI_CONTEXT_MESSAGES`, `AI_THINKING_HEADROOM_TOKENS` | Max tool-calling rounds (`4`), retained recent messages (`12`), and output token headroom for thinking models (`4096`). |
| `PORT`, `HOST`, `CAREERADAPT_OPEN_BROWSER` | Server bind port/host (default `8000`, `127.0.0.1`) and automatic browser launch on startup (`true`). |
| `CAREERADAPT_ENV`, `CAREERADAPT_PUBLIC_URL`, `CAREERADAPT_ALLOWED_HOSTS` | Set `CAREERADAPT_ENV=production` over HTTPS to enable Secure cookies, HSTS, and disable `/docs`. `CAREERADAPT_PUBLIC_URL` (required in production for email links) and comma-separated `CAREERADAPT_ALLOWED_HOSTS` prevent Host-header spoofing. |
| `CAREERADAPT_TRUSTED_PROXIES` | Trusted reverse proxies allowed to supply `X-Forwarded-For` for real-IP login rate limiting (default `127.0.0.1`). |
| `CAREERADAPT_SMTP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `CAREERADAPT_MAIL_FROM` | Outbound SMTP credentials for email verification, Gmail OTP codes, and password resets; IMAP checks support rapid bounce detection. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Optional Google OAuth 2.0 Web Client credentials (redirects to `<CAREERADAPT_PUBLIC_URL>/api/v1/auth/google/callback`). |
| `CAREERADAPT_REQUIRE_EMAIL_VERIFICATION` | Enforce email confirmation before first password sign-in (`true` in production, `false` in development). |
| `CAREERADAPT_GRADING_WORKERS`, `CAREERADAPT_SYNC_GRADING` | Background grading thread pool size (default `2`); set `CAREERADAPT_SYNC_GRADING=true` only for debugging. |
| `CAREERADAPT_WORKERS`, `CAREERADAPT_USER_LOCK_WAIT`, `CAREERADAPT_USER_LOCK_LEASE` | Multi-process server workers (default `1`) sharing SQLite via per-user locks (`25s` wait timeout → `503 Retry-After`, `120s` stale-lease recovery). |
| `CAREERADAPT_SANDBOX`, `CAREERADAPT_SANDBOX_IMAGE`, `CAREERADAPT_DOCKER_BIN` | Sandbox execution mode: `process` (default), `docker` (containerized; refuses execution if Docker is unavailable), or `auto`. Default image: `careeradapt-sandbox:1` (built via `docker build -t careeradapt-sandbox:1 sandbox`). |
| `CAREERADAPT_AUTO_LINK_CHECK` | Background HTTP reachability checks for expiring resource URLs (`true`). |
| `CAREERADAPT_ENABLE_DEMO_TOOLS`, `CAREERADAPT_ENABLE_FAULT_INJECTION`, `CAREERADAPT_LEGACY_ASSESSMENT_API` | Testing/demo toggles (simulate overdue items, AI faults, legacy `/submissions`). **Must remain `false` in production.** |
| `CAREERADAPT_LOG_DIR`, `CAREERADAPT_LOG_LEVEL`, `SENTRY_DSN`, `CAREERADAPT_BACKUP_DIR`, `CAREERADAPT_BACKUP_KEEP_DAYS` | Rotating file logging (`5 MB × 10`), optional Sentry telemetry, and automated SQLite online backup retention (`scripts/backup.py`, default `14` days). |

### Production Deployment (Docker Compose)

`docker-compose.yml` provisions an isolated 3-container production stack (documented in [`docs/TRIEN_KHAI.md`](docs/TRIEN_KHAI.md)):
1. **`app`:** Non-root, read-only container with `no-new-privileges`, `cap_drop: ALL`, `/tmp` tmpfs, and persistent volume `careeradapt-data` at `/var/lib/careeradapt`.
2. **`proxy`:** `caddy:2.10` providing automatic Let's Encrypt HTTPS certificates gated behind `/health/ready`.
3. **`backup`:** Automated 24-hour SQLite online backup worker (`scripts/backup.py --every-hours 24`).

---

## Testing & Continuous Integration

GitHub Actions (`.github/workflows/ci.yml`) runs seed verification, Python syntax/lint checks (`compileall`, `ruff`), frontend JavaScript syntax validation (`node --check frontend/js/**/*.js`), and the full non-E2E/non-live pytest suite on Python `3.13` and Node `20`.

### Common Verification Commands

```bash
# Run full automated test suite (excluding live external AI calls)
python -m pytest tests -m "not live" -q

# Validate catalog & seed integrity
python scripts/verify_seed.py

# Run browser E2E tests (requires Playwright & Edge/Chrome)
python -m pytest tests/test_ui_e2e.py -q

# Run live Gemini provider integration checks (requires real API key)
CAREERADAPT_LIVE_AI=1 LLM_PROVIDER=gemini LLM_API_KEY=... python -m pytest tests/test_ai_live.py -q
```

### Selected Test Suites

| Test Module | Coverage Scope |
|---|---|
| `tests/test_v4_jd.py`, `test_v4_grading.py`, `test_v4_roadmap.py`, `test_v4_learning_cycle.py`, `test_v4_persistence.py` | End-to-end JD ingestion, grading edge cases, DAG roadmap constraints, spaced review cycles, persistence & data purge |
| `tests/test_v4_reference_set.py` | 24 developer-labeled reference submissions across `DA01–DA03` verifying rubric/MAE consistency |
| `tests/test_v5_exam_bank.py`, `test_v5_process.py`, `test_workspaces.py` | Full exam bank over datasets `A–D`, process state machine locking, isolated SQL & Python sandbox grading |
| `tests/test_ai_gateway.py`, `test_ai_knowledge.py`, `test_ai_assistant.py`, `test_ai_guardrails.py`, `test_ai_live.py` | LLM gateway retries/schemas, hybrid vector retrieval, account isolation, injection defense, live Gemini verification |
| `tests/test_auth_sessions.py`, `test_gmail_otp.py`, `test_v587_public_ready.py`, `test_proxy_and_hosts.py` | Argon2 auth, Gmail OTP & DNS MX checks, CSRF session binding, active session revocation, production host/proxy hardening |
| `tests/test_background_grading.py`, `test_multiprocess.py`, `test_container_sandbox.py` | Async grading worker leases, multi-process SQLite concurrency locking, Docker `--network none` sandbox execution |
| `tests/test_contributions.py` | Contributor authoring rules, 4-dataset auto-checks, four-eyes peer review, bilingual checks, self-exclusion |
| `tests/test_i18n.py`, `test_design_system.py`, `test_ui_e2e.py` | 100% VI→EN catalog parity, CSS design-system invariants, real Chromium/Edge Playwright desktop & mobile UI workflows |

---

## Known Limitations & Threats to Validity

1. **Unvalidated Reference Benchmark:** The 24 reference submissions in `test_v4_reference_set.py` were authored by the development team to verify rule-to-rubric consistency on known cases and do not constitute empirical psychometric calibration on real student cohorts (target MAE, AI stability, and 12-learner pilot metrics require live field data).
2. **AI Provider Latency & Free-Tier Quotas:** Live Gemini calls were verified across `test_ai_live.py` (9 tests), whereas the OpenAI adapter and LLM grading commentary path have not yet been benchmarked against live external services. Measured Gemini round-trip latencies ranged up to ~26 seconds; under strict free-tier rate limits or timeouts, the assistant degrades gracefully to non-AI lookup and builds embeddings incrementally in the background.
3. **Embedding Threshold Coupling:** The semantic similarity threshold `MIN_COSINE = 0.64` was calibrated across 18 evaluation queries using `gemini-embedding-2`; switching embedding models requires recalibrating this threshold.
4. **Seed Content & Translation Provenance:** Seed JDs, learning resources (last automated link check: `2026-11-01`, tagged `seed-import`), `data/knowledge/huong_dan_career_adapt.md`, new item banks, self-assessment descriptions, and English translations were authored/imported by the engineering team and await formal SME content-editor approval. One seeded bank JD (`VIB`) uses client-side JavaScript rendering and remains pending manual verification. User-entered notes, custom JDs, historical AI summaries, and regional dataset literals (`Nam`, `Bac`, `Trung`, `Tay`) remain in their original language when switching to English; system emails have not yet been audited across both locales.
5. **Exam Bank Breadth:** While the platform supports a full peer-reviewed contributor pipeline, each `skill × difficulty` cell currently holds 1 archetype across 4 dataset variants until additional SME-authored questions are approved. Contributed items lacking English translations fall back to Vietnamese in English mode (automated checks enforce field completeness and absence of untranslated Vietnamese text, while semantic equivalence is verified by human reviewers).
6. **Guardrail Boundaries:** PII anonymization relies on regex patterns and the learner's own account email/name and may miss arbitrary identifiers typed inside free-text answers. Numeric fact verification checks percentages, scores, hours, and levels; responses containing valid tool outputs may still include unsupported interpretive prose. Browser telemetry captures tab switches, focus loss, copy, and paste events—it does not detect secondary phones/devices and should not be characterized as AI proctoring.
7. **Sandbox & Single-Host Storage Limits:** Subprocess sandboxing (`process` mode) relies on Python audit hooks and OS-dependent resource limits rather than hardware virtualization; public deployments should use `CAREERADAPT_SANDBOX=docker` (verified via mocked command tests where local Docker is absent). Multi-worker execution (`CAREERADAPT_WORKERS`) coordinates over a single local SQLite file via locks and state reloads rather than supporting distributed multi-node hosts (which would require migrating to PostgreSQL). Foreign-key constraints exist within the 10 child tables of `careeradapt.sqlite3`, while cross-database `user_id` references into `accounts.sqlite3` and polymorphic `exam_responses`/`exam_events` rows are enforced in application code.
