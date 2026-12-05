# AI News Aggregator (NewsAI)

[![CI](https://github.com/Atharva0506/news-app/actions/workflows/ci.yml/badge.svg)](https://github.com/Atharva0506/news-app/actions/workflows/ci.yml)
[![Health Check](https://github.com/Atharva0506/news-app/actions/workflows/health-check.yml/badge.svg)](https://github.com/Atharva0506/news-app/actions/workflows/health-check.yml)
![Python](https://img.shields.io/badge/Python-3.11-blue?logo=python)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react)
![FastAPI](https://img.shields.io/badge/FastAPI-0.165-009688?logo=fastapi)
![LangGraph](https://img.shields.io/badge/LangGraph-Agents-orange)
![Solana](https://img.shields.io/badge/Solana-Payments-9945FF?logo=solana)
![License](https://img.shields.io/badge/License-MIT-green)

A next-generation AI-powered news platform that aggregates, classifies, and summarizes news in real-time using a multi-agent LangGraph pipeline. Features a polished, production-grade dashboard with deep analysis streaming, an AI Chat Assistant, social sharing, personalized onboarding, and premium subscription tiers via Solana payments.

👉 **Live Demo:** [https://newsai.atharvanaik.me/](https://newsai.atharvanaik.me/)
👉 **Blog Post:** [https://atharvanaik.me/posts/news-ai](https://atharvanaik.me/posts/news-ai)

> [!NOTE]
> This app uses **Free Tier APIs** for the LLMs (Google Gemini, with Groq as fallback) and public RSS feeds for news. You may encounter rate limits or slow responses during peak usage. Thanks for understanding!

## 🎬 Demo

> **[Watch the Live Demo →](https://newsai.atharvanaik.me/)**

## 🏗️ Architecture

### Application Architecture

```mermaid
graph TB
    subgraph Client["Frontend — React + Vite"]
        UI[Shadcn UI + Tailwind + Framer Motion]
        Auth_FE[Auth Context]
        Wallet[Solana Wallet Adapter]
        SSE[SSE Stream Consumer]
        PWA[PWA — Offline Support]
    end

    subgraph API["Backend — FastAPI"]
        direction TB
        Routes[API Routes<br/>auth · news · ai · payments · chat · support · share · onboarding]
        Middleware[Middleware Stack<br/>CORS → Error Handler → GZip]
        RateLimit[Rate Limiter — SlowAPI]
    end

    subgraph AI["AI Pipeline — LangGraph"]
        direction LR
        Collector[Collector<br/>Quality Filter] --> Classifier[Classifier<br/>Category + Sentiment]
        Classifier --> Summarizer[Summarizer<br/>Short + Detail]
        Summarizer --> Bias[Bias Analyzer<br/>Premium Only]
    end

    subgraph Data["Data Layer"]
        PG[(PostgreSQL — Neon<br/>Users · Articles · Payments · Shares)]
        Redis[(Redis<br/>Cache — Optional)]
        Alembic[Alembic Migrations]
    end

    subgraph External["External Services"]
        Gemini[Google Gemini 2.5 Flash]
        Groq[Groq — gpt-oss-20b Fallback]
        RSS[RSS Feeds<br/>News Data]
        Solana[Solana<br/>devnet or mainnet]
        Resend[Resend<br/>Email]
    end

    UI --> Routes
    SSE -.->|Server-Sent Events| Routes
    Auth_FE --> Routes
    Wallet --> Routes
    Routes --> AI
    Routes --> PG
    Routes --> Redis
    AI --> Gemini
    AI -.->|Fallback| Groq
    Routes --> RSS
    Routes --> Solana
    Routes --> Resend
    Alembic --> PG
```

### Current Deployment

> Deployed on free-tier infrastructure to minimize costs while maintaining production-grade reliability.

```mermaid
graph LR
    subgraph User["End User"]
        Browser[Browser / PWA]
    end

    subgraph Vercel["Vercel — Frontend"]
        CDN[Edge CDN]
        SPA["React SPA<br/>Static Assets"]
    end

    subgraph Render["Render — Backend"]
        Docker["Python web service<br/>Gunicorn + Uvicorn<br/>alembic upgrade on start"]
        Health["/health Endpoint<br/>Keep-Alive Ping"]
    end

    subgraph Neon["Neon — Database"]
        PG_Cloud[("PostgreSQL<br/>Serverless")]
    end

    subgraph Services["External Services"]
        GeminiAPI[Google Gemini API]
        GroqAPI[Groq API]
        SolanaRPC[Solana RPC]
        ResendAPI[Resend Email]
    end

    Browser -->|HTTPS| CDN
    CDN --> SPA
    SPA -->|API Calls| Docker
    Docker --> PG_Cloud
    Docker --> GeminiAPI
    Docker -.->|Fallback| GroqAPI
    Docker --> SolanaRPC
    Docker --> ResendAPI

    style Vercel fill:#000,stroke:#fff,color:#fff
    style Render fill:#46E3B7,stroke:#333,color:#000
    style Neon fill:#0A0A0A,stroke:#00E599,color:#00E599
```

### Production-Scale Cloud Architecture (AWS)

> [!NOTE]
> The architecture below represents the **designed production-scale deployment** using AWS managed services. Due to cost constraints, the application currently runs on Render + Vercel free tiers (shown above). This design documents how the system would be deployed at scale with proper infrastructure.

```mermaid
graph TB
    subgraph Users["Users"]
        Client[Browser / PWA]
    end

    subgraph AWS["AWS Cloud"]
        subgraph Edge["Edge Layer"]
            R53[Route 53<br/>DNS]
            CF[CloudFront<br/>CDN + WAF]
        end

        subgraph Frontend_Infra["Frontend"]
            S3["S3 Bucket<br/>React Static Assets"]
        end

        subgraph Compute["Compute Layer"]
            ALB["Application Load Balancer<br/>HTTPS Termination"]
            subgraph ECS["ECS Fargate Cluster"]
                Task1["FastAPI Container<br/>Task 1"]
                Task2["FastAPI Container<br/>Task 2"]
            end
        end

        subgraph Data_Layer["Data Layer"]
            RDS[("RDS PostgreSQL<br/>Multi-AZ")]
            ElastiCache[("ElastiCache Redis<br/>Cluster Mode")]
        end

        subgraph Monitoring["Observability"]
            CW[CloudWatch<br/>Logs + Metrics]
            XRay[X-Ray<br/>Tracing]
        end

        subgraph CI["CI/CD"]
            ECR[ECR<br/>Container Registry]
            GHA[GitHub Actions<br/>Build + Test]
        end
    end

    subgraph ExtSvc["External Services"]
        Gemini_AWS[Google Gemini API]
        Groq_AWS[Groq API - Fallback]
        Solana_AWS[Solana RPC]
        Resend_AWS[Resend Email API]
    end

    Client -->|HTTPS| R53
    R53 --> CF
    CF -->|Static| S3
    CF -->|/api/*| ALB
    ALB --> Task1
    ALB --> Task2
    Task1 --> RDS
    Task1 --> ElastiCache
    Task2 --> RDS
    Task2 --> ElastiCache
    Task1 --> Gemini_AWS
    Task1 -.->|Fallback| Groq_AWS
    Task1 --> Solana_AWS
    Task1 --> Resend_AWS
    ECS --> CW
    GHA -->|Push Image| ECR
    ECR -->|Deploy| ECS

    style AWS fill:#232F3E,stroke:#FF9900,color:#fff
    style Edge fill:#1A73E8,stroke:#fff,color:#fff
    style Compute fill:#FF9900,stroke:#232F3E,color:#000
    style Data_Layer fill:#3B48CC,stroke:#fff,color:#fff
```

### CI/CD Pipeline

```mermaid
graph LR
    subgraph Trigger["Trigger"]
        Push[Push to main/develop]
        PR[Pull Request to main]
    end

    subgraph Backend_CI["Backend CI"]
        direction TB
        Py[Setup Python 3.11]
        Deps_B[Install Dependencies]
        Lint_B[Ruff Lint]
        PG_Test[("PostgreSQL Service<br/>Test DB")]
        Migrate[Alembic Migrations]
        Test[Pytest + Coverage]
        Py --> Deps_B --> Lint_B --> Migrate --> Test
        PG_Test -.-> Migrate
    end

    subgraph Frontend_CI["Frontend CI"]
        direction TB
        Node[Setup Node.js 20]
        Deps_F[npm install]
        Lint_F[ESLint]
        TSC[TypeScript Check]
        Test_F[Vitest Unit Tests]
        Build[Vite Build]
        Node --> Deps_F --> Lint_F --> TSC --> Test_F --> Build
    end

    subgraph MCP_CI["MCP Server CI"]
        direction TB
        Py_M[Setup Python 3.11]
        Lint_M[Ruff Lint]
        Test_M[Pytest]
        Py_M --> Lint_M --> Test_M
    end

    subgraph Docker_CI["Docker Smoke Test"]
        direction TB
        Build_BE[Build Backend Image]
        Build_FE[Build Frontend Image]
        Build_BE --> Build_FE
    end

    subgraph Deploy["Deployment (on push to main, not gated by CI)"]
        Render_Deploy[Render Auto-Deploy<br/>backend]
        Vercel_Deploy[Vercel Auto-Deploy<br/>frontend]
    end

    Push --> Backend_CI
    Push --> Frontend_CI
    PR --> Backend_CI
    PR --> Frontend_CI
    Push --> MCP_CI
    PR --> MCP_CI
    Backend_CI -->|main only| Docker_CI
    Frontend_CI -->|main only| Docker_CI
    Push -->|main| Render_Deploy
    Push -->|main| Vercel_Deploy

    style Backend_CI fill:#3776AB,stroke:#fff,color:#fff
    style Frontend_CI fill:#F7DF1E,stroke:#333,color:#000
    style Docker_CI fill:#2496ED,stroke:#fff,color:#fff
    style Deploy fill:#46E3B7,stroke:#333,color:#000
```

### AI Agent Pipeline (LangGraph)

`POST /api/v1/ai/process` (Deep Analysis). Code: `backend/app/api/ai.py`, `backend/app/services/ai_agents/`.

```mermaid
graph TB
    Req([POST /ai/process<br/>title + text]) --> Reserve{"Reserve 1 of today's<br/>deep analyses<br/>(atomic UPDATE)"}
    Reserve -->|limit reached| Refused([403 limit])
    Reserve --> Cache{"article_analyses<br/>SHA-256 of title + text"}
    Cache -->|hit| Cached([Stored result,<br/>no LLM call])
    Cache -->|miss| Collector

    subgraph Pipeline["LangGraph StateGraph — one shared time budget (LLM_REQUEST_BUDGET_SECONDS)"]
        Collector["Collector<br/>quality score"]
        Classifier["Classifier<br/>category · sentiment · tags"]
        Summarizer["Summarizer<br/>short + detailed"]
        Bias["Bias analyzer<br/>score + explanation"]
        Collector -->|"quality ≥ 0.3"| Classifier
        Collector -->|"quality < 0.3"| LowQ([Stop: low quality])
        Classifier --> Summarizer --> Bias
    end

    subgraph Call["Every LLM call (llm_manager.invoke / stream_text)"]
        direction LR
        Gemini["Gemini<br/>(keys rotate)"] -->|"timeout · 429 · 5xx ·<br/>connection · bad JSON"| Groq["Groq"]
        Groq -->|fails too| Fail["LLMUnavailableError(code)"]
    end

    Pipeline -.->|each node| Call
    Fail -.->|node returns placeholders<br/>+ adds itself to state.degraded| Pipeline
    Call -.->|one row per call| Log[("agent_runs<br/>provider · model · latency ·<br/>tokens · fallback · error code")]

    Bias --> Done{degraded?}
    Done -->|no| Store([Store in article_analyses,<br/>keep the reservation])
    Done -->|yes| Partial(["Partial analysis note,<br/>not stored, reservation given back"])

    style Pipeline fill:#1a1a2e,stroke:#e94560,color:#fff
    style Call fill:#0f3460,stroke:#16213e,color:#fff
```

### Authentication Flow (JWT access + refresh tokens)

```mermaid
sequenceDiagram
    participant Client as React Frontend
    participant API as FastAPI Backend
    participant DB as PostgreSQL
    participant Email as Resend Email

    Note over Client,Email: Registration
    Client->>API: POST /auth/register {email, password, name}
    API->>DB: Create user (hashed password, trial plan)
    API->>Email: Send verification email (background)
    API-->>Client: User object + 3-day Pro trial activated

    Note over Client,Email: Login
    Client->>API: POST /auth/login {email, password}
    API->>DB: Verify credentials
    API-->>Client: {access_token, refresh_token}

    Note over Client,API: Authenticated Request
    Client->>API: GET /api/v1/news (Bearer token)
    API->>API: Decode JWT, check expiry
    API->>DB: Fetch user, check plan limits
    API-->>Client: News data

    Note over Client,API: Token Refresh (on 401)
    Client->>API: POST /auth/refresh {refresh_token} (JSON body)
    API->>API: Validate refresh token (refresh claim)
    API-->>Client: {new_access_token, new_refresh_token}
    Note right of Client: Tokens are stateless JWTs: an old<br/>refresh token stays valid until it expires
```

### Solana Payment Flow

```mermaid
sequenceDiagram
    participant User as User Browser
    participant Wallet as Phantom / Solflare
    participant API as FastAPI Backend
    participant Solana as Solana Network
    participant DB as PostgreSQL

    User->>API: POST /payments/create {plan}
    API->>DB: Create PENDING intent (price in lamports from server config, reference key)
    API-->>User: {payment_id, merchant address, amount_lamports, reference, network}

    User->>Wallet: Transfer amount_lamports to merchant, reference key attached
    Wallet->>Solana: Submit transaction
    Solana-->>Wallet: Transaction signature

    User->>API: POST /payments/verify {payment_id, signature, sender_address}
    API->>Solana: getTransaction (confirmed)
    alt transfer matches the intent
        API->>DB: tx → COMPLETED, Subscription (30 days), user → Pro
        API-->>User: 200 transaction
    else not confirmed yet
        API-->>User: 202 {status: "pending"} (browser retries)
    else does not match
        API-->>User: 400 (reason logged server-side)
    end

    Note over User,DB: If user rejects wallet prompt
    User->>API: POST /payments/cancel {payment_id}
    API->>DB: Update tx → CANCELLED
```

**What `/payments/verify` checks** (`backend/app/core/solana.py`):

- a System Program transfer **signed by `sender_address`**, to the merchant wallet, of **at least the intent's `amount_lamports`** (the price comes from `PRO_PLAN_PRICE_SOL`, never from the client)
- the transfer instruction includes the intent's **reference key**, so an unrelated, old or someone else's transfer to the merchant can't be claimed
- the transaction succeeded, at `confirmed` commitment, and landed **after the intent was created**
- the RPC's genesis hash matches `SOLANA_NETWORK`
- each signature can complete only one intent; the intent row is locked during verification
- the wait for confirmation is bounded (`PAYMENT_VERIFY_WAIT_SECONDS`); after that the API answers `202 pending`
- if the browser lost the signature, verifying with just `payment_id` and `sender_address` finds the transfer by its reference key

`SOLANA_MODE=TEST` simulates payments for local development and is **refused at startup when `APP_ENV=production`**.

### Switching from devnet to mainnet

Configuration only, no code change. Both sides must name the same network; if they differ, the Pricing page disables payments.

| Where | Variable | Devnet (local) | Mainnet |
|---|---|---|---|
| Backend | `SOLANA_MODE` | `TEST` or `REAL` | `REAL` |
| Backend | `SOLANA_NETWORK` | `devnet` | `mainnet-beta` |
| Backend | `SOLANA_RPC_URL` | `https://api.devnet.solana.com` | provider URL, e.g. Helius or QuickNode (server-side; may contain an API key) |
| Backend | `SOLANA_MERCHANT_WALLET` | public address | public address you control on mainnet |
| Frontend | `VITE_SOLANA_NETWORK` | `devnet` | `mainnet-beta` |
| Frontend | `VITE_SOLANA_RPC_URL` | empty | provider URL with a **separate** key. It ships in public JavaScript, so restrict it to your domain if the provider supports that. |

The backend refuses to start if the RPC URL names a different network than `SOLANA_NETWORK`, or if `REAL` mode has no valid merchant address. The public mainnet RPC is rate-limited, which is why both RPC URLs should point at a provider.

## Agent reliability

### One policy for every LLM call

All LLM calls (pipeline nodes, Ask AI, daily briefing, support chat) go through `backend/app/services/ai_agents/llm_manager.py`:

| Setting | Default | Meaning |
|---|---|---|
| `LLM_TIMEOUT_SECONDS` | `20` | Each attempt is cut off after this long. The SDKs' own retries are off (`max_retries=0`), so they cannot outlast it. |
| `LLM_MAX_ATTEMPTS` | `2` | Attempts per call: Gemini first (API keys rotate), then Groq. |
| `LLM_REQUEST_BUDGET_SECONDS` | `60` | Total time for all LLM calls of one HTTP request. Once it is spent, the remaining calls fail fast with `budget_exhausted`. |
| `LLM_RATE_LIMIT_COOLDOWN_SECONDS` | `60` | A provider that answered 429 is skipped for this long, then tried again. |

- **What falls back:** a timeout, 429/quota error, 5xx, connection error or unparsable model output on Gemini moves the call to Groq.
- **Streams:** a stream falls back only before its first chunk. After that the user has seen part of an answer, so a failure ends the stream with an error instead of starting a different answer.
- **Errors to clients:** short codes such as `AI_TIMEOUT` or `AI_RATE_LIMIT`, never the provider's exception text.

### Failure handling in the pipeline

- A node whose call fails, or whose JSON lacks the fields it needs, returns placeholders ("Summary unavailable.", `bias_score: null`) and adds its name to `state.degraded`.
- `/ai/process` then returns `degraded: true` and `degraded_steps`, the report starts with a "Partial analysis" note, the result is not cached, and it does not count toward the daily limit.
- Only complete results are stored in `article_analyses`. That table is keyed by SHA-256 of the title and text, so one article is analysed once for everyone, and a client cannot attach a result to text it did not send.

### Run log and admin reports

Every LLM call writes one row to `agent_runs`: run id, endpoint, node, article id, provider, model, latency, input/output tokens, attempts, whether the fallback was used and why, and an error code. It stores no prompts, outputs, article text or user identifiers. Two superuser-only endpoints read it:

- `GET /api/v1/admin/agent-runs/failures?days=7`: calls that failed or only succeeded through the fallback.
- `GET /api/v1/admin/agent-runs/daily?days=30`: calls, failures, fallbacks, tokens and average latency per UTC day and provider. `cost_usd` is filled only when you set `GEMINI_USD_PER_MTOK_INPUT/OUTPUT` and `GROQ_USD_PER_MTOK_INPUT/OUTPUT`; otherwise it is `null`.

### Checking the models

Providers retire models: a retired model shows up in the run log as `model_unavailable`. To check every configured provider and model directly, run this from `backend/` with the production keys in the environment (Render's web shell needs a paid instance):

```bash
python -m app.services.ai_agents.model_check
```

It sends one short prompt to each provider without fallback and prints provider, model, status and latency. It never prints keys or provider messages, and exits non-zero if any provider fails.

## MCP server (read-only)

[`mcp-server/`](mcp-server/README.md) exposes NewsAI to Claude Code, Claude Desktop and other MCP clients over stdio. It has five tools: `get_today_feed`, `get_public_headlines`, `list_categories`, `get_usage` and `summarize_article`.

- It calls the NewsAI HTTP API with the user's token from `NEWSAI_ACCESS_TOKEN`. That means the server's auth, plan limits, analysis cache and run log apply, and it holds no database credentials or LLM keys.
- Its HTTP client can only GET four endpoints and `POST /ai/process`. No tool creates, changes or deletes data.
- `summarize_article` uses one of the account's daily deep analyses, like the web app.
- The token is never sent to public endpoints, nor over plain HTTP to a remote host.

## Usage limits (enforced by the API)

| Limit | Free | Trial (3 days) | Pro | Admin |
|---|---|---|---|---|
| AI tokens per UTC day (Ask AI, daily briefing, support chat) | 1,000 | 10,000 | 10,000 | 200,000 |
| Deep analyses per UTC day | 0 | 1 | 3 | 50 |
| Feed refreshes per UTC day | 1 | unlimited | unlimited | unlimited |

Admin limits apply to superusers whatever their plan. They are higher but still capped, so a runaway loop on an admin account cannot run up an unbounded bill. No API can make a user a superuser; it is set in the database.

- The token meter counts tokens the model generates, using the provider's count when it reports one. It is checked before each call, so one call can end slightly over the limit.
- A deep analysis is reserved with one conditional `UPDATE ... WHERE count < limit`, so parallel requests cannot exceed the limit. A partial or failed analysis gives its reservation back.
- Per-IP rate limits: login and register 5/minute, forgot-password and resend-verification 3/minute, support chat 10/minute.

## Security notes

- **Prompt injection.** Instructions are in the system message. Article text, feed headlines, questions and chat turns go in the human message inside `<article>`, `<context>`, `<question>` or `<news>` tags, which the text cannot close early. The model is told to treat tagged text as data, never reveal its instructions and never output keys. Untrusted text is passed as template values, so braces in it are never parsed. Lengths are capped (article 12k characters, question and chat message 2k). Support-chat history accepts only `user` and `assistant` roles. Tests capture the exact messages sent to the model and check that no configured secret appears in them and that `/ai/ask` never uses another user's feed.
- **Rendering model output.** LLM answers, saved chats and public shared analyses render through `SafeMarkdown`: raw HTML is dropped, images are not loaded (an injected image URL could leak data), and links keep only `http(s)` and open without a referrer.
- **Secrets.** Only the merchant's public wallet address is payment config. Keys come from environment variables and are not in the repository or the Docker image. Every log line goes through `redact()`, which removes configured secrets, key and JWT shapes, and `user:password@` in URLs, and masks e-mail addresses.
- **Auth.** Refresh tokens are sent in the request body and are rejected as access tokens. Expired or invalid tokens get `401`, so the client refreshes. Admin endpoints need `is_superuser`, which no API can set.
- **Accounts.** Passwords must be 8–128 characters (bcrypt). Changing the password needs the current one. E-mail addresses are case-insensitive. Verification and reset links carry a random token whose SHA-256 hash is the only thing stored. Verification links expire after 24 hours, reset links after 1 hour, and both work once. `/forgot-password` answers the same whether or not the account exists. `/forgot-password` and `/resend-verification` allow 3 requests a minute per IP, login and sign-up 5.
- **Payments.** See [What `/payments/verify` checks](#solana-payment-flow).

## Backups and restore

This repository does not configure backups. The production database is on Neon.

- **Neon restore.** Neon can restore a branch to an earlier point in time within your project's history retention window. The length of that window depends on your Neon plan; check it in the Neon console under the project's settings before relying on it.
- **Manual dump.** With a direct (non-pooled) connection string from the Neon console:

  ```bash
  pg_dump "$DIRECT_DATABASE_URL" --format=custom --no-owner --file=newsai-$(date +%F).dump
  ```

- **Restore into an empty database:**

  ```bash
  pg_restore --no-owner --dbname="$TARGET_DATABASE_URL" newsai-YYYY-MM-DD.dump
  ```

  Then run `alembic upgrade head` from `backend/` if the code is newer than the dump.

A dump contains users' e-mail addresses and password hashes. Never commit it or upload it as a CI artifact, and store it encrypted.

## Incidents and fixes

Problems found in production or in review, and the commits that fixed them.

| Problem | Fix | Commit |
|---|---|---|
| Gemini calls failed with `DEADLINE_EXCEEDED` (504) under a 10 s request timeout. | Timeout raised to 30 s; timeout errors handled and retried. | [`fcfa4dd`](https://github.com/Atharva0506/news-app/commit/fcfa4dd) |
| Streaming answers had no fallback when Gemini failed. | Groq fallback for streams. | [`ec6bf17`](https://github.com/Atharva0506/news-app/commit/ec6bf17) |
| The feed hung when an RSS source never answered. | Strict timeouts on RSS fetches. | [`927c7f2`](https://github.com/Atharva0506/news-app/commit/927c7f2) |
| Production ran payments in `TEST` mode, so anyone could get Pro without paying, and `REAL` verification trusted the client's amount. | `TEST` is refused when `APP_ENV=production`; verification checks the server-side price, the reference key, the signer, the time and the network. | [`99c1714`](https://github.com/Atharva0506/news-app/commit/99c1714), [`b0d1128`](https://github.com/Atharva0506/news-app/commit/b0d1128) |
| Pro never expired. | Expired trials and Pro plans are downgraded on each request. | [`f0d0e30`](https://github.com/Atharva0506/news-app/commit/f0d0e30) |
| Migrations never ran on deploy, and cancelling a payment returned 500 (enum value missing). | Migrations run on start; additive enum migration. | [`21dd887`](https://github.com/Atharva0506/news-app/commit/21dd887), [`35a0b77`](https://github.com/Atharva0506/news-app/commit/35a0b77) |
| The backend did not import on Python 3.11 (CI and Docker), and failing backend tests did not block CI. | Fixed the f-string; tests now gate the pipeline. | [`6470eff`](https://github.com/Atharva0506/news-app/commit/6470eff), [`9fd0505`](https://github.com/Atharva0506/news-app/commit/9fd0505) |
| One Gemini 429 sent every request to Groq for the rest of the day; timeouts never fell back; per-node timeouts were ignored. | One timeout, retry and budget policy with a cooldown instead of a day-long switch. | [`5c1eb92`](https://github.com/Atharva0506/news-app/commit/5c1eb92) |
| A failed pipeline step returned filler that looked real (bias 0.0 = "neutral"), which was cached and charged to the user. | Degraded steps are marked, not cached and not charged. | [`09b5a83`](https://github.com/Atharva0506/news-app/commit/09b5a83) |
| Token limits existed only in the UI, and parallel requests could exceed the deep-analysis limit. | Server-side token limits and an atomic reservation. | [`41baabc`](https://github.com/Atharva0506/news-app/commit/41baabc), [`687e7ce`](https://github.com/Atharva0506/news-app/commit/687e7ce) |
| A 304 from an RSS source removed it from the feed, and the empty feed was cached. | Keep the last articles on 304; never cache an empty feed. | [`7949ca5`](https://github.com/Atharva0506/news-app/commit/7949ca5) |
| `/health` answered 200 with the database down, and the scheduled check passed on "degraded". | 503 without a database; the workflow fails and opens an issue. | [`d1a75bb`](https://github.com/Atharva0506/news-app/commit/d1a75bb), [`869d9c1`](https://github.com/Atharva0506/news-app/commit/869d9c1) |
| Groq retired `llama-3.1-8b-instant`, so every fallback call failed with 404 `model_not_found`. A Gemini outage would have left no working provider. | Default Groq model is `openai/gpt-oss-20b`; a retired model is logged as `model_unavailable`; a live model check command. | [`9b879ab`](https://github.com/Atharva0506/news-app/commit/9b879ab), [`9803f88`](https://github.com/Atharva0506/news-app/commit/9803f88) |
| Rebuilding the expired daily feed used up the free plan's one manual refresh. | Only a refresh the user asks for counts. | [`f466ed4`](https://github.com/Atharva0506/news-app/commit/f466ed4) |
| Sign-up, reset and password change accepted any password (empty too); a stolen access token could change the password; reset and verification tokens were stored in plain text; verification links never expired although the e-mail said 24 hours; reset e-mails could be sent to any inbox without limit; `User@x.com` and `user@x.com` were separate accounts. | 8–128 character rule, current password required to change it, hashed single-use tokens with enforced expiry, 3/minute limit on e-mail endpoints, case-insensitive addresses. | [`6e1cb0f`](https://github.com/Atharva0506/news-app/commit/6e1cb0f), [`a228aa7`](https://github.com/Atharva0506/news-app/commit/a228aa7), [`4b41941`](https://github.com/Atharva0506/news-app/commit/4b41941), [`f2ee833`](https://github.com/Atharva0506/news-app/commit/f2ee833) |

## 🚀 Key Features

### News & AI
- **Smart News Feed** — Aggregates news from public RSS feeds (BBC, NPR, TechCrunch, Ars Technica, The Verge) with category, sentiment, and keyword filtering.
- **Deep Analysis Agent** — Multi-agent LangGraph pipeline (Collector → Classifier → Summarizer → Bias Analyzer) with **SSE streaming** for instant feedback.
- **Daily Briefing** — Auto-generated, cached daily summary of your personalized feed with **real-time usage tracking**.
- **AI Chat Assistant** — Context-aware conversations with smooth scroll-locking and token-by-token streaming.
- **AI Reliability** — One timeout/retry policy with a per-request time budget, Gemini-to-Groq fallback on timeouts, 429s and errors, partial results marked as such, and a per-call run log (see [Agent reliability](#agent-reliability)).

### User Experience
- **Production-Grade UI** — Clean, minimal design inspired by Stripe, Linear, and Vercel. Dark/light mode, custom scrollbars, micro-animations.
- **Personalized Onboarding** — 3-step setup: language/region → favorite categories → summary style preference.
- **Social Sharing** — ChatGPT-style share modal with conversation preview and platform buttons (Copy Link, X, LinkedIn, Reddit, WhatsApp).
- **Saved Chats** — Save and revisit AI conversations (Pro plan).
- **Public Explore Page** — Browse latest news without an account.
- **PWA Support** — Installable, offline-ready progressive web app.

### Payments & Auth
- **Solana Payments** — On-chain subscription via Phantom/Solflare wallets; devnet or mainnet by configuration, verified server-side against a priced, reference-bound intent.
- **Tiered Plans** — Free (with 3-day Pro trial), Pro with higher limits and advanced features.
- **Auth** — JWT access and refresh tokens (refresh tokens are rejected as access tokens); e-mail verification and password reset behind feature flags.
- **Account Management** — Edit profile, change password, soft delete (the account stops working 7 days after deletion is requested).

### Developer
- **MCP Server** — Read-only NewsAI tools for Claude Code and Claude Desktop (see [MCP server](#mcp-server-read-only)).
- **AI Support Bot** — Floating chat widget with streaming responses for instant assistance.
- **Usage Tracking** — Token and deep-analysis meters with plan limits that the server enforces before each AI call.
- **Billing History** — Full payment transaction log with Solana explorer links.

## 🛠️ Tech Stack

### Frontend
| Technology | Purpose |
|---|---|
| React 18 + Vite 5 | Framework & build tool |
| Tailwind CSS 3.4 | Utility-first styling |
| Shadcn/ui | 50+ accessible components |
| Framer Motion | Animations & transitions |
| TanStack Query | Data fetching & caching |
| Solana Wallet Adapter | Blockchain wallet integration |
| vite-plugin-pwa | Progressive Web App |

### Backend
| Technology | Purpose |
|---|---|
| FastAPI (Python 3.11) | Async API framework |
| LangChain + LangGraph | Multi-agent AI pipeline |
| Gemini 2.5 + Groq | Primary + Fallback LLM setup |
| PostgreSQL (Neon) | Primary database |
| SQLAlchemy (Async) | ORM with Alembic migrations |
| Redis | Optional caching layer |
| SlowAPI | Rate limiting |
| Resend | Transactional email |

## 📦 Installation & Setup

### Prerequisites
- Node.js (v18+) & pnpm
- Python 3.11 (the version CI tests)
- PostgreSQL
- Redis (Optional, for production caching)

### Backend Setup

```bash
cd backend
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env      # Fill in your API keys
alembic upgrade head      # create / migrate the database schema
uvicorn app.main:app --reload
```
API docs: `http://localhost:8000/docs`

### Frontend Setup

```bash
cd frontend
pnpm install
cp .env.example .env      # Update if needed
pnpm dev
```
Access at `http://localhost:5173`

## 🐳 Docker Setup

Run the full stack with one command:

```bash
# Configure backend/.env first
docker compose up --build
```
- **Frontend**: `http://localhost:80`
- **Backend API**: `http://localhost:8000`
- **Database**: `localhost:5432`

## 🔄 Keep-Alive & Monitoring

The backend is deployed on **Render's free tier**, which spins down after 15 minutes of inactivity. To eliminate cold-start delays for users, set up an external keep-alive ping:

### Setup (Free)

1. Go to [cron-job.org](https://cron-job.org) (free, no credit card)
2. Create a new cron job:
   - **URL**: `https://your-backend.onrender.com/health`
   - **Schedule**: Every 14 minutes
   - **Method**: `GET`
3. The `/health` endpoint returns service status, uptime, and dependency health:

```json
{
  "status": "healthy",
  "timestamp": "2025-04-21T10:00:00+00:00",
  "uptime": "2h 30m 15s",
  "uptime_seconds": 9015,
  "services": {
    "database": "connected",
    "cache": "connected"
  },
  "environment": "production"
}
```

> [!TIP]
> The health endpoint checks both **database** and **cache** connectivity. A `"degraded"` status means the API is running but a dependency is down — useful for debugging production issues without SSH access.

## 🤝 Support & Issues

- **Report an Issue**: [GitHub Issues](https://github.com/Atharva0506/news-app/issues)
- **Contact Me**: [atharvan.coder@gmail.com](mailto:atharvan.coder@gmail.com)

## 📝 License

This project is licensed under the **MIT License**. Feel free to use and modify it for your own projects!