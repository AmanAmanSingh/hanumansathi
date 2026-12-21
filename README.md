# Hanuman Sathi Backend

Independent FastAPI backend for the Hanuman Sathi mobile application. It follows the same project organization and runtime patterns as `intellicarebackend`: centralized settings, a psycopg connection pool, a lazy service container, domain repositories with parameterized SQL, service classes, Pydantic DTOs, domain models, constants, dependencies, and versioned API routers.

## Authentication

Use the Firebase client SDK in iOS for phone OTP and Apple or Google sign-in. Those client flows return a Firebase ID token. Send it as `Authorization: Bearer <token>` to `POST /api/v1/auth/session`; Firebase Admin verifies the token and provisions the local user. The backend does not issue a duplicate access/refresh JWT or generate OTPs. Client sign-out is handled by Firebase.

Set Firebase Admin credentials using one of `FIREBASE_SERVICE_ACCOUNT_B64`, `FIREBASE_SERVICE_ACCOUNT_JSON`, or `FIREBASE_SERVICE_ACCOUNT_PATH`. Do not commit service account data.

For local testing, set `FIREBASE_WEB_API_KEY` to the Firebase project's Web API key and run `python create-custom-token.py`. The helper prints an ID token and an `Authorization: Bearer ...` header. The custom token is exchanged for an ID token first; only the ID token should be sent to this API.

## Local development
python3 -m venv venv
source venv/bin/activate
uvicorn app.main:app --reload


1. Create and activate a virtual environment, then run `pip install -r requirements.txt`.
2. Copy `.env.example` to `.env` and set `DATABASE_URL` plus Firebase credentials.
3. Start PostgreSQL with `docker compose up -d postgres`.
4. Apply the schema with `alembic upgrade head` or allow development startup to apply revisions.
5. Start FastAPI from this directory with `uvicorn app.main:app --reload`.
6. Browse `/docs`; liveness is `/health`.

Migration history is split into individual revisions under `migrations/versions`. PostgreSQL advisory locking prevents two startup workers from applying revisions concurrently. In production, set `AUTO_MIGRATE=false` and run `alembic upgrade head` once as a deployment step before launching workers. Upgrades never drop or reset existing data.

## API routes

- `POST /api/v1/auth/session`, `GET /api/v1/auth/me`
- `GET /api/v1/users/me`, `PATCH /api/v1/users/me`
- `GET /api/v1/home`, `GET /api/v1/home/categories`, `GET /api/v1/home/suggestions`
- `POST /api/v1/chat/conversations`, `GET /api/v1/chat/conversations`, `GET /api/v1/chat/conversations/{id}`, `POST /api/v1/chat/conversations/{id}/messages`

Responses use the `{message, data, detail}` envelope used in IntelliCare. Chat responses include an answer, lesson, optional scripture reference, practices, and follow-up questions. The mock provider is for API integration; citations remain empty unless a retrieval provider grounds them in a source.

## Prompt and AI metadata

Each task-specific system prompt is kept in a separate Markdown file under `app/ai/prompts/`. The AI boundary accepts locale, category, conversation ID and recent turns, user-selected preferences, client version, timezone, safety flags, and retrieved passage/source/chunk/version identifiers. Credentials and unnecessary personal identifiers must not be passed as prompt metadata. The `Retriever` protocol provides the seam for future ingestion, embeddings, and vector search. `app/subscriptions/contracts.py` reserves a separate entitlement boundary for future plans and usage limits.

## Migrations

Every schema change gets its own file under `migrations/versions`. Run `alembic revision -m "describe change"`, write and review the forward and downgrade SQL, then apply with `alembic upgrade head`. Keep migration history additive; do not rewrite revisions already deployed.

For a short request-by-request file and function trace, see [docs/execution-flow.md](docs/execution-flow.md).
