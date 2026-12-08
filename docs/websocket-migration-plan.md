# WebSocket Migration Plan — REST API → Streaming WebSocket

> **Goal:** Convert the existing `POST /chat` REST endpoint into a streaming WebSocket endpoint so the backend can stream LLM tokens to the client. The same WebSocket must be designed to support multiple message **types** (plain chat text now; PDF / TXT / CSV document sharing later) by using a JSON envelope with a `type` discriminator.

---

## 1. Background & Current State

| Area | Current | Target |
|------|---------|--------|
| Transport | HTTP `POST /chat` | WebSocket `/ws/chat` |
| Request shape | `{"message": str}` | JSON envelope `{"type": "chat", "payload": {...}}` |
| Response shape | `{"answer": str}` (single) | Streamed tokens / final message |
| LLM call | `ChatService.ask()` → `chain.invoke()` (blocking) | `chain.stream()` / `astream()` (streaming) |
| Routing | `app/api/routes/chat.py` (REST router) | New WebSocket route + kept REST route (optional fallback) |
| Frontend coupling | Single request → single response | Persistent connection, bi-directional |

### Key existing files
- `app/main.py` — FastAPI app, includes `chat_router`.
- `app/api/routes/chat.py` — `POST /chat` with `ChatRequest` / `ChatResponse`.
- `app/services/chat_services.py` — `ChatService.ask()` invokes `SUPPORT_PROMPT | model`.
- `app/Infrastructure/llm/gemini.py` — `get_chat_model()` returns `ChatGoogleGenerativeAI`.
- `app/Infrastructure/llm/prompts.py` — `SUPPORT_PROMPT`, `RAG_PROMPT`.
- `app/core/config.py` — settings incl. `gemini_api_key`, `model_name`, `model_temperature`.

---

## 2. Design Decisions

### 2.1 Message Envelope (JSON)

All WebSocket frames (both directions) use a single JSON envelope:

```json
{
  "type": "chat",
  "payload": {
    "message": "Hello"
  }
}
```

- `type` (string, required) — discriminator. Allowed values now: `"chat"`. Reserved for future: `"document"`, `"pdf"`, `"txt"`, `"csv"`, `"ping"`, `"pong"`, `"error"`, `"end"`.
- `payload` (object, required) — type-specific data.

### 2.2 Server→Client Stream Frames

While streaming an LLM answer the server sends successive frames:

```json
{ "type": "token", "payload": { "text": "Hel" } }
{ "type": "token", "payload": { "text": "lo" } }
{ "type": "end",  "payload": { "text": "Hello, how can I help?" } }
```

On error:

```json
{ "type": "error", "payload": { "message": "Invalid payload" } }
```

### 2.3 Routing strategy

- Keep the existing REST `POST /chat` for backward compatibility / Swagger testing.
- Add a new WebSocket endpoint `ws://.../ws/chat`.
- Introduce `app/api/routes/ws_chat.py` for the WebSocket route.
- Introduce `app/schemas/ws.py` for the envelope Pydantic models.
- Extend `ChatService` with an async streaming method `astream(question)`.

### 2.4 Streaming approach

Use LangChain's async streaming on the existing chain:

```python
async for chunk in self.chain.astream(question):
    yield chunk.content
```

`ChatGoogleGenerativeAI` supports `astream` natively, so no new dependency is required (`websockets` and `langchain` already in `requirements.txt`).

### 2.5 Lifecycle

```
Client                           Server
  |--- HTTP GET /ws/chat (Upgrade)-->|  accept WebSocket
  |<-------  connected (open)  ------|
  |--- text frame: {"type":"chat"}-->|  parse envelope, validate, dispatch
  |<------ {"type":"token"} ---------|  stream chunks
  |<------ {"type":"token"} ---------|
  |<------ {"type":"end"}  ---------|  final assembled answer
  |--- ping (optional) ------------->|
  |<------ pong ---------------------|
  |--- close ----------------------->|  disconnect
```

---

## 3. Step-by-Step Implementation

### Step 1 — Define WebSocket envelope schemas
Create `app/schemas/__init__.py` and `app/schemas/ws.py` with Pydantic models:
- `WSIncomingMessage` — discriminated by `type`.
- `ChatPayload` — `{ message: str }`.
- `TokenPayload`, `EndPayload`, `ErrorPayload` — for outgoing frames.
- `WSOutgoingMessage` — generic outgoing envelope.

