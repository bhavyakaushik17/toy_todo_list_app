# Todo App — Beginner’s Guide

This document describes the **Todo App**: an agentic todo list with a React frontend and a FastAPI backend. It’s written for complete beginners. You can run it **locally** or **deploy** it to Google Cloud (backend on Cloud Run, frontend on Firebase Hosting); see [Deploy with Cloud Run](DEPLOY_CLOUD_RUN.md).

---

## 1. What We Built (In Plain English)

We built a **todo list app** where you can:

- **See** all your todos on one page
- **Add** a new todo by typing text and clicking “Add”
- **Mark** a todo as done or not done (checkbox)
- **Delete** a todo you don’t need anymore
- **Do all of the above in natural language** — e.g. “Add buy milk”, “List my tasks”, “Mark task 1 done”, “Delete task 2” — via an **agent** that interprets your message and performs the right actions.
- **Chat remembers the conversation** — The agent uses **sessions** (OpenAI Agents SDK): each chat has a session id, and the assistant sees prior messages in that session so you can say things like “mark the first one done” after “list my tasks”.
- **Get action items from emails** — You can ask the agent “What are my action items from emails?” or “Follow-ups from contract renewal?”; the agent uses a **RAG** flow (retrieve email chunks, then extract action items with the LLM) and replies with a list.
- **Add a task to Google Calendar** — You can say “Add task 2 to my calendar” or “Put task 1 on my calendar for tomorrow at 3pm”; the agent uses the **add_todo_to_google_calendar** tool (Google Calendar API via a service account) to create an event with that task’s title.

The app has two parts:

1. **Frontend** — The part you see in the browser: the todo list + form, and a **natural-language chat** with a **scrollable message list**. Built with **React**.
2. **Backend** — The part that stores the todos and answers requests. Built with **Python** and **FastAPI**. Todos are in a **SQLite** DB; agent **chat history** is in a **SQLite session store** (`conversations.db`). A **Todo Assistant** agent (OpenAI Agents SDK) handles natural language; a **RAG** pipeline supports “action items from emails”; and the **Google Calendar API** (service account) lets the agent add a chosen task as a calendar event.

You can use the form/buttons or the chat; both talk to the backend over **HTTP** and **JSON**. The agent uses the OpenAI API for chat and for RAG (embeddings and extraction).

---

## 2. Requirements

### 2.1 Functional Requirements (What the App Must Do)

| ID | Requirement | How We Did It |
|----|-------------|---------------|
| FR1 | User can view all todos | Frontend calls `GET /todos`; backend returns a list. |
| FR2 | User can add a todo with a title | Frontend sends `POST /todos` with `{ title, completed }`; backend creates and returns the new todo. |
| FR3 | User can mark a todo complete or incomplete | Frontend sends `PUT /todos/{id}` with `{ completed: true/false }`; backend updates and returns the todo. |
| FR4 | User can delete a todo | Frontend sends `DELETE /todos/{id}`; backend removes it and returns 204. |
| FR5 | User can create/read/update/delete tasks using natural language | Frontend sends the user’s message to `POST /agent/chat` (with optional `session_id` for continuity); backend runs the Todo Assistant agent with SDK **sessions** so history is preserved; reply and full **messages** list are returned and shown in a scrollable chat UI. |
| FR6 | User can ask for action items from emails | Agent has a tool that runs RAG (query → retrieve chunks → extract action items); user can ask e.g. “What are my action items from emails?” and get a list. |
| FR7 | User can add a chosen task to Google Calendar via natural language | Agent has **add_todo_to_google_calendar** (task_id, optional start/end time); user says e.g. “Add task 2 to my calendar” or “Put task 1 on my calendar for tomorrow at 3pm”. Requires Google Calendar API setup (service account + shared calendar). |

### 2.2 Non-Functional Requirements (How It Should Behave)

