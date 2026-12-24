# RepoRoast Storage & Ephemeral Clone Architecture

This document explains why cloned GitHub repositories are **not saved permanently on your hard drive**, what data is kept instead, and how RepoRoast answers codebase questions, generates roasts, and runs Team Rooms without keeping raw source clones on disk.

---

## 1. TL;DR — Why Cloned Repos Do Not Stay on Disk

When you submit a public GitHub URL (`https://github.com/OWNER/REPO`), RepoRoast only needs the repository on disk **long enough to extract and index its metadata, code chunks, and commit history**.

Once indexing finishes, [`ingest_repository`](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/ingestion.py#L403-L446) deletes the temporary clone directory inside a `finally` block using [`_safe_rmtree`](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/ingestion.py#L176-L183). Because of this:

- `settings.repos_dir` (`<OS temp dir>/reporoast_repos/`, e.g. `AppData\Local\Temp\reporoast_repos`) stays empty (`0.00 MB`) whenever an ingestion is not actively in progress.
- `repos.local_path` in SQLite is stored as an empty string (`""`).
- Large working trees, `.git` packfiles, Uvicorn `--reload` file-watcher restarts, and Windows/OneDrive file-sync churn are completely avoided.

---

## 2. Step-by-Step Lifecycle During Ingestion

When `POST /api/repos` is called in [`ingest_repo_endpoint`](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/routers/repos.py#L16-L23), the pipeline runs as follows:

1. **Strict URL Validation & Idempotency Check**
   - [`validate_github_url`](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/ingestion.py#L148-L167) allows only canonical `https://github.com/OWNER/REPO` URLs (rejecting `http://`, SSH URLs, `.git` suffixes, credentials, query strings, and extra paths).
   - If the repository is already in SQLite with `status == "ready"` and `total_chunks > 0`, `ingest_repository()` returns the existing record immediately without cloning again.

2. **Safe Temporary Shallow Clone**
   - [`clone_repository`](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/ingestion.py#L218-L246) clones into `<OS temp dir>/reporoast_repos/<owner>__<repo>` (`settings.repos_dir`) with:
     - `--depth 300 --single-branch` (`settings.clone_depth = 300` in [backend/app/config.py](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/config.py#L42))
     - `-c core.hooksPath=/dev/null` and `-c core.symlinks=false`
     - `GIT_TERMINAL_PROMPT=0` and `encoding="utf-8", errors="replace"` for Windows compatibility.
   - If `git clone` itself fails, `clone_repository()` deletes any partial folder before raising `IngestionError`.

3. **File Filtering & Overview Extraction**
   - [`collect_files_and_overview`](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/ingestion.py#L268-L315) walks the temporary clone while pruning noise and oversized files:
     - **Skipped directories (`IGNORED_DIRS`):** `.git`, `node_modules`, `__pycache__`, `.venv`/`venv`/`env`, cache folders, `dist`, `build`, `.next`, `target`, `vendor`, IDE folders, `coverage`, etc.
     - **Skipped lockfiles (`IGNORED_FILES`):** `package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `poetry.lock`, `pipfile.lock`, `cargo.lock`, `gemfile.lock`, `composer.lock`, `uv.lock`, `bun.lockb`, `flake.lock`.
     - **Skipped binaries & large files:** extensions in `BINARY_EXTENSIONS`, files containing null bytes (`\x00`) in the first 8 KB, empty files, symlinks, and files larger than `200 KB` (`settings.max_file_size_bytes`).
   - Extracts and caps the overview artifacts stored in SQLite:
     - Directory tree (`MAX_TREE_LINES = 800`)
     - Root `README` (`MAX_README_CHARS = 24,000`)
     - Key root config files (`MAX_CONFIG_FILE_CHARS = 4,000` each, `MAX_CONFIG_TOTAL_CHARS = 20,000` total)

4. **Git Commit History Parsing**
   - [`parse_git_log`](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/ingestion.py#L325-L400) runs `git log -n 300 --numstat --date=iso-strict` to extract SHA, author name/email, ISO-8601 timestamp, local `weekday` (`0..6`), local `hour` (`0..23`), commit message, and per-file insertions/deletions.

5. **AST + Line-Window Code Chunking**
   - [`chunk_repository_files`](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/chunking.py) chunks Python files using `ast` (functions, classes, methods for classes > 120 lines, and module-level code) and falls back to 60-line overlapping windows (15-line overlap) for other languages or unparseable files.
   - Each chunk records exact `file_path`, `symbol`, `start_line`, `end_line`, and `language`.

6. **Database & Vector Persistence + Atomic Rollback**
   - [`save_repo_ingestion`](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/db.py) writes the overview, `commits`, and `commit_files` into `backend/data/reporoast.db`.
   - [`index_code_chunks`](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/vector_store.py#L93-L129) and [`index_commits`](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/vector_store.py#L132-L172) embed chunks and commit messages locally using `BAAI/bge-small-en-v1.5` and store them in ChromaDB (`backend/data/chroma/`).
   - If vector indexing fails, `delete_repo(repo_id)` rolls back the SQLite record so no half-indexed repository remains.

7. **Guaranteed Cleanup (`finally` Block)**
   - Regardless of whether indexing succeeds or raises an exception, `finally: _safe_rmtree(repo_dir)` runs at the end of `ingest_repository()`.
   - [`_handle_remove_readonly`](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/ingestion.py#L170-L173) clears Windows read-only attributes (common inside `.git/objects/pack/*`) before deleting files so cleanup does not fail with `PermissionError`.

---

## 3. What Actually Stays on Your Hard Drive

All runtime data lives under `backend/data/` (which is gitignored in [.gitignore](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/.gitignore)):

| Path | Purpose | Retained After Ingestion? |
| :--- | :--- | :--- |
| `<OS temp dir>/reporoast_repos/` | Temporary staging folder used only during `ingest_repository()` (outside `backend/` and OneDrive) | **No** — deleted immediately in `finally` (`0.00 MB` at rest) |
| `backend/data/reporoast.db` | SQLite database (`repos`, `commits`, `commit_files`, `rooms`, `messages`) | **Yes** — compact structured metadata & commit stats |
| `backend/data/chroma/` | Local ChromaDB persistence (`code_chunks` and `commits` collections) | **Yes** — chunk text, metadata, and 384-d `BAAI/bge-small-en-v1.5` vectors |

### One-Time Shared Environment Files (Not Per-Repo)
- `backend/.venv/` — Python dependencies (`fastapi`, `chromadb`, `sentence-transformers`, `torch`, `groq`, etc.).
- `frontend/node_modules/` — Node packages for React, Vite, Tailwind, and Recharts.
- HuggingFace local cache (e.g., `C:\Users\sruja\.cache\huggingface\hub`) — stores the downloaded `BAAI/bge-small-en-v1.5` weights once across all repositories.

---

## 4. How Features Work Without the Cloned Folder

Every user-facing feature reads exclusively from SQLite and ChromaDB:

- **Codebase Chat (`/api/chat`) & Team Rooms (`/ws/rooms/{room_id}`):**
  - `get_repo_overview` reads `file_tree`, `readme_content`, and `config_summary` from SQLite (`repos`).
  - `search_code` queries ChromaDB `code_chunks` (which already holds the source snippets and `file_path` / `start_line` / `end_line` metadata) and constructs clickable `https://github.com/OWNER/REPO/blob/{branch}/{path}#L{start}-L{end}` links directly in Python.
  - `search_commits`, `get_file_hotspots`, and `get_file_history` query ChromaDB `commits` and SQLite `commits` / `commit_files`.
- **Roast Dashboard (`GET /api/repos/{id}/stats` & `POST /api/roast`):**
  - Heatmaps, cursed commit scores, contributor metrics, and file churn hotspots are computed directly from SQLite `commits` and `commit_files` in [backend/app/analytics.py](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/analytics.py).

---

## 5. Deleting Indexed Data Completely

Clicking the trash icon on any repository in the UI triggers `DELETE /api/repos/{repo_id}` in [`delete_repo_endpoint`](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/routers/repos.py#L59-L69), which:
1. Deletes the `repos` row in SQLite (cascading to `commits`, `commit_files`, `rooms`, and `messages`).
2. Calls [`delete_repo_vectors`](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/vector_store.py#L85-L90) to remove that `repo_id` from both ChromaDB collections (`code_chunks` and `commits`) and reset the Chroma cache.
3. Calls `cleanup_repo_files()` as a safe no-op if `local_path` is empty (or cleans up if a path was ever stored).
