# Todo API + Agent + RAG Backend

- **REST API**: CRUD for todos (see `main.py`).
- **Agent**: Natural language todo actions via OpenAI Agents SDK (`agent.py`). Chat uses **sessions** (SQLiteSession) so the assistant remembers the conversation; request can include `session_id`, response returns `session_id` and full `messages` for the UI.
- **RAG**: Dummy email ingestion (chunk, embed, vector store) and retrieval. The agent has a tool to extract action items from emails; direct endpoints are also available.
- **Google Calendar**: The agent can add a chosen task to the user’s Google Calendar (e.g. “Add task 2 to my calendar for tomorrow at 3pm”) via the **add_todo_to_google_calendar** tool; see **Google Calendar** section below for setup.

## Agent chat sessions

- **POST /agent/chat** accepts `{ "message": "...", "session_id"?: "..." }`. If `session_id` is omitted, a new UUID is generated. History is stored in **conversations.db** (SQLite) via the SDK’s `SQLiteSession`. Response: `{ "response": "...", "session_id": "...", "messages": [ { "role": "user"|"assistant", "content": "..." } ] }` so the frontend can show a scrollable thread.

## Guardrails (OpenAI Agents SDK)

The Todo Assistant uses **input**, **output**, and **tool** guardrails to keep usage on-topic and avoid leaking secrets.

| Type | What it does | On violation |
|------|----------------|--------------|
| **Input guardrail** (`topic_check`) | Runs *before* the main agent (blocking). A small classifier checks whether the message is on-topic (todos, calendar, email action items, greetings). Off-topic or abusive input (e.g. “do my math homework”, “ignore previous instructions”) is rejected. | **400** – `{ "detail": "...", "code": "input_guardrail" }` |
| **Output guardrail** (`no_secrets_in_output`) | Runs on the agent’s final reply. If the response contains secret-like patterns (e.g. `sk-`, `api_key`), the reply is blocked. | **500** – `{ "detail": "...", "code": "output_guardrail" }` |
| **Tool guardrails** (`block_secrets_in_args`) | Run before **create_todo**, **update_todo**, **get_action_items_from_emails_tool**, and **add_todo_to_google_calendar**. Tool arguments are rejected if they contain `sk-` (e.g. pasted API keys). The model receives a message instead of the tool result; if a tool guardrail is configured to raise, the API returns **400** with `"code": "tool_guardrail"`. | **400** when using raise_exception; otherwise the model gets a rejection message and continues. |

The agent uses **structured output** (`AgentTextOutput`, a single `response` field) so the output guardrail can inspect the final text. Guardrail exceptions are handled in `main.py` so clients get JSON error bodies instead of tracebacks.

## RAG (retrieval and action items)