| ID | Requirement |
|----|-------------|
| NFR1 | Frontend and backend run separately (different processes/ports). |
| NFR2 | Data is stored in a SQLite database on the backend (todos persist when the backend restarts). |
| NFR3 | The frontend works in a modern browser (Chrome, Firefox, Safari, Edge). |
| NFR4 | The agent requires an OpenAI API key (set `OPENAI_API_KEY`); REST API works without it. |
| NFR5 | Google Calendar integration is optional; requires `GOOGLE_APPLICATION_CREDENTIALS` and `GOOGLE_CALENDAR_ID` (calendar shared with the service account). |
| NFR6 | RAG requires a Pinecone API key (`PINECONE_API_KEY`) and an index (dimension 1536, metric cosine); create the index in the Pinecone console before first run. |

---

## 3. High-Level Design

### 3.1 Frontend (React)

The frontend is a **single-page app** that:

- Runs in the **browser** (e.g. at `http://localhost:5174` or on Firebase Hosting).
- Is served and built by **Vite** (dev server + bundler).
- Uses **React** for the UI and **axios** for HTTP calls.

**Main pieces:**

- **App** — Loads todos on startup, shows loading/error, and renders the form + list + AgentChat. Keeps the list in state and refetches after add/update/delete or after an agent reply.
- **AddTodo** — Input field and “Add” button; calls the API to create a todo, then asks App to refresh the list.
- **TodoList** — Renders the list of todos or “No todos yet.”
- **TodoItem** — One row: checkbox (toggle completed), title, “Delete” button; calls the API to update or delete, then asks App to refresh.
- **AgentChat** — “Or ask in natural language” section: **scrollable message list** (user/assistant bubbles), then text input + Send. Sends `POST /api/agent/chat` with `message` and optional **session_id**; receives `{ response, session_id, messages }` and sets messages so the thread is visible. Triggers list refresh after each reply.
- **api.js** — getTodos, createTodo, updateTodo, deleteTodo, and **agentChat(message, sessionId)** (returns full `{ response, session_id, messages }`). Uses `VITE_API_URL` when set (e.g. Cloud Run); otherwise `/api` for the Vite proxy.

So: **one screen**, **one list**, **one form** to add, **per-item** actions for complete/delete, and **session-based natural-language chat** with a scrollable history.

### 3.2 Backend (FastAPI)

The backend is an **HTTP API** that:

- Runs as a **Python process** (e.g. with **uvicorn** at `http://127.0.0.1:8000` or on Cloud Run).
- Uses **FastAPI** for routes, validation, and JSON.
- Stores todos in a **SQLite database** (file `backend/todos.db`) via **SQLAlchemy**, so data persists across restarts.

**Main pieces:**