### Step 2 — Add async streaming to `ChatService`
In `app/services/chat_services.py`:
- Add `async def astream(self, question: str) -> AsyncIterator[str]:` using `self.chain.astream(question)`.
- Keep existing `ask()` for the REST endpoint.

### Step 3 — Create the WebSocket route
Create `app/api/routes/ws_chat.py`:
- `@router.websocket("/ws/chat")`
- Accept connection.
- Loop: `await websocket.receive_json()` → validate envelope → dispatch by `type`.
- For `type == "chat"`: iterate `ChatService.astream()`, send `token` frames, then an `end` frame.
- For unknown `type`: send `error` frame.
- Handle `WebSocketDisconnect` cleanly.

### Step 4 — Register the WebSocket router
In `app/main.py`:
- Import and include the new `ws_chat` router alongside the existing `chat_router`.

### Step 5 — Optional: WebSocket ping/pong keep-alive
Send periodic `ping` from client or server to detect dead connections (can be deferred).

### Step 6 — Manual verification
- Start the server: `uvicorn app.main:app --reload`.
- Connect with a WebSocket client (e.g., `wscat`, Postman, browser console, or a small test script).
- Send `{"type":"chat","payload":{"message":"hi"}}` and confirm streamed `token` + `end` frames.

---

## 4. File Changes Summary

| File | Action |
|------|--------|
| `app/schemas/__init__.py` | **Create** (empty package init) |
| `app/schemas/ws.py` | **Create** — envelope Pydantic models |
| `app/services/chat_services.py` | **Edit** — add `astream()` method |
| `app/api/routes/ws_chat.py` | **Create** — WebSocket endpoint |
| `app/main.py` | **Edit** — include `ws_chat` router |
| `app/api/routes/chat.py` | **Keep** — REST fallback (no change needed) |

---

## 5. Future-Proofing (Out of Scope Now)

- `type: "document"` / `"pdf"` / `"txt"` / `"csv"` — file upload over WebSocket (binary frames or base64 in payload), parsed and ingested into the RAG vector store.
- Session/conversation memory per WebSocket connection (LangChain `RunnableWithMessageHistory`).
- Auth handshake on connect (token in query string or first frame).
- Rate limiting and max message size.

---

## 6. TODO Checklist

- [x] **T1** Create `app/schemas/__init__.py` ✅
- [x] **T2** Create `app/schemas/ws.py` with `WSIncomingMessage`, `ChatPayload`, `TokenPayload`, `EndPayload`, `ErrorPayload`, `WSOutgoingMessage` ✅
- [x] **T3** Add `async def astream(question)` to `ChatService` using `self.chain.astream()` ✅
- [x] **T4** Create `app/api/routes/ws_chat.py` with `/ws/chat` WebSocket endpoint ✅
- [x] **T5** Accept connection, parse JSON, validate envelope, dispatch by `type` ✅
- [x] **T6** For `type: "chat"`: stream `token` frames then `end` frame ✅
- [x] **T7** Handle unknown types with `error` frame; handle `WebSocketDisconnect` cleanly; non-JSON frames send `error` and keep connection open ✅
- [x] **T8** Register `ws_chat` router in `app/main.py` ✅
- [x] **T9** Verify server starts: `uvicorn app.main:app --reload` ✅
- [x] **T10** Connect with a WebSocket client and confirm successful connection ✅
- [x] **T11** Send `{"type":"chat","payload":{"message":"hello"}}` and confirm streamed response ✅
- [ ] **T12** (Future) Add `document`/`pdf`/`txt`/`csv` type handlers
- [ ] **T13** (Future) Add per-connection conversation memory
- [ ] **T14** (Future) Add auth handshake on connect

---

## 7. Verification Results

All implemented items were verified with a live WebSocket client against a running server:

- ✅ Connection establishes on `ws://127.0.0.1:8010/ws/chat`.
- ✅ Valid chat streams `token` frames followed by a final `end` frame.
- ✅ Non-JSON frames, unsupported `type`, and empty `message` all return an `error` frame **without** closing the connection.
- ✅ A valid message succeeds immediately after error frames (connection resilience confirmed).
- ✅ LLM streaming failures are caught and reported as an `error` frame (connection stays open for retry).
- ✅ REST `POST /chat` endpoint left intact for backward compatibility / Swagger testing.

> Note: the venv uses Python 3.9; Gemini SDK emits EOL warnings but functions. Consider upgrading to Python 3.10+ when convenient (out of scope here).
