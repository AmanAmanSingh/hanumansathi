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

Flow: `ChatService.send_message` →
1. `ChatRepository.add_message` (role=`user`) → `INSERT INTO messages`
2. `AIService.respond` → provider (mock/openai) se poora answer
3. `ChatRepository.add_message` (role=`assistant`) → `INSERT INTO messages`
4. `ChatRepository.touch_conversation` → `UPDATE conversations` (title auto-set if it was "New conversation", `updated_at` bumped)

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
4. `event: error` → `{detail}` — AI fail hua (done ki jagah aayega). Is case mein **kuch bhi save nahi hota** — user ka sawal bhi nahi, AI ka reply bhi nahi. Isliye DB mein kabhi aisa row nahi milega jisme sawal ho par uska jawab na ho.

Flow: `api/chat.py` pehle `ChatService.resolve_conversation` call karta hai (naya create ya ownership check — yeh StreamingResponse shuru hone se PEHLE hota hai, isliye galat conversation_id pe clean 404 milta hai, broken stream nahi). Fir `ChatService.stream_message`:
1. `AIService.stream` → provider se chunk-by-chunk text (abhi tak DB mein kuch save nahi hua)
2. Stream successfully khatam hone par (ya partial answer mil chuka ho) hi `ChatRepository.add_message` do baar call hota hai — pehle role=`user`, fir role=`assistant` — taaki dono hamesha saath save hon
3. `ChatRepository.touch_conversation` → `UPDATE conversations`

Agar AI call hi fail ho jaaye (zero answer), to `add_message` call hi nahi hota — na user ka sawal save hota hai, na assistant ka reply. Agar app/network beech mein disconnect ho jaye lekin kuch answer generate ho chuka tha, to wo partial answer user ke sawal ke saath save ho jaata hai (`interrupted: true` ke saath) — data loss nahi hota.

---

## Quick decision for iOS dev
- Normal chat screen → sirf **API 7 (stream)** use karo, `conversation_id: null` first message ke liye, fir response ka `id` reuse karo.
- Sidebar/history screen → **API 2** (list) + **API 3** (open one).
- Rename/delete swipe actions → **API 4** / **API 5**.
- API 1 aur API 6 optional hain — zyadatar kaam sirf stream API se ho jaayega.

---

## AI ko conversation history kaise milti hai (context window)

- The prompt includes the stored summary, recent original messages, and the current question. The window can keep more than 12 messages when they fit the 4,000-token budget. It uses `tiktoken` for text and reserves room for chat framing and the reply.
- Older messages are summarized in background batches of about six and merged into a summary capped at 400 tokens. Token pressure can trigger an earlier batch. The updated summary is available to later requests.
- A successful batch updates `conversations.summary` and `summary_message_count` together. Original messages stay in PostgreSQL. Failed or interrupted jobs can be picked up on later requests.