- **Pydantic models** — `Todo` (id, title, completed), `TodoCreate` (title, completed), `TodoUpdate` (optional title, completed). Used to validate request/response bodies.
- **Database** — `database.py`: SQLite engine, `TodoModel` table (id, title, completed), `SessionLocal`, and `get_db()` dependency that gives each request its own DB session. Tables are created on startup via `init_db()`.
- **Endpoints** — REST todos + `GET /health`. **`POST /agent/chat`**: body `{ "message": "...", "session_id"?: "..." }`; returns `{ "response": "...", "session_id": "...", "messages": [ { "role": "user"|"assistant", "content": "..." } ] }`. **RAG**: `POST /rag/retrieve` (query, top_k → chunks), `POST /rag/action-items` (query, top_k → extracted action items). REST uses `Depends(get_db)`; the agent uses a **SQLiteSession** (SDK) per `session_id` for conversation history.
- **Agent** — `agent.py`: **Todo Assistant** with **OpenAI Agents SDK**. Tools: `list_todos`, `create_todo`, `update_todo`, `delete_todo` (todo CRUD); **`get_action_items_from_emails_tool`** (RAG: query → retrieve chunks → extract action items); **`add_todo_to_google_calendar`** (task_id, optional start_iso/end_iso/timezone → creates event on user’s Google Calendar via Calendar API). Runs with `Runner.run(..., session=session)` so the SDK loads/saves history. **Guardrails**: input guardrail blocks off-topic/abusive messages before the agent runs; output guardrail blocks replies that contain secret-like content; tool guardrails reject tool arguments containing secrets (e.g. `sk-`). Requires **OPENAI_API_KEY**; Google tools require **GOOGLE_APPLICATION_CREDENTIALS** and **GOOGLE_CALENDAR_ID**.
- **RAG** — `rag.py`: dummy emails in `data/dummy_emails.py`, chunked and embedded (OpenAI), stored in **Pinecone** (vector DB); `retrieve()` and `get_action_items_from_emails()` used by the agent and by the RAG endpoints. Requires **PINECONE_API_KEY**.
- **Google Calendar** — `calendar_client.py`: uses **Google Calendar API** with a **service account**; `create_event(title, start_iso, end_iso, timezone)` inserts an event into the calendar identified by `GOOGLE_CALENDAR_ID` (the calendar must be shared with the service account email).
- **CORS** — Allows frontend origin (localhost and any URLs in `CORS_ORIGINS` env var for production).
- **Exception handlers** — Guardrail tripwires: **400** for input/tool guardrails (with `detail` and `code`: `input_guardrail` or `tool_guardrail`), **500** for output guardrail (`output_guardrail`). Other exceptions return 500 with error details for debugging.

So: **REST API** + **agentic chat with sessions** + **RAG for email action items** + **Google Calendar** (add task as event), **SQLite** for todos and agent sessions, **no auth**, **single shared list**.

---

## 4. Box Diagram (High-Level Architecture)

```
┌────────────────────────────────────────────────────────────────────────────┐
│                           YOUR BROWSER                                     │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │                     FRONTEND (React + Vite)                          │  │
│  │  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌────────────┐   │  │
│  │  │    App      │  │  AddTodo    │  │  TodoList   │  │  TodoItem  │   │  │
│  │  │ (state,     │  │ (input +    │  │ (list of    │  │ (checkbox, │   │  │
│  │  │  fetch)     │  │  Add btn)   │  │  items)     │  │  delete)   │   │  │
│  │  └──────┬──────┘  └──────┬──────┘  └──────┬──────┘  └─────┬──────┘   │  │
│  │         │                │                │               │          │  │
│  │  ┌──────┴────────────────┴────────────────┴───────────────┴───────┐  │  │
│  │  │  AgentChat (scrollable messages, session_id → POST /agent/chat)│  │  │
│  │  └────────────────────────────────────────────────────────────────┘  │  │
│  │                                  │                                   │  │
│  │                         ┌────────▼────────┐                          │  │
│  │                         │     api.js      │  HTTP (axios)            │  │
│  │                         │  todos +        │ /api/todos,              │  │
│  │                         │  agentChat()    │ /api/agent/chat          │  │
│  │                         └────────┬────────┘                          │  │
│  └──────────────────────────────────┼───────────────────────────────────┘  │
└─────────────────────────────────────┼──────────────────────────────────────┘
                                      │
                        (Vite proxy: /api → backend, or VITE_API_URL in prod)
                                      │
┌─────────────────────────────────────▼──────────────────────────────────────┐
│                    VITE DEV SERVER (local) or FIREBASE HOSTING (prod)      │
└───────────────────────────────────────┬────────────────────────────────────┘
                                        │
                                        │ HTTP (e.g. GET /todos, POST /todos)
                                        │
┌───────────────────────────────────────▼────────────────────────────────────┐
│                     BACKEND (FastAPI + Uvicorn)                            │
│                    localhost:8000 or Cloud Run                              │
│  ┌───────────────────────────────────────────────────────────────────────┐ │
│  │  REST: GET/POST /todos, GET/PUT/DELETE /todos/{id}, GET /health       │ │
│  │  Agent: POST /agent/chat → Todo Assistant (todo CRUD, RAG, Google   │ │
│  │         Calendar tools); RAG: /rag/retrieve, /rag/action-items      │ │
│  └───────────────────────────────────────────────────────────────────────┘ │
│  ┌───────────────────────────────────────────────────────────────────────┐ │
│  │  SQLite: todos.db (todos table); conversations.db (agent sessions)    │ │
│  │  RAG: Pinecone (chunked emails + embeddings; PINECONE_API_KEY)         │ │
│  └───────────────────────────────────────────────────────────────────────┘ │
└────────────────────────────────────────────────────────────────────────────┘
```

