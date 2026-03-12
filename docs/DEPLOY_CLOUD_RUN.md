# Step-by-step: Deploy Toy App with Google Cloud Run

This guide walks through deploying the Todo App **backend** (and optionally the **frontend**) to **Google Cloud Run**. Cloud Run runs your container and scales to zero when idle.

---

## What you’ll have at the end

- **Backend API** running on a Cloud Run URL (e.g. `https://toy-app-backend-xxxxx.run.app`).
- **Secrets** (OpenAI, Pinecone, etc.) stored in Secret Manager and passed to the service.
- **Optional:** Frontend served from the same service or from Firebase Hosting / Cloud Storage.

**Important:** The app currently uses **SQLite** for todos and agent sessions. On Cloud Run the filesystem is **ephemeral**—data is lost when the instance is replaced. For a production-like setup, **Step 8** adds **Cloud SQL (PostgreSQL)**. You can do Steps 1–7 first with SQLite for a quick demo (data resets on new revisions).

---

## Prerequisites

- **Google Cloud account** and a **project** (or create one).
- **gcloud** CLI installed ([install guide](https://cloud.google.com/sdk/docs/install)).
- **Docker** installed (to build the image locally), or you can use **Cloud Build** (no local Docker needed).

---

## Step 1: Set up the project and enable APIs

```bash
# Login and pick project
gcloud auth login
gcloud config set project YOUR_PROJECT_ID

# Enable required APIs
gcloud services enable run.googleapis.com
gcloud services enable artifactregistry.googleapis.com
gcloud services enable secretmanager.googleapis.com

# For Cloud Trace (observability) — enable Telemetry + Trace APIs
gcloud services enable telemetry.googleapis.com cloudtrace.googleapis.com

# Optional: for Cloud SQL in Step 8
# gcloud services enable sqladmin.googleapis.com
```

---

## Step 2: Create the backend Dockerfile

In the repo, add a Dockerfile so the backend can run in a container.

**File: `backend/Dockerfile`**

- Base image: `python:3.13-slim`.
- Copy `pyproject.toml` and app code.
- Run `pip install .` (or equivalent) to install dependencies.
- Expose port **8080** (Cloud Run expects 8080 by default).
- **CMD:** `uvicorn main:app --host 0.0.0.0 --port 8080`.

Add a **`.dockerignore`** in `backend/` to exclude `.venv`, `__pycache__`, `*.db`, `.env`, and `evals/` so the image stays small.

---

## Step 3: Build the container image

**Option A — Local Docker**

```bash
cd backend
docker build -t gcr.io/YOUR_PROJECT_ID/toy-app-backend:latest .
docker push gcr.io/YOUR_PROJECT_ID/toy-app-backend:latest
```

**Option B — Cloud Build (no local Docker)**

```bash
gcloud builds submit --tag gcr.io/YOUR_PROJECT_ID/toy-app-backend:latest ./backend
```

Replace `YOUR_PROJECT_ID` with your GCP project ID.

---

## Step 4: Create secrets in Secret Manager

Store API keys and other secrets so Cloud Run can inject them at runtime.

```bash
# OpenAI (required for agent and RAG)
echo -n "sk-your-openai-key" | gcloud secrets create openai-api-key --data-file=- 2>/dev/null || \
  echo -n "sk-your-openai-key" | gcloud secrets versions add openai-api-key --data-file=-

# Pinecone (required for RAG)
echo -n "your-pinecone-key" | gcloud secrets create pinecone-api-key --data-file=- 2>/dev/null || \
  echo -n "your-pinecone-key" | gcloud secrets versions add pinecone-api-key --data-file=-
```

If the secret already exists, use the second part of the command (add a new version). Repeat for any other secrets (e.g. a **database URL** when you add Cloud SQL in Step 8).

Grant Cloud Run’s service account access to read secrets and write traces (use the default compute SA or a custom one):

```bash
export PROJECT_ID=$(gcloud config get-value project)
export PROJECT_NUMBER=$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')

# Secrets (OpenAI, Pinecone)
gcloud secrets add-iam-policy-binding openai-api-key \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor"

gcloud secrets add-iam-policy-binding pinecone-api-key \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor"

# Cloud Trace (so the backend can send traces to Trace Explorer)
gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role="roles/telemetry.tracesWriter"
```

---

## Step 5: Deploy the backend to Cloud Run

Deploy the image as a **fully managed** Cloud Run service with **all env vars** (CORS, telemetry, Pinecone, etc.) in one command. Replace placeholders and run:

```bash
# Replace: YOUR_PROJECT_ID, YOUR_FRONTEND_ORIGIN (e.g. https://toy-app-xxxxx.web.app)
# For multiple CORS origins, separate with ^^ (e.g. https://a.web.app^^,https://a.firebaseapp.com)
export PROJECT_ID=YOUR_PROJECT_ID
export CORS_ORIGINS="https://YOUR_FRONTEND_ORIGIN"   # or "https://a.web.app^^,https://a.firebaseapp.com"

gcloud run deploy toy-app-backend \
  --image gcr.io/${PROJECT_ID}/toy-app-backend:latest \
  --region us-central1 \
  --platform managed \
  --allow-unauthenticated \
  --port 8080 \
  --set-secrets="OPENAI_API_KEY=openai-api-key:latest,PINECONE_API_KEY=pinecone-api-key:latest" \
  --set-env-vars="LOG_LEVEL=INFO,PINECONE_INDEX_NAME=toy-app-rag,PINECONE_NAMESPACE=emails,CORS_ORIGINS=${CORS_ORIGINS},OTEL_SERVICE_NAME=toy-app-backend,OTEL_TRACES_EXPORTER=otlp,OTEL_EXPORTER_OTLP_ENDPOINT=https://telemetry.googleapis.com,OTEL_RESOURCE_ATTRIBUTES=gcp.project_id=${PROJECT_ID}" \
  --memory 512Mi \
  --cpu 1 \
  --min-instances 0 \
  --max-instances 2
```

**Env vars set (full set):**

| Variable | Purpose |
|----------|--------|
| `LOG_LEVEL` | App log level (e.g. `INFO`) |
| `PINECONE_INDEX_NAME` | RAG index name |
| `PINECONE_NAMESPACE` | RAG namespace |
| `CORS_ORIGINS` | Frontend origin(s) the backend allows (comma-separated; use `^^` in the shell if needed) |
| `OTEL_SERVICE_NAME` | Service name in traces (`toy-app-backend`) |
| `OTEL_TRACES_EXPORTER` | `otlp` to send traces to Cloud Trace |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `https://telemetry.googleapis.com` for Cloud Trace |
| `OTEL_RESOURCE_ATTRIBUTES` | `gcp.project_id=YOUR_PROJECT_ID` so traces appear in your project |

- **`--allow-unauthenticated`** makes the service publicly reachable (for development/demo). For production, use IAM or a load balancer with auth.
- **`--set-secrets`** maps Secret Manager secrets to env vars.
- **`--min-instances 0`** allows scale-to-zero; set to 1 if you want to avoid cold starts.

After deployment, note the **service URL** (e.g. `https://toy-app-backend-xxxxx-uc.a.run.app`). Test:

```bash
curl https://YOUR_SERVICE_URL/health
```

**View traces:** [Trace Explorer](https://console.cloud.google.com/traces/explorer) → select your project → filter by service `toy-app-backend`. Traces appear within 1–2 minutes of traffic.

---

## Step 6: Configure CORS for your frontend

If the frontend is served from a **different origin** (e.g. Firebase Hosting), the backend must allow that origin in CORS. **If you used the full deploy command in Step 5** with `CORS_ORIGINS` set, you’re already done. **If you see `OPTIONS 400` or "blocked by CORS"**, add or update `CORS_ORIGINS`:

```bash
# Single origin
gcloud run services update toy-app-backend --region us-central1 \
  --update-env-vars="CORS_ORIGINS=https://YOUR_FRONTEND_ORIGIN"

# Multiple origins (escape comma with ^^ so gcloud keeps one value)
gcloud run services update toy-app-backend --region us-central1 \
  --update-env-vars='CORS_ORIGINS=https://yoursite.web.app^^,https://yoursite.firebaseapp.com'
```

`--update-env-vars` only adds/updates `CORS_ORIGINS`; other env vars are unchanged.

---

## Step 7: Frontend — point to the Cloud Run API

The frontend now uses **`VITE_API_URL`**: when set, all API calls go to that URL (your Cloud Run backend); when unset, it uses the Vite proxy (`/api` → local backend on port 8000).

### Use the frontend locally with Cloud Run

1. In the **frontend** folder, create a file **`.env`** (or `.env.local`) with your Cloud Run URL:

   ```bash
   cd frontend
   echo "VITE_API_URL=https://YOUR_CLOUD_RUN_URL" > .env
   ```

   Replace `YOUR_CLOUD_RUN_URL` with your service URL (e.g. `https://toy-app-backend-xxxxx-uc.a.run.app`). No trailing slash.

2. Start the dev server:

   ```bash
   npm run dev
   ```

   The app will call your Cloud Run backend. CORS already allows localhost (Step 6).

### Use the frontend with the local backend (default)

- Do **not** set `VITE_API_URL` (or delete `.env`). The app will use `/api`, and Vite will proxy to `http://127.0.0.1:8000`.

### Production (optional)

---

## Step 7b: Host the frontend on Google Cloud (Firebase Hosting)

To run the full app in the cloud (frontend + backend), host the built frontend on **Firebase Hosting**. The frontend will call your existing Cloud Run backend.

### 1. Enable Firebase and create a Hosting site

1. Open **[Firebase Console](https://console.firebase.google.com/)** and select (or add) your GCP project.
2. If prompted, enable Firebase for the project.
3. Go to **Build** → **Hosting** and click **Get started**. Create a site (e.g. use the default or pick a subdomain like `toy-app`). Note the **Hosting URL** (e.g. `https://toy-app-xxxxx.web.app`).

### 2. Install Firebase CLI and login

```bash
npm install -g firebase-tools
firebase login
```

### 3. Initialize Hosting in the frontend folder

```bash
cd frontend
firebase init hosting
```

- **What do you want to use as your public directory?** → `dist`
- **Configure as a single-page app?** → **Yes**
- **Set up automatic builds with GitHub?** → **No** (unless you want it)
- **Overwrite index.html?** → **No**

This creates `firebase.json` and `.firebaserc` in the frontend folder.

### 4. Build the frontend with your Cloud Run backend URL

Set the API URL to your Cloud Run service so the built app calls the right backend:

```bash
# Replace with your actual Cloud Run URL (no trailing slash)
export VITE_API_URL=https://toy-app-backend-xxxxx-uc.a.run.app
npm run build
```

Or on one line:

```bash
VITE_API_URL=https://YOUR_CLOUD_RUN_URL npm run build
```

### 5. Deploy to Firebase Hosting

```bash
firebase deploy
```

After deployment, your frontend is live at the Hosting URL (e.g. `https://toy-app-xxxxx.web.app`).

### 6. Allow the frontend origin in CORS (Cloud Run backend)

So the browser can call the backend from your Firebase URL, add that origin to the backend:

```bash
gcloud run services update toy-app-backend \
  --region us-central1 \
  --update-env-vars='CORS_ORIGINS=https://toy-app-xxxxx.web.app^^,https://toy-app-xxxxx.firebaseapp.com'
```

Use your real Firebase Hosting URL. For **one origin** (no comma), use:
```bash
--update-env-vars='CORS_ORIGINS=https://toy-app-1cbdc.web.app'
```
For two origins (e.g. .web.app and .firebaseapp.com), escape the comma with `^^`:
```bash
--update-env-vars='CORS_ORIGINS=https://yoursite.web.app^^,https://yoursite.firebaseapp.com'
```
`--update-env-vars` adds or updates only `CORS_ORIGINS` and leaves your other env vars unchanged.

### 7. Test

Open the Firebase Hosting URL in your browser. The app should load and talk to the Cloud Run backend. If you see CORS errors, double-check Step 6.

---

### Alternative: Serve frontend from the same Cloud Run service

You can serve the React build from the **same** Cloud Run service (one URL for API + frontend). That requires building the frontend in the Docker image, adding static file serving in FastAPI for `dist/`, and a catch-all route for the SPA. Firebase Hosting (above) is usually simpler.

---

## Step 8 (Optional): Persistent database with Cloud SQL

SQLite on Cloud Run is **ephemeral**. For persistent todos and (optionally) agent sessions:

1. **Create a Cloud SQL instance** (PostgreSQL).
2. **Create a database and user**; note the connection name and build a `DATABASE_URL`.
3. **Connect from Cloud Run** using the **Cloud SQL connector** (add the connector to your Dockerfile and set `INSTANCE_CONNECTION_NAME`) or **Private IP** (VPC connector).
4. **App code:** Add support for **`DATABASE_URL`** (e.g. in `database.py`): if set, use PostgreSQL (e.g. with `psycopg2`); otherwise keep SQLite. Add **`GET /ready`** that checks DB connectivity for Cloud Run health.
5. **Store `DATABASE_URL`** in Secret Manager (e.g. secret `database-url`) and add it to the Cloud Run service:

   ```bash
   gcloud run services update toy-app-backend --region us-central1 \
     --set-secrets="DATABASE_URL=database-url:latest"
   ```

6. **Redeploy** the backend with the new image and env.

Detailed Cloud SQL + Cloud Run steps: [Connect Cloud Run to Cloud SQL](https://cloud.google.com/run/docs/connecting-cloud-sql).

---

## Step 9: Observability

- **Logs:** Cloud Run sends stdout/stderr to **Cloud Logging**. View in the GCP Console under **Logging → Logs Explorer** (filter by resource type “Cloud Run Revision”).
- **Metrics:** In **Cloud Console → Cloud Run → your service**, use the **Metrics** tab for request count, latency, and errors.
- **Alerts:** In **Monitoring → Alerting**, create policies (e.g. error rate &gt; 5%, latency p99 &gt; 5s).
- **Traces:** If you used the **full deploy command** in Step 5 (with `OTEL_*` env vars) and granted `roles/telemetry.tracesWriter` in Step 4, traces are already enabled. View them in [Trace Explorer](https://console.cloud.google.com/traces/explorer) (filter by service `toy-app-backend`). For more detail, see [Observability](OBSERVABILITY.md#4b-cloud-run-traces-to-google-cloud-trace).

---

## Ongoing operations

### Updating and redeploying the backend

After you change backend code (or env/secrets), rebuild the image and deploy a new revision. Use the **full env vars** so CORS, telemetry, and other settings are preserved.

**With Cloud Build (no local Docker):**

```bash
# From repo root — set your project and CORS origin(s) first
export PROJECT_ID=YOUR_PROJECT_ID
export CORS_ORIGINS="https://YOUR_FRONTEND_ORIGIN"   # or "https://a.web.app^^,https://a.firebaseapp.com"

gcloud builds submit --tag gcr.io/${PROJECT_ID}/toy-app-backend:latest ./backend

gcloud run deploy toy-app-backend \
  --image gcr.io/${PROJECT_ID}/toy-app-backend:latest \
  --region us-central1 \
  --platform managed \
  --allow-unauthenticated \
  --port 8080 \
  --set-secrets="OPENAI_API_KEY=openai-api-key:latest,PINECONE_API_KEY=pinecone-api-key:latest" \
  --set-env-vars="LOG_LEVEL=INFO,PINECONE_INDEX_NAME=toy-app-rag,PINECONE_NAMESPACE=emails,CORS_ORIGINS=${CORS_ORIGINS},OTEL_SERVICE_NAME=toy-app-backend,OTEL_TRACES_EXPORTER=otlp,OTEL_EXPORTER_OTLP_ENDPOINT=https://telemetry.googleapis.com,OTEL_RESOURCE_ATTRIBUTES=gcp.project_id=${PROJECT_ID}" \
  --memory 512Mi \
  --cpu 1 \
  --min-instances 0 \
  --max-instances 10
```

Replace `YOUR_PROJECT_ID` and `YOUR_FRONTEND_ORIGIN` with your values. To change only one env var (e.g. CORS) without touching the rest, use `--update-env-vars` instead of `--set-env-vars` (see "Updating CORS origins" below).

**With local Docker:** Run `docker build` and `docker push` from `backend/`, then run the same `gcloud run deploy` command above.

---

### Turning the backend off (revoke public access)

To stop unauthenticated callers from reaching the backend (e.g. while you take a break), remove the IAM binding that allows `allUsers` to invoke the service:

```bash
gcloud run services remove-iam-policy-binding toy-app-backend \
  --region=us-central1 \
  --member="allUsers" \
  --role="roles/run.invoker"
```

After this, the service URL returns **403** for requests without credentials. Your frontend (and anyone else) will get 403 until you turn it back on.

---

### Turning the backend on again (allow public access)

To allow unauthenticated access again:

```bash
gcloud run services add-iam-policy-binding toy-app-backend \
  --region=us-central1 \
  --member="allUsers" \
  --role="roles/run.invoker"
```

No redeploy needed; the service is immediately publicly reachable again.

---

### Updating CORS origins (backend env var)

To add or change the frontend origins the backend allows (e.g. a new Firebase URL or domain), update the `CORS_ORIGINS` env var. **One origin** (no comma):

```bash
gcloud run services update toy-app-backend \
  --region us-central1 \
  --update-env-vars='CORS_ORIGINS=https://toy-app-1cbdc.web.app'
```

**Multiple origins:** separate with a comma and escape the comma with `^^` so gcloud treats it as one value:

```bash
gcloud run services update toy-app-backend \
  --region us-central1 \
  --update-env-vars='CORS_ORIGINS=https://yoursite.web.app^^,https://yoursite.firebaseapp.com'
```

`--update-env-vars` only adds or updates `CORS_ORIGINS`; other env vars are unchanged. A new revision is deployed automatically.

---

### Updating and redeploying the frontend (Firebase Hosting)

After you change frontend code or the API URL:

1. **From the frontend folder**, build with your Cloud Run URL (no trailing slash):

   ```bash
   cd frontend
   rm -rf dist
   VITE_API_URL=https://YOUR_CLOUD_RUN_URL npm run build
   ```

2. **Deploy to Firebase Hosting:**

   ```bash
   firebase deploy
   ```

If you add a new frontend URL (e.g. a custom domain), add it to the backend's **CORS_ORIGINS** (see "Updating CORS origins" above).

---

### Pausing the frontend (show "Paused" page)

To show a simple "Paused" message instead of the app (e.g. while you're away), deploy a single static page. From the **frontend** folder:

```bash
cd frontend
rm -rf dist
mkdir dist
cp paused.html dist/index.html
firebase deploy
```

Visitors will see "Paused – Back soon." at your Hosting URL. The file `frontend/paused.html` is in the repo for this.

---

### Resuming the frontend (show the Todo app again)

To serve the real app again, rebuild and deploy:

```bash
cd frontend
rm -rf dist
VITE_API_URL=https://YOUR_CLOUD_RUN_URL npm run build
firebase deploy
```

Replace `YOUR_CLOUD_RUN_URL` with your Cloud Run backend URL. The Hosting URL will serve the Todo app again.

---

## Checklist summary

| Step | Action |
|------|--------|
| 1 | Set project; enable Cloud Run, Container Registry, Secret Manager APIs |
| 2 | Add `backend/Dockerfile` and `backend/.dockerignore` (port 8080) |
| 3 | Build and push image to GCR (Docker or `gcloud builds submit`) |
| 4 | Create secrets (OpenAI, Pinecone) in Secret Manager; grant Cloud Run SA access |
| 5 | Deploy with `gcloud run deploy`; set secrets and env vars; test `/health` |
| 6 | Set CORS (env or code) for your frontend origin |
| 7 | Point frontend to Cloud Run URL; optionally serve frontend from same service or Firebase/Storage |
| 8 | (Optional) Add Cloud SQL, `DATABASE_URL`, and `/ready` for persistence |
| 9 | Use Cloud Logging, Cloud Run metrics, Trace Explorer, and optional Alerting |

For **updating backend/frontend**, **turning the backend on/off**, **CORS**, and **pausing/resuming the frontend**, see **Ongoing operations** above.

---

## Troubleshooting

- **502 / timeout:** Increase **memory** and **CPU** or **request timeout** (`--timeout`). Agent and RAG can be slow.
- **Secrets not found:** Ensure the Cloud Run service account has `roles/secretmanager.secretAccessor` on each secret.
- **CORS errors:** Add the frontend origin to CORS (Step 6).
- **Data lost:** With SQLite, data is lost on new revisions or when the instance is recycled; use Step 8 (Cloud SQL) for persistence.
