# Hanuman Sathi Backend

Independent FastAPI backend for the Hanuman Sathi mobile application. It follows the same project organization and runtime patterns as `intellicarebackend`: centralized settings, a psycopg connection pool, a lazy service container, domain repositories with parameterized SQL, service classes, Pydantic DTOs, domain models, constants, dependencies, and versioned API routers.

## Authentication

Use the Firebase client SDK in iOS for phone OTP and Apple or Google sign-in. Those client flows return a Firebase ID token. Send it as `Authorization: Bearer <token>` to `POST /api/v1/auth/session`; Firebase Admin verifies the token and provisions the local user. The backend does not issue a duplicate access/refresh JWT or generate OTPs. Client sign-out is handled by Firebase.

Set Firebase Admin credentials using one of `FIREBASE_SERVICE_ACCOUNT_B64`, `FIREBASE_SERVICE_ACCOUNT_JSON`, or `FIREBASE_SERVICE_ACCOUNT_PATH`. Do not commit service account data.

For local testing, set `FIREBASE_WEB_API_KEY` to the Firebase project's Web API key and run `python create-custom-token.py`. The helper prints an ID token and an `Authorization: Bearer ...` header. The custom token is exchanged for an ID token first; only the ID token should be sent to this API.

## Local development
python3 -m venv venv
source venv/bin/activate
uvicorn app.main:app --reload --reload-dir app --reload-dir migrations


1. Create and activate a virtual environment, then run `pip install -r requirements.txt`.
2. Copy `.env.example` to `.env` and set `DATABASE_URL` plus Firebase credentials.
3. Start PostgreSQL with `docker compose up -d postgres`.
4. Apply the schema with `alembic upgrade head` or allow development startup to apply revisions.
5. Start FastAPI from this directory with `uvicorn app.main:app --reload --reload-dir app --reload-dir migrations`.
6. Browse `/docs`; liveness is `/health`.

Migration history is split into individual revisions under `migrations/versions`. PostgreSQL advisory locking prevents two startup workers from applying revisions concurrently. In production, set `AUTO_MIGRATE=false` and run `alembic upgrade head` once as a deployment step before launching workers. Upgrades never drop or reset existing data.

## API routes

- `POST /api/v1/auth/session`, `GET /api/v1/auth/me`
- `GET /api/v1/users/me`, `PATCH /api/v1/users/me`, `DELETE /api/v1/users/me`
- `POST /api/v1/chat/conversations`, `GET /api/v1/chat/conversations`
- `GET /api/v1/chat/conversations/{id}`, `PATCH /api/v1/chat/conversations/{id}` (rename), `DELETE /api/v1/chat/conversations/{id}`
- `POST /api/v1/chat/conversations/{id}/messages` (non-streaming)
- `POST /api/v1/chat/stream` (SSE)

Profile PATCH accepts `full_name` (legacy `name`), `gender`, `date_of_birth` (`YYYY-MM-DD`), `time_of_birth` (`HH:mm`), `place_of_birth`, `mobile_number` (legacy `phone`, international E.164), `email`, and the existing onboarding fields. Omit a field to preserve it. `null` clears nullable profile fields, without removing a Firebase login identifier.

To add or change a contact, use Firebase email verification or phone OTP and link/update the credential on the same Firebase user in iOS. Refresh the ID token, then call the profile PATCH or `/api/v1/auth/session` to sync the verified contact. Profile responses include `email_verified` and `mobile_number_verified`; an existing unverified contact is not marked verified. A later auth session can restore the verified Firebase contact after its local copy has been cleared.

Responses use the `{message, data, detail}` envelope used in IntelliCare. The answer is stored in `messages.content` and exposed as `response_data.answer`. `lesson` remains `""`, `practices` remains `[]`, and `follow_up_questions` contains zero to two relevant questions. `scripture_reference` is `null` or an object with `title`, `reference`, and `verse`. `is_verified_scripture` is true only for a cited passage from the checked library.

### Account deletion

`DELETE /api/v1/users/me` verifies the Firebase ID token and returns HTTP 204, including on repeat requests for an already deleted account. Migration `0009_user_soft_delete` adds `is_deleted` and `deleted_at`. The account is disabled immediately in the backend; its Firebase identity, profile, conversations and messages are retained. Normal queries exclude deleted users, and signing in with the same UID cannot reactivate the account. Permanent deletion will require a separate authorized purge workflow covering related data, Firebase identities and backups, with a defined retention period and applicable deletion obligations. No automatic purge or retention deadline is currently implemented.