**In words:**

- **Browser** runs the React app (todo list, form, **AgentChat** with scrollable message list + `api.js`).
- The app sends **/api/todos** and **/api/agent/chat** (with optional session_id); **Vite** proxies to the backend locally, or the built app calls the backend URL directly when deployed.
- The **backend** serves REST todos, **agent chat with SDK sessions** (history in `conversations.db`), **RAG** (retrieval + action-items from **Pinecone**), and **Google Calendar** (agent tool creates events via Calendar API).

---

## 5. Technical Details

### 5.1 Tech Stack

| Layer    | Technology | Purpose |
|----------|------------|--------|
| Frontend | React 19  | UI components and state |
| Frontend | Vite 7    | Dev server, bundling, proxy |
| Frontend | axios     | HTTP client for the API |
| Backend  | Python 3.13+ | Runtime |
| Backend  | FastAPI   | Web framework, validation, OpenAPI |
| Backend  | Uvicorn   | ASGI server to run FastAPI |
| Backend  | SQLAlchemy 2.x | ORM and DB access |
| Backend  | SQLite   | Database (single file `backend/todos.db`) |
| Backend  | openai-agents (OpenAI Agents SDK) | Agent, function tools, SQLiteSession for chat history, input/output/tool guardrails |
| Backend  | OpenAI API | Agent chat, RAG embeddings and extraction (OPENAI_API_KEY) |
| Backend  | Pinecone   | Vector DB for RAG (email chunks; PINECONE_API_KEY) |
| Backend  | Google Calendar API | Add task as event (service account; GOOGLE_APPLICATION_CREDENTIALS, GOOGLE_CALENDAR_ID) |
| Backend  | google-api-python-client, google-auth | Calendar API client |
| Tooling  | uv         | Python env and dependencies |

### 5.2 API Summary

| Method | Path | Request body | Response |
|--------|------|--------------|----------|
| GET    | /todos | — | List of `{ id, title, completed }` |
| POST   | /todos | `{ "title": "string", "completed": false }` | One todo |
| GET    | /todos/{id} | — | One todo or 404 |
| PUT    | /todos/{id} | `{ "title"?: "string", "completed"?: bool }` | Updated todo or 404 |
| DELETE | /todos/{id} | — | 204 No Content or 404 |
| GET    | /health | — | `{ "status": "ok" }` |
| POST   | /agent/chat | `{ "message": "string", "session_id"?: "string" }` | `{ "response": "string", "session_id": "string", "messages": [ ... ] }` — or **400** (input/tool guardrail) / **500** (output guardrail) with `{ "detail", "code" }` |
| POST   | /rag/retrieve | `{ "query": "string", "top_k"?: 5 }` | `{ "chunks": [ { "text", "email_id", "subject", "from", "distance" } ] }` |
| POST   | /rag/action-items | same as retrieve | `{ "action_items": [ "string" ], "chunks_used": N }` |

All JSON. The agent uses the same todo data as the REST endpoints. Chat history is keyed by `session_id` (SDK SQLiteSession).

### 5.3 Important Files

