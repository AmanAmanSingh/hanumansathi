# HanumanSathi profile tool flow

`get_my_profile` is an OpenAI function tool that runs inside the backend. It is available to both regular chat and SSE streaming.

## Request flow

1. `app/api/chat.py` — `POST /api/v1/chat/stream` receives the message and Firebase Authorization header.
2. `app/dependencies/auth.py` → `app/services/auth_service.py` — `get_chat_user()` verifies the Firebase ID token and loads the active user's local ID, name, and language through `app/repository/user_repository.py`.
3. `app/services/chat_service.py` — resolves conversation ownership, prepares history and the preferred first name, and binds the profile lookup callback to the authenticated user ID.
4. `app/services/ai_service.py` → `app/ai/provider.py` — sends the chat context, [answer prompt](../app/Prompts/answer_guidance.py), and `get_my_profile` tool definition to OpenAI. If OpenAI needs no extra profile information, it streams the answer directly.
5. If OpenAI requests the tool, the provider collects its arguments from the stream. `app/ai/profile_tool.py` validates the function name and field allowlist, then executes the bound callback. Results are cached for this request.
6. `app/services/user_service.py` — `get_my_profile()` calls `app/repository/user_repository.py` to read only the selected fields from PostgreSQL. The service calculates age from DOB, formats dates and times, and returns `null` for missing values. During SSE, this work runs off the event loop.
7. `app/ai/provider.py` sends the tool result back to OpenAI, using the original tool-call ID, and streams the final answer. `app/services/chat_service.py` saves the completed user and assistant messages through `app/repository/chat_repository.py` before emitting `done`.

## Example

User asks: `Meri age aur date of birth kya hai?`

OpenAI can request:

```json
{"fields": ["age", "date_of_birth"]}
```

The backend supplies the authenticated user ID internally. The model cannot select a user or provide SQL or credentials.

- General chat: normally one OpenAI call.
- Profile question: normally one call to select the tool and one call to answer using its result.
- Background summarization is separate and may make its own OpenAI calls. Tool arguments and raw results are kept within the active request; only the visible conversation is saved.

To check a lookup in the terminal, look for `get_my_profile retrieved fields:`.
