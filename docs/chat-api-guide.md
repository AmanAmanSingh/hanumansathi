# Chat API Guide (for iOS integration)

Base path: `/api/v1/chat`
Auth: sab endpoints pe `Authorization: Bearer <Firebase ID token>` header chahiye.

DB tables involved: `conversations`, `messages` (dono Postgres, via `app/repository/chat_repository.py`).

---

## 1. Create conversation
`POST /api/v1/chat/conversations`

Use kab: Naya chat thread manually start karna ho (bina message bheje).

Payload:
```json
{ "title": null, "category": "stress" }
```
Dono optional hain. Title na do to default "New conversation" set hota hai.

Flow: `api/chat.py` → `ChatService.create_conversation` → `ChatRepository.create_conversation` → `INSERT INTO conversations`.

Response `data.id` hi conversation_id hai, aage sab API me yahi use hoga.

---

## 2. List conversations
`GET /api/v1/chat/conversations?limit=30&before=<timestamp>`

Use kab: Chat history/sidebar screen (jaisa ChatGPT ka thread list) dikhana.

Params: `limit` (1-100, default 30), `before` (pagination cursor, optional).

Empty default-title conversations are hidden from this list. A conversation ID received during a failed stream can still be reused to retry.

Flow: `ChatService.list_conversations` → `ChatRepository.list_conversations` → `SELECT FROM conversations WHERE user_id=%s ORDER BY updated_at DESC`.

---

## 3. Get one conversation + messages
`GET /api/v1/chat/conversations/{conversation_id}?limit=50&before=<timestamp>`

Use kab: Ek thread open karte waqt uski saari messages load karna.

Params: `limit`, `before` optional (na do to saari messages aa jaati hain).

Flow: `ChatService.get_conversation` → `ChatRepository.get_conversation` (ownership check `WHERE id=%s AND user_id=%s`) → `ChatRepository.get_messages` → `SELECT FROM messages WHERE conversation_id=%s`.

Not found / kisi aur user ka conversation → `404`.

---

## 4. Rename conversation
`PATCH /api/v1/chat/conversations/{conversation_id}`

Use kab: User thread ka naam change kare.

Payload:
```json
{ "title": "My new title" }
```

Flow: `ChatService.rename_conversation` → `ChatRepository.rename_conversation` → `UPDATE conversations SET title=%s WHERE id=%s AND user_id=%s`.

---

## 5. Delete conversation
`DELETE /api/v1/chat/conversations/{conversation_id}`

Use kab: Thread delete karna.

Payload: none. Response: `204 No Content`.

Flow: `ChatService.delete_conversation` → `ChatRepository.delete_conversation` → `DELETE FROM conversations WHERE id=%s AND user_id=%s`. Uske `messages` rows automatically delete ho jaate hain (`ON DELETE CASCADE` FK).

---

## 6. Send message (non-streaming)
`POST /api/v1/chat/conversations/{conversation_id}/messages`

Use kab: Jab streaming nahi chahiye — ek shot mein poora AI answer chahiye.

Payload:
```json
{ "content": "I feel demotivated", "category": "confidence", "locale": "en" }
```
`category`/`locale` optional.

Flow: `ChatService.send_message` → `AIService.respond` → `ChatRepository.save_turn`. The complete user and assistant messages and conversation title update commit in one transaction.

Response: `{"user_message": {...}, "assistant_message": {...}}`.

---

## 7. Stream chat (SSE) — main chat endpoint
`POST /api/v1/chat/stream`

Use kab: Normal chat UI mein (ChatGPT jaisa typing effect). iOS `URLSession` se POST karo, response `text/event-stream` hai.

Payload:
```json
{ "message": "I feel demotivated", "conversation_id": null, "category": "confidence", "locale": "en" }
```
`conversation_id` optional — null/absent do to naya conversation auto-create hota hai.

SSE events (order wise):
1. `event: conversation` → `{id, title}` — naya/existing conversation confirm hota hai (DB mein abhi kuch save nahi hua, sirf conversation confirm hua).
2. `event: chunk` (multiple times) → `{text}` — AI answer ka ek-ek part.
3. `event: done` → `{user_message, assistant_message, interrupted}` — tabhi aata hai jab AI ka answer mil jaata hai; user ka message aur AI ka reply dono ek saath, isi event par, DB mein save hote hain.
4. `event: error` → `{"detail": "Something went wrong. Please try again."}` — AI fail hua (done ki jagah aayega). Is case mein user ka sawal aur AI ka reply save nahi hote.

Flow: `api/chat.py` pehle `ChatService.resolve_conversation` call karta hai (naya create ya ownership check — yeh StreamingResponse shuru hone se PEHLE hota hai, isliye galat conversation_id pe clean 404 milta hai, broken stream nahi). Fir `ChatService.stream_message`:
1. `AIService.stream` → provider se chunk-by-chunk text (abhi tak DB mein kuch save nahi hua)
2. A complete reply is validated, then `ChatRepository.save_turn` saves both messages and updates the conversation in one transaction.

Treat chunks as provisional until `done`. A cutoff, invalid response, or disconnect during generation leaves the incomplete turn unsaved.

`created_at` uses ISO 8601 timestamps with `T`. Assistant `response_data` retains the existing keys. `lesson` is `""`, `practices` is `[]`, and `follow_up_questions` contains zero to two questions only when useful. A verified `scripture_reference` contains `title`, `reference`, and `verse`; otherwise it is `null` and `is_verified_scripture` is `false`.

---

## Quick decision for iOS dev
- Normal chat screen → sirf **API 7 (stream)** use karo, `conversation_id: null` first message ke liye, fir response ka `id` reuse karo.
- Sidebar/history screen → **API 2** (list) + **API 3** (open one).
- Rename/delete swipe actions → **API 4** / **API 5**.
- API 1 aur API 6 optional hain — zyadatar kaam sirf stream API se ho jaayega.

---

## AI ko conversation history kaise milti hai (context window)

- The prompt includes the stored summary, recent original messages, and current question. The configurable input target is 6,000 tokens, with up to 4,000 for original history and 400 for summary. The system prompt, tools, question, and framing count toward input; the output allowance is reserved separately against model context capacity. When older unsummarized messages cannot fit, the prompt and logs indicate the temporary gap.
- Background summarization is triggered at roughly 3,500 unsummarized history tokens, or earlier if the available context is smaller. After a successful turn, only the oldest complete exchanges needed to retain roughly 2,500 recent original tokens are merged into the summary, capped at 400 tokens. A large backlog is processed in token-sized batches. The updated summary is available to later requests.
- A successful batch updates `conversations.summary` and `summary_message_count` together. Original messages stay in PostgreSQL. Failed or interrupted jobs can be picked up on later requests.