### Streaming chat (`POST /api/v1/chat/stream`)

Request body: `{"message": "...", "conversation_id": null, "category": null, "locale": null}`. `conversation_id` is optional; omitting it creates a new conversation. Requires the same `Authorization: Bearer <Firebase ID token>` header as other endpoints.

Response is `text/event-stream` with these events, in order:
- `conversation` — `{id, title}`, sent when the conversation is resolved.
- `chunk` — `{text}`, repeated for each answer delta.
- `done` — `{user_message, assistant_message, interrupted}`, sent once both messages are committed. A completed turn has `interrupted: false`.
- `error` — `{"detail": "Something went wrong. Please try again."}`, sent if generation or persistence fails. Treat streamed chunks as provisional until `done`. On disconnection, retry using the conversation ID; unsaved default-title conversations are hidden from the conversation list. SSE timestamps use ISO 8601.

### Chat history and context

For each conversation, the AI receives the system prompt, the stored summary, recent original messages, and the current question. `AI_INPUT_TOKEN_BUDGET=6000` covers the estimated input, including tool definitions and tool exchange reserve. `AI_HISTORY_TOKEN_BUDGET=4000` caps original history. The output allowance is reserved separately against the model context window, which can be overridden with `OPENAI_CONTEXT_WINDOW_TOKENS`. If unsummarized messages cannot fit, the prompt and diagnostic logs explicitly indicate the gap while PostgreSQL retains the originals.

Background summarization triggers when estimated unsummarized history reaches 3,500 tokens or earlier under context pressure. It retains roughly 2,500 tokens of the newest original exchanges, merges only aged-out complete exchanges with the prior summary, and caps the resulting summary at 400 tokens. The job is queued after a successful turn, and larger backlogs are processed in token-sized batches. Replies use the last saved summary while work runs. Successful batches update the summary and its message count together. Original messages remain in PostgreSQL.

See the [chat API guide](docs/chat-api-guide.md) for endpoint examples and context window details.

## AI provider

Set `AI_PROVIDER=openai` (default) plus `OPENAI_API_KEY` and `OPENAI_MODEL` to use the OpenAI Chat Completions API. For local development, explicitly set `APP_ENV=development` and `AI_PROVIDER=mock` for deterministic persona responses with simulated streaming. The `openai` SDK is imported lazily, so it is never required when running in mock mode.

The OpenAI provider imports the Hanuman Ji devotional persona from [answer_guidance.py](app/Prompts/answer_guidance.py). It asks for warm, personal guidance grounded in authentic incidents and a clear distinction between the assistant and Hanuman Ji.

## Prompt and AI metadata

System prompts live in [app/Prompts](app/Prompts), one Python module per scenario. Export new prompt constants from `app/Prompts/__init__.py` and import them with `from app.Prompts import ...`.

The AI boundary accepts locale, category, conversation ID and recent turns, user-selected preferences, client version, timezone, safety flags, and retrieved passage/source/chunk/version identifiers. Chat auth loads the user's ID, first name and language preference. OpenAI can request additional profile fields through `get_my_profile`, a server-side tool bound to the authenticated user with a fixed field allowlist and a per-request cache. Tool calls and results are not saved as message metadata. Summaries may preserve the preferred first name. Credentials and unrelated personal identifiers must not be passed as prompt metadata. The `Retriever` protocol provides the seam for future ingestion, embeddings, and vector search. `app/subscriptions/contracts.py` reserves a separate entitlement boundary for future plans and usage limits.

### RAG scaffold (not yet wired to a live pipeline)

Migration `0006_scripture_passages` adds the `vector` extension and a `scripture_passages` table for a future larger ingestion pipeline. The live `search_sources` tool uses the starter, source-checked library in `app/ai/source_tool.py`. A local `scripture` lookup has no web access; `scripture_web` and `web` allow one on-demand OpenAI web search per chat request for specific scripture research or current public facts. Only retrieved library passages can set `is_verified_scripture=true`; web citations can appear in the answer without claiming library verification.

## Migrations

Every schema change gets its own file under `migrations/versions`. Run `alembic revision -m "describe change"`, write and review the forward and downgrade SQL, then apply with `alembic upgrade head`. Keep migration history additive; do not rewrite revisions already deployed.

For a short request-by-request file and function trace, see [docs/execution-flow.md](docs/execution-flow.md).
