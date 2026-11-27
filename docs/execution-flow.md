# Hanuman Sathi API: Execution Flow

This document shows the main request paths. Every protected request uses the Firebase ID token from the `Authorization: Bearer <token>` header.

## Application startup

```mermaid
flowchart TD
    A[uvicorn app.main:app] --> B[app/main.py imports settings and routers]
    B --> C[lifespan starts]
    C --> D[DBConnection initializes psycopg pool]
    D --> E{AUTO_MIGRATE?}
    E -- Yes --> F[run_migrations]
    F --> G[PostgreSQL advisory lock]
    G --> H[alembic upgrade head]
    E -- No --> I[Continue]
    H --> I
    I --> J[Accept API requests]
```

## Authentication: `POST /api/v1/auth/session`

This endpoint verifies Firebase and creates or updates the local `users` row.

```mermaid
flowchart TD
    A[POST /api/v1/auth/session] --> B[app/api/auth.py: session]
    B --> C[Depends(login_user)]
    C --> D[app/dependencies/auth.py: login_user]
    D --> E[container.get_auth_service]
    E --> F[container.get_container]
    F --> G[AuthService with UserRepository]
    G --> H[AuthService.login_or_signup]
    H --> I[AuthService._verify]
    I --> J[Firebase Admin verify_id_token]
    J --> K[UserRepository.create]
    K --> L[SQL INSERT ... ON CONFLICT users]
    L --> M[managed_cursor from shared/db_connection.py]
    M --> N[Return user row]
    N --> O[session returns {message, data, detail}]
```

`GET /api/v1/auth/me` follows the same path, except it calls `get_current_user`, then `AuthService.get_current_user`, which uses `UserRepository.get_by_firebase_uid` instead of creating a row.

## Chat: `GET /api/v1/chat/conversations`

This lists the authenticated user's conversation summaries.

```mermaid
flowchart TD
    A[GET /api/v1/chat/conversations] --> B[app/api/chat.py: list_conversations]
    B --> C[Depends(get_current_user)]
    C --> D[AuthService.get_current_user]
    D --> E[Firebase verify token]
    E --> F[UserRepository.get_by_firebase_uid]
    F --> G[container.get_chat_service]
    G --> H[ChatService with ChatRepository]
    H --> I[ChatService.list_conversations]
    I --> J[ChatRepository.list_conversations]
    J --> K[SELECT conversations WHERE user_id = %s]
    K --> L[DBConnection.managed_cursor]
    L --> M[Return rows]
    M --> N[API returns {message, data, detail}]
```

Optional query parameters are `limit` (1–100) and `before` for cursor-style pagination.

## Chat: `GET /api/v1/chat/conversations/{conversation_id}`

This gets one conversation and its messages. Ownership is checked in the SQL query.

```mermaid
flowchart TD
    A[GET /api/v1/chat/conversations/{id}] --> B[app/api/chat.py: get_conversation]
    B --> C[get_current_user dependency]
    C --> D[Firebase verification + local user lookup]
    D --> E[container.get_chat_service]
    E --> F[ChatService.get_conversation]
    F --> G[ChatRepository.get_conversation]
    G --> H[SELECT ... WHERE id = %s AND user_id = %s]
    H --> I{Conversation found?}
    I -- No --> J[HTTP 404 Conversation not found]
    I -- Yes --> K[ChatRepository.get_messages]
    K --> L[SELECT messages WHERE conversation_id = %s]
    L --> M[Attach messages to conversation]
    M --> N[API returns {message, data, detail}]
```

## Container and database reuse

`get_container()` is cached, so each repository and service is created lazily once per process. Repositories only execute SQL. Services coordinate business logic, ownership checks, and AI calls. `DBConnection.managed_cursor()` gets a pooled connection, commits successful work, rolls back failures, and returns the connection to the pool.