| Path | Role |
|------|------|
| **Frontend** | |
| `frontend/src/App.jsx` | Root component: state, fetch on load, AddTodo, TodoList, AgentChat. |
| `frontend/src/api.js` | Axios: `baseURL` from `VITE_API_URL` (production) or `/api` (local proxy); getTodos, createTodo, updateTodo, deleteTodo, **agentChat(message, sessionId)**. |
| `frontend/src/AddTodo.jsx` | Form to add a todo; calls createTodo then refresh. |
| `frontend/src/TodoList.jsx` | Renders list of TodoItem or empty message. |
| `frontend/src/TodoItem.jsx` | One todo: checkbox, title, delete; calls update/delete then refresh. |
| `frontend/src/AgentChat.jsx` | Scrollable message list (user/assistant), input + Send; keeps sessionId, sends it with each message; sets messages from response. |
| `frontend/vite.config.js` | Proxy `/api` → `http://127.0.0.1:8000` (strip `/api` prefix) for local dev. |
| **Backend** | |
| `backend/main.py` | FastAPI app: CORS, REST, **POST /agent/chat** (session_id, normalizes session items to messages; handles guardrail exceptions with 400/500), **POST /rag/retrieve**, **POST /rag/action-items**, exception handlers. |
| `backend/agent.py` | Todo Assistant: TodoAgentContext, list/create/update/delete tools, **get_action_items_from_emails_tool**, **add_todo_to_google_calendar**; **input/output/tool guardrails** (topic check, no secrets in output, block secrets in tool args); run_todo_agent(..., session=session). |
| `backend/calendar_client.py` | Google Calendar API: create_event(title, start_iso, end_iso, timezone); uses service account credentials and GOOGLE_CALENDAR_ID. |
| `backend/rag.py` | Chunking, OpenAI embeddings, **Pinecone** index (namespace `emails`), retrieve(), get_action_items_from_emails(), extract_action_items_from_chunks(). |
| `backend/data/dummy_emails.py` | Dummy email documents for RAG. |
| `backend/database.py` | SQLite engine, `TodoModel`, `SessionLocal`, `get_db()`, `init_db()`. |
| `backend/pyproject.toml` | Dependencies: fastapi, uvicorn, sqlalchemy, openai-agents, numpy, google-api-python-client, google-auth; run with `uv`. |
| **Docs** | |
| `docs/DEPLOY_CLOUD_RUN.md` | Step-by-step deployment to Google Cloud Run (backend) and Firebase Hosting (frontend). |

### 5.4 How to Run

**Local:**

1. **Backend** (terminal 1). For the **agent** (natural language), set your OpenAI API key first:
   ```bash
   cd backend
   export OPENAI_API_KEY=sk-...   # optional for REST; required for POST /agent/chat
   uv run uvicorn main:app --reload --port 8000
   ```
2. **Frontend** (terminal 2):
   ```bash
   cd frontend
   npm run dev
   ```
3. Open the URL Vite prints (e.g. **http://localhost:5174**). Use the form to add/toggle/delete, or the chat to e.g. “Add buy milk”, “List my tasks”, “Mark task 1 done”, “What are my action items from emails?”, “Add task 2 to my calendar for tomorrow at 3pm” (Google Calendar requires env vars; see backend README). The chat keeps history for the session (scrollable message list).

**In the cloud:** Backend on **Cloud Run**, frontend on **Firebase Hosting**. See [Deploy with Cloud Run](DEPLOY_CLOUD_RUN.md).

---

## 6. Current Scope

- **SQLite for todos and agent sessions** — File-based; good for one machine. Agent chat history in `conversations.db`; RAG vectors in **Pinecone** (index `toy-app-rag`, namespace `emails`).
- **No user accounts or auth** — One shared todo list; each chat session is identified only by session_id (no login).
- **Single list** — No folders, tags, or filters for todos.
- **OpenAI API key required for agent and RAG** — REST todos work without it; chat and “action items from emails” need the key.
- **Google Calendar optional** — “Add task to calendar” requires a service account and calendar shared with it; see backend README. If not configured, the tool returns a clear error.

The app provides **REST + agentic chat with session memory + RAG for email action items + Google Calendar (add task as event)**. You can add auth, multi-user todos, and incremental email ingestion later.
