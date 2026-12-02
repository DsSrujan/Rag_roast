# RepoRoast — Project Context & Architecture

RepoRoast is a full-stack RAG + agentic Git analytics platform where users paste a public GitHub URL to:
1. **Chat with the codebase** with clickable GitHub `file:line` citations.
2. **Roast the repository** in a dedicated `/roast` dashboard that analyzes real git history and roasts the team's work habits.
3. **Collaborate in Team Rooms** (`/room/{room_id}`) where teammates chat live alongside the shared RAG assistant.

---

## 1. Tech Stack & Strict Rules

- **Backend (`backend/`):**
  - Python 3.11+
  - FastAPI, Uvicorn, Pydantic
  - Built-in `sqlite3` (relational storage for repo overviews, commits, and file stats)
  - ChromaDB (local vector store)
  - `sentence-transformers` (`BAAI/bge-small-en-v1.5`)
  - Groq API (LLM inference + tool calling)
  - **Strict Rule:** Plain Python only. **Do NOT use LangChain or LlamaIndex.**
- **Frontend (`frontend/`):**
  - React + Vite + TypeScript
  - Tailwind CSS
  - Recharts (commit heatmaps and charts)
- **Streaming & Realtime:**
  - Server-Sent Events (SSE) for solo Chat Mode and Roast Mode so tool-calling steps and output tokens stream live to the UI.
  - FastAPI WebSockets (`/ws/rooms/{room_id}`) backed by an in-memory `ConnectionManager` for live multi-user Team Collaboration Rooms.

---

## 2. Core Architecture

### Ingestion (Once per Repo)
1. **Validation & Cloning:**
   - Validate GitHub URL strictly (`https://github.com/OWNER/REPO` only).
   - Clone with `--depth 300 --single-branch` and disabled git hooks.
   - Filter out binary files, lockfiles, `node_modules`, and files larger than 200KB.
2. **Code RAG (`code_chunks` collection in ChromaDB):**
   - AST-based chunking using Python `ast` first, with a line-window fallback for other languages.
   - Prepend file/symbol/line headers to chunks and store chunk metadata for exact citation mapping.
3. **Repo Overview (SQLite):**
   - Save the filtered directory tree, `README.md`, and key configuration files in SQLite so high-level architectural queries ("explain this codebase") can be answered accurately.
4. **Commit Data (SQLite + ChromaDB):**
   - Parse `git log` into SQLite tables (`commits` and `commit_files`) for exact analytics.
   - Embed commit messages into the ChromaDB `commits` collection.

### Chat Mode (RAG + Tool Calling)
- Bounded agent loop with `MAX_STEPS = 4`.
- Available tools:
  - `get_repo_overview`
  - `search_code`
  - `search_commits`
  - `get_file_hotspots`
  - `get_file_history`
- Citations are mapped directly from retrieved chunk metadata in Python (never hallucinated by the LLM) to produce clickable GitHub `file:line` links.
- Streamed via SSE (`tool_call` status events + answer tokens + structured citations).

### Roast Dashboard (Dedicated `/roast` View)
- **Instant Analytics Layer:**
  - `GET /api/repos/{id}/stats` queries SQLite directly to immediately render:
    - Commit heatmap (weekday vs. hour)
    - Cursed commit leaderboard
    - Contributor statistics
- **Agentic Roast Layer:**
  - `POST /api/roast` (SSE) accepts `intensity` (`Mild` / `Medium` / `Brutal`) and `anonymise` flag.
  - Bounded tool-calling loop with tools:
    - `get_commit_stats`
    - `find_bad_messages`
    - `get_late_night_commits`
    - `get_big_commits`
    - `get_file_hotspots`
  - Streams live `tool_call` status updates to the UI, followed by the streamed roast and per-person awards.
- **Safety Rule:**
  - Roast **work habits only** (commit timing, commit message quality, diff sizes, file churn). Never roast personal attributes.

### Team Collaboration Rooms (Core Feature)
- **Database (SQLite):**
  - `rooms`: `id`, `repo_id`, `created_at`
  - `messages`: `id`, `room_id`, `role` (`user` / `assistant`), `author_name`, `content`, `citations_json`, `created_at`
- **Realtime Sync:**
  - FastAPI WebSocket endpoint `/ws/rooms/{room_id}` backed by an in-memory `ConnectionManager` mapping `room_id -> active WebSockets` (tracking connected display names and broadcasting room events).
  - HTTP endpoints to create/fetch rooms for any indexed repository and load persisted room message history.
- **Collaboration UX:**
  - Every indexed repository can create and share a room link (`/room/{room_id}`).
  - Users enter a display name (no login/auth required for MVP) and see live presence of who is currently in the room.
  - Teammates chat with each other live in the room and can trigger the RAG agent (via `@ai` mention or an "Ask AI" toggle) so everyone sees the AI's live `tool_call` steps, streamed response tokens, and Python-mapped GitHub `file:line` citations together in real time.

---

## 3. UI & Design Rules (`frontend/`)

- Clean, sharp, editorial / developer-tool aesthetic with subtle, purposeful animations.
- **Strictly NO generic AI tropes:**
  - No purple/indigo gradients
  - No glowing neon blobs
  - No cliché sparkle or robot icons

---

## 4. Windows Compatibility Rules

- Use `pathlib.Path` everywhere for filesystem paths.
- Use `encoding="utf-8", errors="replace"` for all `git` subprocess calls.

---

## 5. Planned Folder Structure

```text
rag_roast/
├── PROJECT_CONTEXT.md
├── backend/                  # Python 3.11+ FastAPI service (plain Python, no LangChain/LlamaIndex)
│   ├── app/
│   │   ├── main.py           # FastAPI app, CORS, router registration
│   │   ├── config.py         # Settings, paths, model & Groq config
│   │   ├── db.py             # sqlite3 schema (repos, commits, commit_files, rooms, messages) & query helpers
│   │   ├── vector_store.py   # ChromaDB + sentence-transformers (BAAI/bge-small-en-v1.5)
│   │   ├── ingestion.py      # URL validation, safe git clone, filtering, AST/line chunking, log parsing
│   │   ├── llm.py            # Plain-Python Groq client & bounded tool-calling loop
│   │   ├── tools.py          # Chat & Roast tool implementations + Python citation mapping
│   │   ├── schemas.py        # Pydantic request/response, SSE & WebSocket event models
│   │   ├── ws_manager.py     # In-memory WebSocket ConnectionManager (room_id -> active sockets)
│   │   └── routers/          # API & WS routes (/api/repos, /api/chat, /api/roast, /api/rooms, /ws/rooms)
│   ├── data/                 # Local SQLite DB, ChromaDB persistence (gitignored)
│   └── requirements.txt
└── frontend/                 # React + Vite + TypeScript + Tailwind CSS + Recharts
    ├── src/
    │   ├── components/       # Editorial/dev-tool UI components, citation links, presence & trace pills
    │   ├── pages/            # Home/Chat view, /roast dashboard view, and /room/:roomId team room
    │   ├── charts/           # Recharts commit heatmap & contributor analytics visualizations
    │   ├── api/              # Fetch, SSE stream, and WebSocket room client helpers
    │   └── types/            # TypeScript interfaces aligned with backend schemas
    ├── index.html
    ├── package.json
    ├── tailwind.config.ts
    └── vite.config.ts
```
