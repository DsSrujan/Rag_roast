# RepoRoast Free-Tier Deployment Guide (Supabase + Render + Cloudflare Pages)

This setup runs RepoRoast at **$0/month** while staying safely within Render's 512 MB RAM limit:
- **Database & Vector Store:** Supabase Postgres + `pgvector` (Free Tier)
- **Backend API & WebSockets:** Render Web Service (Free Tier, `requirements-render.txt` — no PyTorch/ChromaDB)
- **Embeddings:** Hugging Face Router Inference API (`BAAI/bge-small-en-v1.5` via free `HF_TOKEN`)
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

## 2. Hugging Face Token (Remote Embeddings)
1. Go to [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens) and create a free **Read** (or **Inference**) token (`hf_...`).
2. When `HF_TOKEN` is set, [vector_store.py](file:///c:/Users/sruja/OneDrive/Desktop/rag_roast/backend/app/vector_store.py) embeds chunks via `https://router.huggingface.co/hf-inference/models/BAAI/bge-small-en-v1.5/pipeline/feature-extraction`, keeping backend RAM around ~100 MB.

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
   - `HF_TOKEN` = `hf_...`
   - `GROQ_API_KEY` = `gsk_...`
   - `GROQ_MODEL` = `openai/gpt-oss-120b`
   - `FRONTEND_ORIGINS` = `https://<your-project>.pages.dev`
   - `FRONTEND_ORIGIN_REGEX` = `https://.*\.pages\.dev`
4. Verify `https://<your-render-service>.onrender.com/api/health` returns:
   - `"database": {"ok": true, "engine": "supabase-postgres", ...}`
   - `"embeddings": "huggingface-api"`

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