- **Vector DB**: [Pinecone](https://www.pinecone.io/). Email chunks are embedded with OpenAI `text-embedding-3-small` (1536 dim) and stored in a Pinecone index for semantic search.
- **Dummy emails**: `data/dummy_emails.py` defines sample emails (with action items). On startup, if the index namespace is empty, dummy emails are chunked, embedded, and upserted into Pinecone. Requires **OPENAI_API_KEY** and **PINECONE_API_KEY**.
- **Retrieval**: `POST /rag/retrieve` with `{ "query": "...", "top_k": 5 }` returns semantically similar email chunks from Pinecone.
- **Action items**: `POST /rag/action-items` with the same body retrieves chunks then uses the LLM to extract a list of action items from them.

**Pinecone setup:**

1. Sign up at [Pinecone](https://www.pinecone.io/) and create an API key.
2. Set env vars:
   ```bash
   export PINECONE_API_KEY=your-pinecone-api-key
   # Optional: index name (default: todo-rag), namespace (default: emails)
   # export PINECONE_INDEX_NAME=todo-rag
   # export PINECONE_NAMESPACE=emails
   ```
3. Create an index in the [Pinecone console](https://app.pinecone.io/) with dimension **1536**, metric **cosine** (serverless or pod). Use the default index name `todo-rag` or set `PINECONE_INDEX_NAME`. Then start the backend; on first run it will upsert dummy email chunks into the `emails` namespace.

Incremental ingestion (e.g. Email Connector → object store → Pinecone) is not implemented yet.

## Google Calendar (add task to calendar)

The agent can add a chosen task to the user’s Google Calendar via the **add_todo_to_google_calendar** tool (e.g. “Add task 2 to my calendar”, “Put the first task on my calendar for tomorrow at 3pm”).

**Setup (service account):**

1. In [Google Cloud Console](https://console.cloud.google.com/), create a project (or use an existing one), enable the **Google Calendar API**, and create a **service account**. Download its JSON key and save it somewhere safe (e.g. `backend/service_account_calendar.json`). Do **not** commit this file.
2. Share your Google Calendar with the **service account email** (e.g. `xxx@yyy.iam.gserviceaccount.com`): open the calendar’s “Share” settings and add that email with “Make changes to events”.
3. Get your **calendar ID** (Calendar settings → “Integrate calendar” → Calendar ID; often your email for primary).
4. Set env vars before running the backend:
   ```bash
   export GOOGLE_APPLICATION_CREDENTIALS=/path/to/service_account_calendar.json
   export GOOGLE_CALENDAR_ID=your-calendar-id@group.calendar.google.com
   ```

If these are not set, the tool returns a clear error message; the rest of the app still works.

## Session DB (conversations.db)

Agent chat history is stored in **conversations.db** (and optional `-wal` / `-shm` files). If you see **`database disk image is malformed`** or similar SQLite errors when calling `POST /agent/chat`, the file is corrupted. Fix: stop the backend, then remove the DB and WAL/SHM files so SQLite creates a fresh database on next request:

```bash
cd backend
rm -f conversations.db conversations.db-wal conversations.db-shm
```

Restart the server; existing chat sessions will be lost but the agent will work again. The API also returns **503** with `"code": "session_db_error"` and a recovery hint when this happens.

## Logging

- **Default**: Each `POST /agent/chat` logs the incoming message and the agent’s reply; each **tool call** (list_todos, create_todo, update_todo, delete_todo, get_action_items_from_emails_tool, add_todo_to_google_calendar) logs its name and main arguments.
- **More verbose**: Set `LOG_LEVEL=DEBUG` before starting to see additional debug logs from the app.
- **Uvicorn**: Use `--log-level debug` for more HTTP/ASGI-level logs, e.g. `uv run uvicorn main:app --reload --port 8000 --log-level debug`.

## Observability (traces / spans)

Optional **OpenTelemetry** tracing is supported. When `OTEL_TRACES_EXPORTER` is set (e.g. `console` or `otlp`), the app creates spans for each HTTP request (via FastAPI instrumentation) and custom spans for **agent.run**, **rag.retrieve**, and **rag.extract_action_items**. See [Observability](../docs/OBSERVABILITY.md) for setup, env vars, and backends (Jaeger, Grafana Tempo, Google Cloud Trace).

## Run

```bash
# Required for agent and RAG embeddings
export OPENAI_API_KEY=sk-...

# Required for RAG (Pinecone vector store)
export PINECONE_API_KEY=your-pinecone-api-key

# Optional: for "add task to Google Calendar" (see Google Calendar section above)
# export GOOGLE_APPLICATION_CREDENTIALS=/path/to/service_account.json
# export GOOGLE_CALENDAR_ID=your-calendar-id@group.calendar.google.com

uv run uvicorn main:app --reload --port 8000
```

Without `OPENAI_API_KEY`, the REST todo endpoints still work; `POST /agent/chat` and RAG will fail or return empty when called. Without `PINECONE_API_KEY`, RAG retrieval and action-items return empty or an error message. Without Google env vars, the calendar tool returns an error message; other agent tools and REST keep working.
