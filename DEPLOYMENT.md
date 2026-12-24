# RepoRoast Free-Tier Deployment Guide (Supabase + Render + Cloudflare Pages)

This setup runs RepoRoast at **$0/month** while staying safely within Render's 512 MB RAM limit:
- **Database & Vector Store:** Supabase Postgres + `pgvector` (Free Tier)
- **Backend API & WebSockets:** Render Web Service (Free Tier, `requirements-render.txt` — no PyTorch/ChromaDB)
- **Embeddings:** Cloudflare Workers AI (`@cf/baai/bge-small-en-v1.5`, 10,000 Neurons/day free, **no credit card**) or Gemini API (`GEMINI_API_KEY`)
- **Frontend:** Cloudflare Pages (Free Tier)

---

## 1. Supabase Setup (Postgres + `pgvector`)
1. Create a free project at [supabase.com](https://supabase.com).
2. *(Optional)* Run [backend/supabase_schema.sql](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/supabase_schema.sql) in the **Supabase SQL Editor** (the backend also applies it automatically on startup).
3. Copy the **Session Pooler** connection string from **Project Settings → Database → Connect** (important: Render free services require the IPv4 pooler host `*.pooler.supabase.com:5432`, not the IPv6 direct host):
   ```text
   postgresql://postgres.<project-ref>:<DB_PASSWORD>@aws-0-<region>.pooler.supabase.com:5432/postgres
   ```

---

## 2. Remote Embeddings (Free, No Credit Card Required)
Since PyTorch exceeds Render's 512 MB RAM limit, choose **either** zero-card remote provider below:

### Option A — Cloudflare Workers AI (Recommended, already in your Cloudflare account)
1. In **Cloudflare Dashboard → Workers & Pages** (right sidebar), copy your **Account ID**.
2. Go to **My Profile → API Tokens → Create Token** (or **Workers AI → Use REST API → Create a Workers AI API Token**), using the **Workers AI** template (or `Account → Workers AI → Read & Edit`).
3. Set **`CF_ACCOUNT_ID`** and **`CF_API_TOKEN`** in Render (`@cf/baai/bge-small-en-v1.5`, 384 dims, 10,000 Neurons/day free).

### Option B — Google Gemini Embeddings (Single API key fallback)
1. Create a free API key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey) (no credit card).
2. Set **`GEMINI_API_KEY`** in Render (uses `gemini-embedding-001` with `outputDimensionality: 384`).

---

## 3. Backend on Render (Free Tier)
1. Push this repo to GitHub.
2. In Render: **New → Blueprint** (uses [render.yaml](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/render.yaml)) or **New → Web Service**:
   - **Root Directory:** `backend`
   - **Build Command:** `pip install -r requirements-render.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path:** `/api/health`
3. Set these Environment Variables in Render:
   - `DATABASE_URL` = your Supabase Session Pooler URI
   - `CF_ACCOUNT_ID` + `CF_API_TOKEN` *(or `GEMINI_API_KEY`)*
   - `GROQ_API_KEY` = `gsk_...`
   - `GROQ_MODEL` = `openai/gpt-oss-120b`
   - `FRONTEND_ORIGINS` = `https://<your-project>.pages.dev`
   - `FRONTEND_ORIGIN_REGEX` = `https://.*\.pages\.dev`
4. Verify `https://<your-render-service>.onrender.com/api/health` returns:
   - `"database": {"ok": true, "engine": "supabase-postgres", ...}`
   - `"embeddings": "cloudflare-workers-ai"` *(or `"gemini-embeddings"`)*

---

## 4. Frontend on Cloudflare Pages (Free Tier)
1. In Cloudflare Dashboard: **Workers & Pages → Create → Pages → Connect to Git**.
2. Build settings:
   - **Root directory:** `frontend`
   - **Build command:** `npm run build`
   - **Build output directory:** `dist`
3. Add Environment Variable (Production & Preview):
   - `VITE_API_BASE` = `https://<your-render-service>.onrender.com` *(no trailing slash)*
4. [frontend/public/_redirects](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/frontend/public/_redirects) (`/* /index.html 200`) handles SPA routing for `/roast` and `/room/:roomId`.

---

## 5. Local Development (Unchanged)
When `DATABASE_URL` and `HF_TOKEN` are unset in `backend/.env`, the backend continues using local **SQLite (`backend/data/reporoast.db`) + ChromaDB (`backend/data/chroma`) + local `BAAI/bge-small-en-v1.5`** automatically.
