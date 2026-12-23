# Nexus: Project Report

*A three-agent AI pipeline that turns a new GitHub pull request or issue into a researched report in Slack.*

Akshat Sipany · 24-hour hackathon, May 2026 · Live frontend: https://nexus-frontend-jet.vercel.app

## Contents

1. [The project in one minute](#1-the-project-in-one-minute)
2. [The problem it solves](#2-the-problem-it-solves)
3. [Basic concepts you must know](#3-basic-concepts-you-must-know)
4. [Big-picture architecture](#4-big-picture-architecture)
5. [The life of one pull request](#5-the-life-of-one-pull-request)
6. [Every component explained](#6-every-component-explained)
7. [How the pieces talk to each other](#7-how-the-pieces-talk-to-each-other)
8. [The contract](#8-the-contract)
9. [How the core logic works](#9-how-the-core-logic-works)
10. [Security and isolation](#10-security-and-isolation)
11. [Deployment](#11-deployment)
12. [Technology choices and why](#12-technology-choices-and-why)
13. [Real problems I hit and how I solved them](#13-real-problems-i-hit-and-how-i-solved-them)
14. [What was verified](#14-what-was-verified)
15. [Limitations](#15-limitations)
16. [How I would scale it / future work](#16-how-i-would-scale-it--future-work)
17. [Interview questions and answers](#17-interview-questions-and-answers)
18. [The 3 weakest points an interviewer is likely to attack](#18-the-3-weakest-points-an-interviewer-is-likely-to-attack)
19. [How to run it](#19-how-to-run-it)
20. [Repository map](#20-repository-map)
21. [Glossary](#21-glossary)
22. [Numbers worth remembering](#22-numbers-worth-remembering)

---

## 1. The project in one minute

**What it does:**

1. Someone opens a pull request (PR) or an issue on a GitHub repo where the Nexus GitHub App is installed.
2. GitHub sends a webhook to the Nexus backend. Nexus checks the signature, saves a `Workflow` row, and posts a short notification to every Slack channel mapped to that repo.
3. A LangGraph pipeline runs three AI agents in order. The **Planner** writes 2-4 search queries. The **Researcher** runs them in parallel on Tavily and summarises the results. The **Action** agent writes a report.
4. The report is posted to the mapped Slack channels and sent to the user's custom webhooks (Discord, Slack incoming webhooks, or any URL).
5. The dashboard shows every run and the step-by-step "agent trace" of what each agent did, streamed live over an authenticated WebSocket while the run is in progress.

**30-second pitch:**

> When a PR is opened, someone on the team usually has to read it, look up the libraries or errors it mentions, and tell the right people. Nexus does that on its own. A GitHub App sends the PR to our FastAPI backend. Three LangGraph agents plan the research, search the web in parallel, and write a short report. The report lands in the Slack channels mapped to that repo. Every agent step is saved, so you can open the dashboard and see exactly what the AI did and why.

**Extending it to 2 minutes:** add three points.

- *How it is wired:* GitHub App webhook → HMAC-SHA256 signature check → `Workflow` row in Postgres → FastAPI background task → LangGraph `StateGraph` with three nodes → Slack Bot API and outgoing webhooks.
- *Multi-tenant fan-out (my hardest part):* many Nexus users can map the same repo to different Slack workspaces. One GitHub event creates exactly one pipeline run, and that run posts once to every unique mapped channel, using the right bot token for each workspace.
- *Failing safely:* we used a free LLM, so any agent call can return nothing or broken JSON. Each agent has a fallback, and the final Slack message is built by code, not by the model, so its layout is always the same.

My role: I built the LangGraph agent pipeline, the WebSocket trace channel, and the frontend-to-backend connection. I also wrote the webhook fan-out and GitHub App changes (commits `f1e93ca`, `f06b0c1`, `292c0e3`). We were a team of four.

---

## 2. The problem it solves

**Who has it:** small engineering teams that live in Slack. A new PR or issue often needs context before anyone can act on it: what a library does, whether an error is known, what the change risks. Someone has to do that reading and then post a summary in the right channel.

**Why it is hard to automate:**

- **The input is unstructured.** A PR title and body are free text. You cannot write a fixed rule for "what should I look up?". That is why an LLM plans the research.
- **The research is open-ended.** The answer is often outside the repo (docs, issues, blog posts). That is why a web-search tool is used.
- **Delivery is multi-tenant.** One repo can matter to several people, each with their own Slack workspace and channels. A single event must reach all of them once, with the right credentials.
- **LLMs are unreliable.** A model can return empty text, invalid JSON, or Markdown that Slack renders badly. The pipeline must still deliver something useful.
- **Trust.** People will not act on an AI report they cannot inspect. So every agent step is recorded and shown.

---

## 3. Basic concepts you must know

### Domain concepts

| Term | Meaning |
|---|---|
| Pull request (PR) | A proposed change to a GitHub repo, with a title, description and diff. |
| Issue | A GitHub ticket: a bug report or a task. |
| Webhook | An HTTP POST that one service sends to another when something happens. GitHub sends one when a PR is opened. |
| GitHub App | An app installed on repos or orgs. It receives webhooks for all of them with one shared secret. |
| Slack bot token | A credential (`xoxb-…`) that lets our bot post in one Slack workspace. Each workspace gives a different token. |
| Repo → channel mapping | A row saying "send events for `owner/repo` to Slack channel X in workspace Y". |
| Outgoing (custom) webhook | A URL a user registers so Nexus POSTs each result there (Discord, Slack, anything). |

### AI and agent concepts

| Term | Meaning |
|---|---|
| LLM | Large language model. Here `openai/gpt-oss-120b:free`, called through OpenRouter. |
| Agent | One LLM call with a fixed role and prompt, plus the code around it. Nexus has three. |
| LangGraph `StateGraph` | A graph where each node is a function that reads a shared state dict and returns updates to it. |
| Reducer | A rule for merging a node's update into the state. `trace_events` uses `a + b`, so lists are appended, not replaced. |
| JSON mode | `response_format={"type": "json_object"}`: asks the model to answer with valid JSON. |
| Tavily | A web-search API built for LLM use. It returns URLs plus extracted text. |
| Agent trace | The list of steps (`thinking`, `tool_call`, `result`) each agent emitted. |

### Systems basics

| Term | Meaning |
|---|---|
| FastAPI | Async Python web framework. |
| `BackgroundTasks` | FastAPI feature that runs a function after the HTTP response is sent, in the same process. |
| HMAC-SHA256 | A keyed hash. Sender and receiver share a secret. Only someone with the secret can produce the right signature for a given body. |
| JWT | JSON Web Token: a signed token that says "this is user X until time T". |
| OAuth | A flow where a user approves an app on GitHub or Slack, and the app gets an access token. |
| WebSocket | A long-lived two-way connection between browser and server. |
| Polling | The browser asks the server again every few seconds. |
| Async SQLAlchemy + asyncpg | The ORM and Postgres driver used without blocking the event loop. |

### A small worked example from the domain

A PR is opened on `acme/api` with the title "Upgrade pydantic to v2". Two Nexus users mapped `acme/api`. Alice mapped it to `#backend` in workspace A. Bob, who also connected workspace A, mapped it to the same `#backend` channel and to `#alerts` in workspace B.

- The webhook creates **one** workflow (not two).
- The pipeline collects all mappings for `acme/api` across both users and removes duplicate channel IDs. Alice's and Bob's `#backend` mappings share one channel ID, so only one is kept. The result is 2 target channels, each with its own workspace's bot token.
- The Planner might return queries like "pydantic v2 migration breaking changes". The Researcher searches each query on Tavily (up to 5 results each). The Action agent writes a summary and a recommended action.
- The report is posted twice in total: once to `#backend` and once to `#alerts`.

---

## 4. Big-picture architecture

```mermaid
flowchart LR
    GH[GitHub App] -->|"POST /api/github/webhook<br/>X-Hub-Signature-256"| API[FastAPI backend]
    UI[React dashboard] -->|"POST /api/workflows/trigger<br/>Bearer JWT"| API
    API -->|"insert Workflow, WorkflowStep"| DB[(PostgreSQL)]
    API -->|"BackgroundTasks"| LG[LangGraph pipeline]
    LG --> P[Planner agent]
    P -->|research_queries| R[Researcher agent]
    R -->|research_summary| A["Action agent"]
    P & R & A -->|chat.completions| LLM[OpenRouter gpt-oss-120b]
    R -->|"search, max 5 results"| TV[Tavily]
    A -->|chat.postMessage| SL[Slack Bot API]
    LG -->|"emit_trace: insert step"| DB
    LG -->|"emit_trace: broadcast"| WS["WebSocket /ws/workflows/{id}"]
    API -->|"POST JSON, X-Nexus-Signature"| CW[Custom webhooks]
    UI -->|"GET /api/workflows, poll 5 s"| API
    WS -.->|"step events, JWT in first message"| UI
```

**In words:** there are two ways in. GitHub sends a signed webhook, or a logged-in user pastes a PR or issue URL on the Trigger page. Both create a `Workflow` row with status `pending` and start `run_workflow` as a FastAPI background task. `run_workflow` works out which Slack channels to use, then runs the LangGraph graph `START → planner → researcher → action → END`. Each agent calls the LLM. The Researcher also calls Tavily, and the Action agent calls Slack. Every agent step goes through `emit_trace`, which does two things: it broadcasts the step on the workflow's WebSocket and inserts a `WorkflowStep` row. When the graph ends, the workflow is marked `completed` or `failed`, a `workflow_completed` WebSocket event is sent, and the report is POSTed to the owner's custom webhooks. The detail page subscribes to that WebSocket with the user's JWT and appends each step as it arrives. It falls back to polling the REST API only when the socket is not open (see §6.9).

**Why this shape suits the problem:**

- The work is a fixed sequence (plan → research → write), so a linear graph is enough. No dynamic routing is needed.
- A GitHub webhook must be answered quickly. The pipeline makes three LLM calls and several searches, so it runs after the response is sent.
- Writing each step to the database makes the trace survive a page reload, and gives a record of what the AI did.
- Delivery is separate from reasoning. The Action agent only writes text. Channel resolution and Slack posting are plain code, so the AI cannot send a report to the wrong place.

---

## 5. The life of one pull request

1. **PR opened.** GitHub sends `POST /api/github/webhook` with headers `X-GitHub-Event: pull_request` and `X-Hub-Signature-256: sha256=<hex>` (`github_webhooks.py:193`).
2. **Filter.** `ping` returns `pong`. Events other than `pull_request` and `issues` are ignored. Actions outside a known set of 17 (`opened` plus 16 notify-only actions) are ignored (`:221-230`).
3. **Verify.** If `GITHUB_APP_WEBHOOK_SECRET` is set, the raw body is checked against it with `hmac.compare_digest`. Otherwise the legacy check tries each per-repo secret in `monitored_repos`. A mismatch returns **401** (`:233-257`).
4. **Find mappings.** All `RepoChannelMapping` rows for the lower-cased `owner/repo`, across **all** users. No mappings means `{"ok": true, "message": "no mappings"}`.
5. **Create one workflow** (only for `opened`). The owner is the Nexus user whose `github_username` matches the PR author. If there is none, it is the user of the first mapping. The payload holds title, URL, body, author, repo, number, state, labels, changed files, additions and deletions. Status `pending`. `run_workflow_background(id)` is queued (`:273-323`).
6. **Quick notification.** For every action, a formatted message ("🆕 *Pull Request opened* …") is posted to each unique mapped channel with that mapping's workspace token. The same event is POSTed to the custom webhooks of every user who mapped the repo. The HTTP response is `{"ok", "workflows", "sent", "errors"}`.
7. **Background run starts.** `run_workflow` sets status `running`. It loads the owner's Slack installations (newest first, preferring one with a default channel). It then builds the channel list from every mapping for the repo, removes duplicate `channel_id`s, and attaches each mapping's own workspace bot token (`graphs/pipeline.py:18-100`).
8. **Planner.** Emits `thinking`. Calls the LLM in JSON mode with the source and payload. Emits `result` with `research_queries` and `action_plan`.
9. **Researcher.** Emits `thinking` ("Researching N queries…"). Runs `search_web(q)` for all queries at once with `asyncio.gather` (Tavily, `max_results=5`). Emits `thinking` ("Synthesizing…"), calls the LLM, then emits `result` with `summary_length` and `findings_count`. If the LLM fails, it builds a summary from the PR fields instead.
10. **Action.** Emits `thinking`. The LLM returns `{summary, recommended_action, subject}`. Code strips any Markdown and builds the fixed "*Nexus Pipeline Report*" layout. For each target channel it emits `tool_call` and calls `chat.postMessage`. It then emits `result`, e.g. `"Slack: #backend: sent, #alerts: sent"`.
11. **Finish.** The workflow is set to `completed` with `result_summary` set to the action result, or to `failed` with the exception text. `completed_at` is set only on success. A `workflow_completed` event is broadcast. The final report is POSTed to the owner's active custom webhooks.
12. **Dashboard.** The detail page opens `/ws/workflows/{id}` while the status is `pending` or `running`, and its first message is `{"type": "auth", "token": <jwt>}`. When the server replies `{"event": "ready"}`, the page refetches the detail once to catch steps it missed. Each `step_*` event is then appended to the React Query cache, and the status moves from `pending` to `running`. On `workflow_completed` it sets the final status and refetches once. Polling (every 2 s) runs only while the socket is closed. The workflow list still refreshes every 5 s.

Timings: none were measured, so I do not quote any.

---

## 6. Every component explained

### 6.1 FastAPI app (`backend/app/main.py`)

- **Job:** create the app, set up the schema on startup, add CORS, and mount 7 routers: `/api/auth`, `/api/webhooks`, `/api/workflows`, `/ws`, `/api/slack`, `/api/github`, `/api/custom-webhooks`.
- **Startup:** `Base.metadata.create_all` creates missing tables. Then raw `ALTER TABLE … ADD COLUMN IF NOT EXISTS` statements add later columns, and two `DO $$ … $$` blocks drop old unique constraints. This is a hand-written migration step; there is no Alembic.
- **CORS:** `allow_origins=["*"]` with `allow_credentials=True` (a known gap, §10).

### 6.2 Database layer (`models/database.py`)

- Reads `DATABASE_URL` and stops at import if it is missing.
- Rewrites `postgresql://` to `postgresql+asyncpg://`. Removes `sslmode=require` and `channel_binding=require`, because asyncpg does not accept them as URL parameters, and passes an SSL context instead.
- `expire_on_commit=False`, so objects stay usable after commit (needed because the pipeline reads `wf` after committing).

### 6.3 GitHub webhook receiver (`api/github_webhooks.py`)

- **Job:** accept GitHub events, verify them, start a workflow for `opened`, and send quick notifications for 17 actions.
- **Two verification modes:** GitHub App mode (one secret from env) or legacy per-repo mode (secrets in `monitored_repos`).
- **Owner choice:** the PR or issue author if they have a Nexus account (case-insensitive `ilike` on `github_username`), else the first mapping's user.
- **Failure handling:** Slack errors are collected into `errors`, not raised. Custom webhook errors are logged.
- **Clever detail:** it reads the raw body with `request.body()` *before* parsing JSON. The HMAC must be computed over the exact bytes GitHub sent.

### 6.4 Manual trigger (`api/workflows.py`)

- Accepts `https://github.com/<owner>/<repo>/(pull|issues)/<n>`, using regex `GITHUB_URL_PATTERN`.
- Fetches details from the GitHub REST API (10 s timeout), using the user's stored GitHub token if there is one. This is how private repos work.
- Error message: if GitHub returns 401/403 and the user has no token, it tells them to sign in with GitHub again.
- Returns **201** `{workflow_id, status}`.
- Also serves `GET /api/workflows` (only the caller's workflows) and `GET /api/workflows/{id}` (403 if it belongs to someone else).

### 6.5 Pipeline runner (`graphs/pipeline.py`)

- **Job:** load the workflow, resolve Slack config, run the graph, save the outcome, and fan out to custom webhooks.
- **Channel resolution:** collects mappings for the repo across all users, loads any Slack installations they reference that are not the owner's, removes duplicate channel IDs, and attaches a bot token to each channel.
- **Failure handling:** any exception from the graph marks the workflow `failed` and saves `str(e)`. Custom webhook delivery runs in its own `try`.

### 6.6 The LangGraph graph (`agents/pipeline.py`, `agents/state.py`)

- `AgentState` is a `TypedDict` with 14 keys: `workflow_id`, `signal_type`, `signal_payload`, `research_queries`, `action_plan`, `research_results`, `research_summary`, `action_type`, `action_result`, `action_confirmed`, `trace_events`, `error`, `user_slack_config`, `slack_message`.
- `trace_events` uses the reducer `lambda a, b: a + b`, so each node's trace list is appended.
- Edges: `START → planner → researcher → action → END`. The graph is built and compiled on every run. Nodes are closures that capture the `ws_manager`.

### 6.7 The three agents

| Agent | Input | LLM output (JSON) | Fallback | Trace steps |
|---|---|---|---|---|
| Planner (`planner.py`) | `signal_type`, payload | `research_queries` (prompt asks 2-4), `action_plan` | Returns `{"error": …}`; the run continues with no queries | `thinking`, `result` |
| Researcher (`researcher.py`) | queries, Tavily results, payload | `research_summary`, `key_findings` | `_signal_summary()`: title, repo, author, state, size, body (first 1,200 chars) | `thinking` ×2, `result` |
| Action (`action.py`) | plan, summary, payload | `summary`, `recommended_action`, `subject` | `_fallback_message()` from the research summary, or the PR body | `thinking`, `tool_call` per channel, `result` |

All three use model `openai/gpt-oss-120b:free` through one shared `AsyncOpenAI` client with `base_url=https://openrouter.ai/api/v1` (`services/llm.py`).

**Action agent details:**

- `_plain_text()` uses 9 regex steps to remove code fences, inline code, images, links, headings, bullets, numbered lists and `* _ ~ > |`, and to squash blank lines.
- `_format_slack_report()` builds a fixed layout: title, Signal, Repo, URL, Details (state, author, change size), Summary (cut to 1,500 chars), Recommended action (cut to 700 chars).
- Token and channel fallbacks: per-channel token → the user's chosen token → env `SLACK_BOT_TOKEN`. Channels: mapped channels → the installation's default channel → env `SLACK_CHANNEL_ID`.
- If there is no token or channel, it does not fail. It returns `action_confirmed=False` with a message, and custom webhooks still get the report.
- `action_confirmed` is true if at least one channel returned `ok`.

### 6.8 Trace service (`services/trace.py`)

`emit_trace(ws_manager, workflow_id, agent, step_type, data)`:

1. Builds `{agent, step_type, data, timestamp}`.
2. Broadcasts `{"event": "step_<type>", …}` to the workflow's WebSocket clients.
3. Opens a new DB session and inserts a `WorkflowStep`. Errors here are swallowed on purpose ("Trace persistence should never break the agent pipeline").
4. Returns the event so it is also added to `trace_events` in the state.

On a normal run with N Slack channels this gives **7 + N** steps: planner 2, researcher 3, action 2 + N.

### 6.9 WebSocket channel (`services/ws_manager.py`, `api/websocket.py`, `WorkflowDetail.tsx`)

- **Backend:** `WebSocketManager` keeps a `dict[workflow_id → set[WebSocket]]`. `broadcast` sends JSON to every client and drops any that fail. The endpoint `/ws/workflows/{workflow_id}` accepts, then waits up to **10 s** (`AUTH_TIMEOUT_SECONDS`) for a first message `{"type": "auth", "token": <jwt>}`. It decodes the JWT and checks that the workflow exists and belongs to that user. Only then does it register the socket with the manager and send `{"event": "ready"}`. A missing, late, malformed, invalid or non-owner token closes the socket with code **1008** (policy violation) before it can receive any broadcast. After that, the server waits on `receive_text()` and removes the client in a `finally` block, whatever the reason for disconnecting. The token is sent as a message rather than in the URL so it stays out of access and proxy logs (`c531de4`; the first version used `?token=`, `bf1a5d1`).
- **Frontend:** `lib/useWorkflowStream.ts` builds the URL from `VITE_WS_URL`, or derives it from `VITE_BACKEND_URL` (`http` becomes `ws`, plus `/ws/`). It is enabled only while the run is `pending` or `running`.
  - `onopen`: send the auth message.
  - `ready`: mark the page live (React Query polling turns off) and refetch the detail once, so steps emitted before the socket connected are not lost.
  - `step_*`: convert the event into a `WorkflowStep` (output in `output_data`, `tool` copied to `tool_name`) and append it to the cached steps.
  - `workflow_completed`: set the status and `result_summary`, then refetch the detail and the workflow list.
  - `onclose`: mark the page not live, so 2 s polling resumes.
- **How it was checked:** the frontend builds (`bun run build`) and lint is clean. A scripted test with FastAPI's `TestClient` and a stubbed database session confirmed six rejections with 1008 (no message before the timeout, non-JSON, wrong message type, invalid token, another user's token, unknown workflow), that the owner gets `ready` and then receives a broadcast, and that the connection is removed after close. I did not run it end to end against the deployed backend.
- **Limits:** the connection map is in memory and per process, so several backend instances would need shared pub/sub. A step broadcast while the opening refetch is in flight can be missing until the completion refetch. The JWT is still the long-lived (72 h) session token.

### 6.10 Slack integration (`api/slack.py`, `tools/slack.py`)

- OAuth v2 with bot scopes `chat:write,channels:read,groups:read,channels:join`. `POST /callback` exchanges the code and **upserts** on `(user_id, team_id)`, so one user can connect several workspaces.
- Channel list: `conversations.list`, public and private, `limit=200`.
- On adding a mapping, the bot tries `conversations.join` (best effort; private channels need a manual invite). It also calls `_ensure_github_webhook` (the legacy per-repo registration, §13).
- Repo names are normalised to lower-case `owner/repo` and accept a full GitHub URL, a `.git` suffix, or a trailing slash.
- `send_slack_message` posts with `mrkdwn: true`, `unfurl_links: false`, `unfurl_media: false`.

### 6.11 Custom outgoing webhooks (`api/custom_webhooks.py`)

- CRUD plus `POST /{id}/test`. URLs are validated as `HttpUrl`. Secrets are never returned (`has_secret` only).
- `_transform_payload` detects the platform from the URL:
  - Discord: an embed. `*` becomes `**`. Text is cut at 4,000 chars (the embed limit is 4,096). Colour is green, red or blue by status.
  - Slack incoming webhook: a `section` block, cut to 3,000 chars.
  - Anything else: the raw JSON.
- If a secret is set, header `X-Nexus-Signature: sha256=<HMAC of body>`. 10 s timeout. Webhooks are sent one after another, with no retry.

### 6.12 Auth (`api/auth.py`, `utils/auth_utils.py`)

- Email/password: bcrypt hash. Sign-up returns 409 if the email exists. Sign-in returns 401 with a generic message.
- GitHub OAuth: exchange code → `/user` → `/user/emails` if the email is private → find by `github_id`, else by email (links accounts), else create. The GitHub token is stored to read private repos.
- `link-github` returns 409 if that GitHub account is linked to another Nexus user.
- JWT: HS256, 72 h expiry (commented "generous for hackathon"), `sub` = user ID. `get_current_user` uses an `HTTPBearer` header.
- GitHub App install: the frontend sends the `installation_id` from the redirect to `POST /api/auth/github-app-installed`.

### 6.13 Frontend (`frontend/src`)

- React 19 + Vite 7 + TypeScript, Tailwind 4, shadcn/ui, Framer Motion, TanStack Query 5, React Router 7.
- Routes: public `/`, `/signin`, `/signup`, `/auth/github/callback`, `/integrations/slack/callback`, `/onboarding`. Protected: `/dashboard`, `/workflow/:id`, `/trigger`, `/integrations`, `/profile`.
- `lib/api.ts` adds the JWT from `localStorage` (`nexus_token`). It turns FastAPI error `detail` (string or array) into one message and guesses a hint (`link_github`, `connect_slack`) from the text.
- React Query: `staleTime` 30 s, `retry: 1`. List poll 5 s. Detail poll 2 s only while `pending` or `running` and the WebSocket is not open.
- While a run has no steps yet, the detail page shows three placeholder steps, one per agent.

---

## 7. How the pieces talk to each other

### REST routes (32 HTTP routes + 1 WebSocket)

| Router | Method and path | Auth | Purpose |
|---|---|---|---|
| auth | `POST /api/auth/signup` | none | Email sign-up → JWT |
| auth | `POST /api/auth/signin` | none | Email sign-in → JWT |
| auth | `POST /api/auth/github` | none | GitHub OAuth code → JWT |
| auth | `POST /api/auth/link-github` | JWT | Link GitHub to current user |
| auth | `GET`/`PATCH /api/auth/me` | JWT | Read or update profile |
| auth | `POST`/`GET`/`DELETE /api/auth/github-app-installed`, `GET /github-app-status` | JWT | GitHub App installation ID |
| workflows | `GET /api/workflows`, `GET /api/workflows/{id}` | JWT | List, or detail with steps |
| workflows | `POST /api/workflows/trigger` | JWT | Start from a GitHub URL |
| webhooks | `POST /api/webhooks/ingest` | JWT | Start from a raw `{source, event_type, payload}` |
| github | `POST /api/github/webhook` | HMAC | GitHub event receiver |
| slack | `GET /auth-url`, `POST /callback`, `GET /status` | mixed | OAuth and status (`/auth-url` has no auth) |
| slack | `DELETE /disconnect/{id}`, `DELETE /disconnect`, `PUT /default-channel` | JWT | Manage workspaces |
| slack | `GET /channels/{installation_id}`, `GET /channels` | JWT | List channels |
| slack | `GET`/`POST /mappings`, `DELETE /mappings/{id}`, `POST /mappings/{id}/repair-webhook` | JWT | Repo → channel mappings |
| custom-webhooks | `GET`, `POST`, `PATCH /{id}`, `DELETE /{id}`, `POST /{id}/test` | JWT | Outgoing webhooks |
| ws | `WS /ws/workflows/{workflow_id}` | JWT in first message + owner | Live step events |

### Database tables (7)

| Table | Key columns | Notes |
|---|---|---|
| `users` | `id` UUID, `email` unique, `hashed_password` null for GitHub-only, `github_id` unique, `github_access_token`, `github_username`, `github_app_installation_id` | |
| `workflows` | `id`, `user_id`, `signal_type` (`github_pr`/`github_issue`), `signal_payload` JSON, `status` enum, `result_summary`, `created_at`, `completed_at` | |
| `workflow_steps` | `workflow_id`, `agent_name`, `step_type`, `input_data`, `output_data` JSON, `tool_name`, `duration_ms` | `input_data` and `duration_ms` are never filled |
| `slack_installations` | `user_id`, `team_id`, `team_name`, `bot_token`, `default_channel_*` | unique `(user_id, team_id)` |
| `repo_channel_mappings` | `user_id`, `installation_id`, `repo_full_name`, `channel_id`, `channel_name` | unique `(user_id, installation_id, repo_full_name, channel_id)` |
| `monitored_repos` | `user_id`, `repo_full_name`, `github_webhook_id`, `webhook_secret` | legacy per-repo webhooks |
| `custom_webhooks` | `user_id`, `name`, `url` (≤2048), `secret`, `is_active` | |

### Event and message formats

| Channel | Message |
|---|---|
| WebSocket ready | `{"event": "ready", "workflow_id"}` (after a valid auth message) |
| WebSocket step | `{"event": "step_thinking", "agent": "planner", "step_type": "thinking", "data": {...}, "timestamp": "…"}` |
| WebSocket end | `{"event": "workflow_completed", "workflow_id", "status", "result_summary"}` |
| Custom webhook (pipeline) | `{"event": "workflow_completed", "source": "nexus", "timestamp", "workflow": {id, signal_type, signal_payload, status, result_summary, report}}` |
| Custom webhook (GitHub event) | `{"event": "pull_request.opened", "source": "nexus", "timestamp", "notification", "signal": {title, url, repo, number, author, action}}` |

### External APIs

| Service | Call | Timeout in code |
|---|---|---|
| OpenRouter | `chat.completions.create`, JSON mode | SDK default |
| Tavily | `TavilySearch(max_results=5).ainvoke` | library default |
| Slack | `oauth.v2.access`, `chat.postMessage`, `conversations.list`, `conversations.join` | httpx default (5 s) |
| GitHub | OAuth token, `/user`, `/user/emails`, `/repos/.../pulls|issues/{n}`, `POST /repos/.../hooks` | 10 s fetch, 15 s hook |
| Custom URLs | POST JSON | 10 s |

---

## 8. The contract

**GitHub → Nexus.** The GitHub App must send `content_type: json` with headers `X-GitHub-Event` and `X-Hub-Signature-256`. The body must contain `repository.full_name` and `action`.

```http
POST /api/github/webhook
X-GitHub-Event: pull_request
X-Hub-Signature-256: sha256=<hmac of raw body>

{"action": "opened", "repository": {"full_name": "Acme/API"},
 "pull_request": {"title": "...", "html_url": "...", "user": {"login": "alice"}, ...}}
```

Possible replies: `200 {"ok": true, "message": "pong" | "ignored event: …" | "ignored action: …" | "no mappings"}`, `200 {"ok": true, "workflows": [...], "sent": 2, "errors": null}`, `400` (bad JSON or no repository), `401` (bad signature).

**Client → manual trigger:**

```http
POST /api/workflows/trigger
Authorization: Bearer <jwt>
{"github_url": "https://github.com/owner/repo/pull/123"}
→ 201 {"workflow_id": "…", "status": "pending"}
```

**Nexus → custom webhook receiver.** Expect JSON over POST, and answer within 10 s with a status below 400. To verify, compute `HMAC-SHA256(secret, raw_body)` in hex and compare it with `X-Nexus-Signature` after the `sha256=` prefix. There are no retries, so a failed delivery is lost.

**Browser → WebSocket.** Connect to `wss://<backend>/ws/workflows/<uuid>` and, within 10 s, send:

```json
{"type": "auth", "token": "<jwt>"}
```

The token must belong to the workflow's owner, or the server closes with code 1008. On success the server sends `{"event": "ready", "workflow_id": "…"}`, then the step and completion events from §7. After the handshake, anything the client sends is read and ignored.

---

## 9. How the core logic works

The core is not one formula but two small algorithms: **how a webhook is trusted** and **how one event becomes exactly one delivery per channel**.

### 9.1 Signature check

```
expected  = "sha256=" + hex( HMAC_SHA256(key = secret, message = raw_request_body) )
accept    = compare_digest(expected, header["X-Hub-Signature-256"])
```

Worked example (I ran it with Python's `hmac`): secret `my-secret`, body `{"action":"opened"}`
→ `sha256=6e862694630eef7c97c7d4f30c782ee08d3f4f75e278d2c1f88a0ef4dfd43ebe`.
Change one byte of the body and the digest is completely different, so the request is rejected. `compare_digest` takes the same time whether the first or last character differs, so timing does not leak the correct value.

### 9.2 Fan-out: one event → one run → unique channels

```
mappings  = all RepoChannelMapping where repo_full_name == lower(event.repo)     # every user
owner     = user with github_username ILIKE pr.author  else  mappings[0].user
workflow  = ONE Workflow(owner)                                                 # only on "opened"
channels  = []
for m in mappings:
    if m.channel_id seen: skip
    channels += {id: m.channel_id, token: installation(m).bot_token}
send report to each channel with its own token
```

Worked example: 3 mappings for `acme/api` (Alice → C1 in workspace A, Bob → C1, Bob → C2 in workspace B). Then workflows = 1, LLM calls = 3, Slack posts = 2 (C1, C2), trace steps = 7 + 2 = 9.

**The first approach that failed** (commit `aa86f25`) made one workflow per mapped user. With Alice and Bob mapped, that is 2 workflows → 6 LLM calls and twice the Tavily searches for the same PR, plus two separate traces for one event. I changed it to one workflow per event (`f06b0c1`) and moved channel collection into the pipeline with de-duplication (`f1e93ca`).

### 9.3 Making LLM output safe to post

```
try:   result = json.loads(LLM(..., response_format=json_object))
except / empty: use deterministic fallback built from the PR fields
text  = _plain_text(result.summary)        # strip Markdown: 9 regex passes
post  = _format_slack_report(signal, text[:1500], action[:700])
```

The model only fills two text fields. The layout, links and limits are code.

---

## 10. Security and isolation

| Protection | Where | Why |
|---|---|---|
| HMAC-SHA256 check on GitHub webhooks, constant-time compare | `github_webhooks.py:35` | Only GitHub (with the secret) can start runs |
| Raw body hashed before JSON parsing | `:199` | The signature covers the exact bytes |
| bcrypt password hashes | `auth_utils.py:16` | Stolen DB rows do not give passwords |
| JWT on every user route | `get_current_user` | Identifies the caller |
| WebSocket requires the owner's JWT in the first message, else close 1008; token never in the URL | `api/websocket.py` | Only the owner can watch a run's live trace |
| Ownership checks on workflows, installations, mappings and webhooks | e.g. `workflows.py:59`, `slack.py:407` | A user cannot read or change another user's rows by ID |
| Custom webhook secrets never returned; optional HMAC on outgoing posts | `custom_webhooks.py` | Receivers can verify Nexus sent the call |
| `.env` files are git-ignored | `backend/.gitignore`, `frontend/.gitignore` | Keys are not committed |
| Deterministic Slack layout, Markdown stripped | `action.py` | The model cannot inject links or formatting into the report |

**Honest gaps:**

1. **Mappings do not prove repo access.** Any user can map any `owner/repo`. If the GitHub App is installed on that repo by someone else, the mapper's channels get its PR notifications and reports, including private titles and bodies.
2. **Secrets stored in plain text:** Slack bot tokens, GitHub access tokens, webhook secrets.
3. **CORS** allows `*` with credentials.
4. **JWT fallback secret.** If `JWT_SECRET` is unset, a hard-coded default is used.
5. **SSRF risk.** Custom webhook URLs can point anywhere, including internal addresses.
6. **Prompt injection.** The PR body goes straight into the LLM prompt. The damage is limited because the model cannot choose channels or call tools, but it can shape the report text.
7. **No rate limits** on sign-in or trigger. The JWT is kept in `localStorage`. The WebSocket reuses that same 72 h token.

---

## 11. Deployment

```
           Browser
              │ HTTPS
              ▼
   ┌───────────────────────┐        GitHub App webhook (HTTPS, HMAC)
   │ Vercel: React SPA     │                    │
   │ rewrites /(.*) →      │                    ▼
   │ /index.html           │──REST/WS──► ┌────────────────────────┐
   └───────────────────────┘             │ Render: FastAPI (1 app)│
                                         │ background tasks       │
                                         │ in-process WS manager  │
                                         └─────┬────────┬─────────┘
                                               │        │ HTTPS
                                   asyncpg+SSL │        ├─► OpenRouter (LLM)
                                               ▼        ├─► Tavily (search)
                                   PostgreSQL (Neon,    ├─► Slack API
                                   per README)          └─► Custom webhooks
```

- **Frontend:** Vercel. `frontend/vercel.json` rewrites every path to `index.html` so client-side routes work on reload. Live at https://nexus-frontend-jet.vercel.app.
- **Backend:** Render (confirmed by me). The Render service settings are not in the repo. `backend/vercel.json` is left over from an early attempt (`c0a2559`).
- **Database:** PostgreSQL. The README says Neon. The code strips Neon-style `sslmode`/`channel_binding` URL parameters and connects with SSL.
- **Config:** environment variables only (names in §19).
- **CI:** `workflow-check.yml` runs frontend typecheck and build on PRs to `master`. `todo-to-issues.yml` turns `TODO` comments into GitHub issues. There is no backend CI.

**Trade-offs:** one process keeps things simple (no queue, no broker). But background tasks and WebSocket connections live in that process. A restart loses runs that are in progress, and a second instance would not share WebSocket clients.

---

## 12. Technology choices and why

| Choice | Why (my reason, or property of the tech) | Alternative |
|---|---|---|
| LangGraph `StateGraph` | **My reason:** I considered CrewAI, but with 24 hours I chose the simpler LangGraph graph. Property: typed shared state and explicit edges. | **CrewAI (considered, not chosen).** It is still listed in `pyproject.toml` but never imported. |
| FastAPI + `BackgroundTasks` | Async I/O fits a workload that mostly waits on LLM, search and Slack calls; background tasks answer webhooks fast. | Common alternative: Celery or RQ with Redis |
| OpenRouter + `gpt-oss-120b:free` | OpenAI-compatible API (the `openai` SDK just changes `base_url`); free tier. | Common alternative: a paid model API directly |
| Tavily | Search API that returns extracted page text, with a LangChain wrapper. | Common alternative: SerpAPI, Bing |
| PostgreSQL + async SQLAlchemy | Relational data (users, mappings) plus JSON columns for payloads. | Common alternative: MongoDB |
| GitHub App webhooks | One secret for all repos; no repo-admin token needed per repo (§13). | Per-repo webhooks (we built this first) |
| React + Vite + TanStack Query | Fast dev server; Query handles caching and polling. | Common alternative: Next.js |
| JWT (HS256) | Stateless auth; no session store. | Common alternative: server sessions |

---

## 13. Real problems I hit and how I solved them

All stories below come from the git history. I do not remember how each problem was first noticed, so I describe what the commits show.

### 13.1 One GitHub event, many Nexus users (full STAR)

- **Situation:** Nexus is multi-tenant. Several users can map the same repo to their own Slack workspaces and channels, and one GitHub event must reach all of them.
- **Task:** turn one webhook into the right number of pipeline runs and Slack posts, with the correct bot token for each workspace, and with webhooks that work for users who are not repo admins.
- **Action:**
  1. The first webhook code (`aa86f25`) created one workflow per mapped user, so the same PR started several full pipeline runs. I changed it to **one workflow per event** (`f06b0c1`). The owner became the first mapping's user. Later the PR author is preferred if they have a Nexus account.
  2. Because one run now had to serve everyone, I moved channel resolution into `run_workflow`. It loads mappings for the repo across all users, loads installations that belong to other users, removes duplicate `channel_id`s, and attaches a bot token to each channel (`f1e93ca`).
  3. Registering webhooks repo by repo was fragile. `_ensure_github_webhook` needed a GitHub token with **admin** access to each repo. GitHub returns **422** when a hook already exists. Several Nexus users watching one repo had to share one secret, because GitHub signs each hook's deliveries with a single secret (`2c53715`, `aa86f25`, `18917f3`). I switched to a **GitHub App** verified with a single `GITHUB_APP_WEBHOOK_SECRET`, kept per-repo secrets as a fallback, and removed the per-repo registration UI (`292c0e3`, `a5d1189`).
- **Result:** one event leads to one run, three LLM calls, and one post per unique channel. Repo owners install the app once instead of each user registering hooks. This is verified by reading the code paths; I did not measure it.

### 13.2 Free LLM returning nothing or broken JSON

- **Cause:** the free model sometimes returned `None` content or invalid JSON, and `json.loads` crashed the node.
- **Fix:** guard against empty responses in all three agents (`62aa8cf`). Add a fallback report in the Action agent (`374691f`) and a PR-based summary in the Researcher (`653a485`).

### 13.3 Slack reports rendered badly

- **Cause:** the model wrote Markdown (`#`, `**`, tables), which Slack's `mrkdwn` does not render.
- **Fix:** I changed the prompt to ask for plain text only. Code strips any Markdown that remains and builds the report layout itself, with length caps (`f61e87b`, `653a485`).

### 13.4 Trace only appeared after the run finished

- **Cause:** at first, trace events were saved as `WorkflowStep` rows only after the whole graph returned, so the dashboard showed nothing during a run.
- **Fix:** `emit_trace` now inserts each step as it happens, with its own session. The bulk insert was removed, and the frontend shows placeholder steps until the first real one arrives (`653a485`).

### 13.5 Repo names not matching

- **Cause:** GitHub sends `full_name` with its real case (`Acme/API`), while users typed URLs or other cases, so lookups missed.
- **Fix:** `_normalize_repo_full_name` accepts `owner/repo` or a URL and lower-cases it. Webhook payloads are lower-cased too (`18917f3`).


### 13.6 Live trace that only reached the console

- **Cause:** the backend broadcast every step, but the first frontend client (`6f3ee9b`) only logged the events. The page still depended on 2 s polling. The socket also accepted anyone who knew a workflow ID.
- **Fix:** the socket now requires the owner's JWT and closes with 1008 otherwise. The first version passed the token as `?token=` (`bf1a5d1`). An automated security review pointed out that URLs end up in access logs, so I moved the token into the first message and authorize before registering the socket (`c531de4`). A `useWorkflowStream` hook appends events to the React Query cache, turns polling off while the socket is open, and refetches on connect and on completion to stay consistent (`bf1a5d1`).
---

## 14. What was verified

No performance or quality numbers were measured, so there is no metrics table.

What I checked while writing this report:

| Check | Result |
|---|---|
| `python3 -m py_compile` on all tracked backend `.py` files | Passed |
| HMAC worked example (§9.1) recomputed with Python | Matches |
| Routes, tables, limits and timeouts | Read from source; file references given above |
| Automated tests | **None exist** in the repo |
| Frontend build (`bun run build`) and lint of the changed files | Passed |
| WebSocket auth and broadcast, scripted with `TestClient` and a stubbed DB | 6 rejections with 1008; owner gets `ready` and the event; cleanup after close |

What is **working**, from the code: email and GitHub login, Slack OAuth with several workspaces, repo → channel mappings, GitHub App webhook intake for PRs and issues, the three-agent pipeline with fallbacks, Slack delivery, custom webhooks with Discord/Slack formatting, saved traces, and the live trace over an authenticated WebSocket, with polling as a fallback (commits `bf1a5d1`, `c531de4`).

**Partly built:** nothing in the main flow. The WebSocket was checked with a scripted test against a stubbed database and a frontend build, not end to end against the deployed backend (§6.9).

**Placeholder or unused:** `tools/email_tool.py` (imported, never called), `tools/fetch_url.py` (never called), the `crewai` dependency, `WorkflowStep.input_data` and `duration_ms` (never filled), the `subject` field returned by the Action agent (never used), and `/api/webhooks/ingest` (has a frontend hook, `useIngestWebhook`, that no page uses).

---

## 15. Limitations

1. **No tests.** Fix: unit tests for `_verify_signature`, `_plain_text`, channel de-duplication and repo normalisation, plus a graph test with a mocked LLM.
2. **Mappings do not check repo access.** Fix: when a mapping is created, check that the GitHub App installation covers the repo and that the user can see it.
3. **WebSocket is single-instance.** Connections live in one process, and a step can be missed while the opening refetch is in flight (it reappears on the completion refetch). Fix: Redis pub/sub between instances, and send stored steps when a client connects.
4. **In-process background tasks.** A restart loses running workflows (they stay `running` forever). There are no retries. Fix: a job queue (e.g. Redis + RQ/Arq) with retries and a sweeper for stale runs.
5. **Planner errors are not surfaced.** If the planner returns `error`, the graph continues with zero queries and the run can still end `completed`. Fix: a conditional edge to an error node and `failed` status.
6. **Secrets in plain text.** Fix: encrypt tokens at rest (e.g. with a KMS key or Fernet).
7. **Schema changes by raw `ALTER TABLE` at startup.** Fix: Alembic migrations.
8. **Delivery is sequential with no retries.** Slack posts and webhook POSTs run one after another. Fix: `asyncio.gather` with per-call timeouts and a retry queue.
9. **Duplicate webhook deliveries are not detected.** GitHub can redeliver the same event. Fix: store `X-GitHub-Delivery` and ignore repeats.
10. **Graph is rebuilt every run** and **wildcard CORS** is enabled. Fix: compile the graph once; restrict origins to the Vercel domain.
11. **No duration data.** `duration_ms` is never set, so the trace cannot show step timing. Fix: time each node and store it.

---

## 16. How I would scale it / future work

- **Queue first.** Move `run_workflow` to a worker queue. Then the web process only accepts webhooks, and workers can scale on their own.
- **Shared pub/sub for WebSockets.** With more than one instance, broadcast through Redis pub/sub so any instance can reach the browser.
- **Short-lived socket tickets.** Replace the 72 h session JWT in the auth message with a single-use ticket bound to one workflow.
- **Use the code.** Fetch the PR diff (`/pulls/{n}/files`) and give it to the Planner, so the research is about the actual change, not only the title and body.
- **Cost and limits.** Cache Tavily results per query, set a token budget per run, and add per-user rate limits.
- **Isolation.** Verify repo access on mappings and encrypt stored tokens.
- **Observability.** Step durations, LLM token counts and success rates per agent. These would give the first real metrics.

---

## 17. Interview questions and answers

**Q1. Walk me through what happens when a PR is opened.**
GitHub sends a signed webhook to `/api/github/webhook`. We verify the HMAC over the raw body, find every repo → channel mapping, and create one workflow. A background task then runs a LangGraph graph: the Planner writes search queries, the Researcher runs them in parallel on Tavily and summarises, and the Action agent writes a report that code formats and posts to each unique Slack channel. Each step is saved and broadcast so the dashboard can show it.

**Q2. Why three agents instead of one big prompt?**
Each step has a different job and a different failure mode. Splitting them lets the Researcher run real web searches between two LLM calls, and lets each step have its own fallback. It also gives a readable trace: you can see the queries the Planner chose before judging the report.

**Q3. Why LangGraph and not CrewAI?**
I did consider CrewAI. It was a 24-hour hackathon, and our flow is a fixed three-step chain, so I went with the simpler LangGraph `StateGraph`. CrewAI is still listed as a dependency, but nothing imports it, so it should be removed.

**Q4. How do you stop someone faking a GitHub webhook?**
GitHub signs the raw body with HMAC-SHA256 using a shared secret. We recompute it and compare with `hmac.compare_digest`, which takes constant time. A wrong or missing signature gets a 401 before anything is written.

**Q5. What was the hardest problem?**
Multi-tenant fan-out. Several users can map the same repo, and our first version started one full pipeline per user. I changed it to one run per event, with the pipeline collecting all mapped channels, removing duplicate channel IDs and using each workspace's own bot token. I also moved from per-repo webhooks, which needed repo-admin tokens and a shared secret, to a GitHub App with one secret.

**Q6. The LLM is free and unreliable. How do you handle that?**
All three calls use JSON mode, and each has a fallback. If the Researcher's call fails, we build a summary from the PR fields. If the Action call fails, we build the report from the research summary or the PR body. The model only fills two text fields, and code strips Markdown and builds the Slack layout.

**Q7. Is the live trace real-time?**
Yes. Each step is broadcast over a WebSocket the moment an agent emits it, and the detail page appends it to the React Query cache. The socket requires the user's JWT and checks that they own the workflow. Polling every 2 seconds is only a fallback when the socket is closed, and the page refetches once on connect and once on completion to stay consistent with the database.

**Q8. What breaks first under load?**
The single process. Pipelines run as in-process background tasks, each doing three LLM calls plus searches. Many PRs at once would compete for one event loop and the free model's rate limits. A restart would also lose any running workflows. A queue with separate workers is the first fix.

**Q9. What happens if Nexus restarts mid-run?**
The workflow stays `running` because nothing resumes it. There is no retry or sweeper. I would move runs to a durable queue and mark stale `running` rows as failed on startup.

**Q10. How do you avoid posting the same report twice?**
One workflow is created per event (only on `opened`), and channels are de-duplicated by `channel_id` before posting. What we do not handle is GitHub redelivering the same event. For that I would store the `X-GitHub-Delivery` ID and skip repeats.

**Q11. How is one user's data isolated from another's?**
REST routes check ownership: workflows, installations, mappings and webhooks are all filtered by `user_id`. The live WebSocket also checks the JWT and the workflow's owner. The main gap is that mappings do not prove you can access the repo. I would fix that before calling it production-ready.

**Q12. Why did you choose the PR author as the workflow owner?**
The workflow needs one owner for the dashboard and custom webhooks. If the PR author has a Nexus account linked by GitHub username, it makes sense that they see it. Otherwise we fall back to the first user who mapped the repo. The report still goes to every mapped channel either way.

**Q13. Why save traces to the database and also send them over WebSocket?**
The database makes the trace permanent, so you can reload the page or look at an old run. The WebSocket pushes steps instantly. The database is also how the page catches up: it refetches once when the socket opens, so steps from before the connection are not lost. Saving each step as it happens also fixed an early bug where nothing appeared until the run finished.

**Q14. How did you test it?**
Honestly, there are no automated tests. We tested by hand during the hackathon by opening PRs and using the Trigger page. The first tests I would add are for signature checking, Markdown stripping, channel de-duplication and the graph with a mocked LLM.

**Q15. What would you do differently?**
Write the job queue and the access checks on mappings from the start, and add a few core tests before adding features. I would also send the actual diff to the Planner, so the research is about the code change and not just the PR text.

**Q16. Why not just use GitHub Actions to call an LLM?**
An Action runs inside one repo's CI and would need to be added to every repo, with secrets in each. Nexus is a hosted service: you install the app once, map repos to channels in a UI, connect several Slack workspaces, and see every run's trace in one dashboard.

---

## 18. The 3 weakest points an interviewer is likely to attack

### 18.1 Tenant isolation is incomplete

- **The attack:** "You say it's multi-tenant. Can I map *your* private repo to *my* Slack channel and read your PRs?"
- **Why it is a fair criticism:** `POST /api/slack/mappings` only normalises the repo name. It never checks that the user can access the repo. The webhook handler and `run_workflow` send to every mapping for that repo name across all users. Also, Slack and GitHub tokens are stored in plain text.
- **How to answer:** "Yes, that's a real gap. We built the fan-out so several people could follow one repo, but in a 24-hour build we didn't add a check that the person creating a mapping can see the repo. The REST routes do check ownership of each row, but the mapping itself isn't verified. The fix is to check, when the mapping is created, that our GitHub App installation covers the repo and that the user's GitHub token can read it."
- **Likely follow-up:** "How would you verify access?" Call `GET /repos/{owner}/{repo}` with the user's GitHub token, and check that the repo is in the App installation's repository list. Reject the mapping if either check fails.

### 18.2 No tests and no measurements

- **The attack:** "How do you know any of this works, or works well?"
- **Why it is a fair criticism:** the repo has no test files. CI only typechecks and builds the frontend. Nothing measures latency, cost or report quality, and `duration_ms` is never filled.
- **How to answer:** "Fair. It was a 24-hour hackathon and we tested by hand: opening real PRs and triggering from URLs. So I can say which paths work end to end, but I can't give you numbers. The first things I'd add are unit tests for signature checking, Markdown stripping and channel de-duplication, a graph test with a mocked LLM, and step timings stored in `duration_ms` so we can measure run time."
- **Likely follow-up:** "How would you test the LLM part?" Mock the client to return valid JSON, empty content and invalid JSON, and check that each agent's fallback produces a report. Test prompt quality separately, with a small set of saved PRs.

### 18.3 Fragile background execution

- **The attack:** "What happens if your server restarts while three PRs are being processed?"
- **Why it is a fair criticism:** runs are FastAPI `BackgroundTasks` in the web process. There is no queue, no retry, and no recovery for rows stuck in `running`. A planner error is stored in state but never checked, so a run with zero research can still be marked `completed`.
- **How to answer:** "They're lost, and those rows stay `running`. Background tasks were the fastest way to answer webhooks quickly during the hackathon, and I didn't weigh other options then. The fix is a durable queue with workers and retries, a startup sweep that fails stale runs, and a conditional edge in the graph so a planner error ends in a `failed` state."
- **Likely follow-up:** "Why not just retry inside the task?" A retry inside the same process still dies with the process. Retries need to live in something that outlives it, like a queue with an acknowledgement.

---

## 19. How to run it

Backend (Python 3.12+; the repo has both `pyproject.toml`/`uv.lock` and a large `requirements.txt`):

```bash
cd backend
uv sync                       # or: python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
# create backend/.env with the variables below
uv run fastapi dev app/main.py   # serves http://localhost:8000
```

Backend environment variables (names only):

| Variable | Used for |
|---|---|
| `DATABASE_URL` | Postgres (required; startup fails without it) |
| `JWT_SECRET` | JWT signing |
| `OPENROUTER_API_KEY` | LLM |
| `TAVILY_API_KEY` | Search (read by `langchain_tavily`) |
| `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_SECRET` | GitHub login |
| `GITHUB_APP_WEBHOOK_SECRET` | GitHub App signature check (if unset, legacy per-repo mode) |
| `SLACK_CLIENT_ID`, `SLACK_CLIENT_SECRET` | Slack OAuth |
| `BACKEND_PUBLIC_URL` | Legacy per-repo webhook registration |
| `SLACK_BOT_TOKEN`, `SLACK_CHANNEL_ID` | Optional dev fallback for Slack |

Frontend:

```bash
cd frontend
bun install      # or npm install
bun run dev      # http://localhost:5173
```

Frontend variables: `VITE_BACKEND_URL`, `VITE_GITHUB_OAUTH_CLIENT_ID`, `VITE_GITHUB_APP_SLUG`, `VITE_WS_URL` (optional, e.g. `ws://127.0.0.1:8000/ws/`; if unset, it is derived from `VITE_BACKEND_URL`).

Then: sign up → link GitHub → connect Slack → map `owner/repo` to a channel → install the GitHub App → open a PR, or paste a PR URL on `/trigger`.

---

## 20. Repository map

```
nexus/
├── backend/
│   ├── app/
│   │   ├── main.py                 # app, CORS, routers, startup schema changes
│   │   ├── agents/
│   │   │   ├── state.py            # AgentState (14 keys), trace reducer
│   │   │   ├── pipeline.py         # LangGraph graph: planner → researcher → action
│   │   │   ├── planner.py          # queries + action plan
│   │   │   ├── researcher.py       # parallel Tavily search + synthesis
│   │   │   └── action.py           # report text, Markdown stripping, Slack posting
│   │   ├── graphs/pipeline.py      # run_workflow: status, channel resolution, fan-out
│   │   ├── api/
│   │   │   ├── github_webhooks.py  # signed GitHub intake
│   │   │   ├── workflows.py        # list/detail/trigger
│   │   │   ├── webhooks.py         # /ingest + background runner
│   │   │   ├── slack.py            # OAuth, channels, mappings, legacy hook registration
│   │   │   ├── custom_webhooks.py  # outgoing webhooks + platform formatting
│   │   │   ├── auth.py             # email/GitHub auth, GitHub App install id
│   │   │   └── websocket.py        # /ws/workflows/{id}, JWT + owner check
│   │   ├── services/               # llm.py, trace.py, ws_manager.py
│   │   ├── tools/                  # tavily.py, slack.py (+ unused email_tool, fetch_url)
│   │   ├── models/                 # SQLAlchemy tables + Pydantic schemas
│   │   └── utils/auth_utils.py     # bcrypt, JWT, get_current_user
│   ├── pyproject.toml, uv.lock, requirements.txt, vercel.json (unused)
├── frontend/
│   ├── src/pages/                  # Dashboard, WorkflowDetail, Trigger, Integrations, ...
│   ├── src/lib/                    # api.ts, queries.ts, useWorkflowStream.ts, auth-context.tsx
│   ├── src/components/             # layout, trace, workflow, landing, ui (shadcn)
│   └── vercel.json                 # SPA rewrite
├── .github/workflows/              # frontend checks, TODO → issues
└── .mds/                           # planning and architecture notes
```

---

## 21. Glossary

- **Action agent:** third node; writes the report and posts to Slack.
- **`action_confirmed`:** true if at least one Slack post succeeded.
- **Agent trace:** saved list of agent steps for one workflow.
- **BackgroundTasks:** FastAPI's run-after-response feature, in-process.
- **Bot token:** Slack credential for one workspace.
- **CORS:** browser rule for which sites may call an API.
- **Custom webhook:** a user-registered URL that receives Nexus results.
- **Fan-out:** sending one event to many destinations.
- **GitHub App:** installable GitHub integration with one webhook secret.
- **HMAC-SHA256:** keyed hash used to sign webhook bodies.
- **JSON mode:** asking the LLM for a valid JSON object.
- **JWT:** signed token that proves who the user is.
- **LangGraph:** library for building agent workflows as graphs.
- **Mapping:** link from `owner/repo` to a Slack channel.
- **OpenRouter:** API gateway to many LLMs with an OpenAI-compatible interface.
- **Planner:** first node; writes search queries and a plan.
- **Polling:** asking the server again on a timer.
- **Reducer:** rule that merges a node's output into graph state.
- **Researcher:** second node; searches the web and summarises.
- **SSRF:** making a server call internal URLs on an attacker's behalf.
- **Tavily:** web-search API for LLM apps.
- **WebSocket:** persistent two-way browser-server connection.
- **Workflow:** one pipeline run for one signal.
- **WorkflowStep:** one saved trace event.

---

## 22. Numbers worth remembering

| Number | What it is | Source |
|---|---|---|
| 3 | Agents, and LLM calls per run | `agents/pipeline.py` |
| 2-4 | Search queries the Planner is asked for (not enforced) | `planner.py:16` |
| 5 | Tavily results per query | `tools/tavily.py:6` |
| 7 + N | Trace steps per normal run, N = Slack channels | §6.8 |
| 17 | GitHub actions handled (1 starts a run, 16 notify only) | `github_webhooks.py:221` |
| 1,200 / 1,500 / 700 | Char caps: fallback body, summary, recommended action | `researcher.py:35`, `action.py:78,81` |
| 4,000 / 3,000 | Char caps for Discord / Slack incoming webhooks | `custom_webhooks.py` |
| 10 s / 15 s | Timeouts: GitHub fetch and custom webhooks / hook registration | `workflows.py:130`, `slack.py:601` |
| 72 h | JWT lifetime (HS256) | `auth_utils.py:28` |
| 2 s / 5 s | Fallback poll for detail when the socket is closed / workflow list | `queries.ts` |
| 1008 / 10 s | WebSocket close code for a bad auth message / time allowed to send it | `api/websocket.py` |
| 30 s | React Query stale time | `App.tsx` |
| 200 | Max Slack channels listed | `slack.py` |
| 4 | Slack bot scopes | `slack.py:73` |
| 7 | Database tables | `models/` |
| 32 + 1 | HTTP routes + WebSocket route | §7 |
| ~3,150 | Lines of backend Python | `wc -l` |
| 138 | Commits; team of 4 | `git log` |
| 24 h | Hackathon length (May 2026) | author |
