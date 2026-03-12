# Observability and Tracing

This document describes how to add **observability** (logs, metrics, traces) to the Todo App, with a focus on **distributed tracing** and **spans** so you can see request flow across HTTP, agent, and RAG.

---

## 1. Overview

| Concern | What we use | Purpose |
|--------|-------------|---------|
| **Traces / Spans** | OpenTelemetry (OTel) | See request flow: HTTP → agent → tools, RAG retrieval, DB |
| **Logs** | Python `logging` + (optional) struct logs | Already in place; can correlate with trace IDs |
| **Metrics** | Optional OTel metrics or Cloud Run metrics | Request count, latency, error rate |

The implementation gives you **end-to-end tracing** and **OpenAI Agents SDK tracing** in one place:

- **OpenTelemetry** for the whole request: HTTP (FastAPI), custom spans (`agent.run`, `rag.retrieve`, `rag.extract_action_items`), and **SDK spans** (agent, generation, function, guardrail) via [openai-agents-opentelemetry](https://pypi.org/project/openai-agents-opentelemetry/).
- Every HTTP request gets an automatic **span**; agent runs get our `agent.run` span plus the SDK’s **agent / generation / function / guardrail** spans in the same OTel backend.
- **OpenAI Traces dashboard** still receives SDK traces by default (we use `add_trace_processor`, not `set_trace_processors`), so you can use both the OpenAI UI and your OTLP backend (Jaeger, Tempo, Cloud Trace, console).

---

## 2. End-to-end trace + SDK capability

You get **one trace** in your OTLP backend that includes:

| Layer | Spans |
|-------|--------|
| **HTTP** | `GET` / `POST` (path, status) from FastAPI instrumentation |
| **App** | `agent.run`, `rag.retrieve`, `rag.extract_action_items` (custom) |
| **SDK (agent)** | `agent: {name}`, `chat {model}` (generation), `execute_tool {name}`, `guardrail: {name}` (from openai-agents-opentelemetry) |

The **OpenAI Agents SDK** still sends its own traces to the [OpenAI Traces dashboard](https://platform.openai.com/traces) by default. We **add** an OpenTelemetry processor so the same agent run also produces OTel spans (following [OTel GenAI semantic conventions](https://opentelemetry.io/docs/specs/semconv/gen-ai/)) in your backend. So you get:

- **End-to-end**: HTTP → agent → tools / RAG in one trace.
- **SDK capability**: agent name, LLM generations, tool calls (names/args/results), guardrails, in the same trace or view.

---

## 3. Backend Implementation

### 3.1 Dependencies

The backend adds these optional dependencies (see `backend/pyproject.toml`):

- `opentelemetry-sdk` – tracer provider, span processor
- `opentelemetry-instrumentation-fastapi` – auto HTTP spans for FastAPI
- `opentelemetry-exporter-otlp-proto-grpc` – send spans to an OTLP collector (Jaeger, Tempo, Cloud Trace)
- `openai-agents-opentelemetry` – bridges OpenAI Agents SDK traces (agent, generation, function, guardrail) to OpenTelemetry

Console export (for local dev) is included in the SDK.

### 3.2 Tracing Module (`backend/observability.py`)

A single module sets up tracing:

1. **TracerProvider** with a service name (e.g. `toy-app-backend`).
2. **Span processor**: either `SimpleSpanProcessor(ConsoleSpanExporter())` for dev or `BatchSpanProcessor(OTLPExporter(...))` for production.
3. **FastAPIInstrumentor.instrument_app(app)** – creates a span per HTTP request with method, path, status code.
4. **Helper** `get_tracer()` for custom spans (e.g. `agent.run`, `rag.retrieve`).
5. **OpenAI Agents SDK**: `add_trace_processor(OpenTelemetryTracingProcessor(...))` so agent runs emit OTel spans (agent, generation, function, guardrail) to the same backend; OpenAI’s default (Traces dashboard) stays enabled.

Environment variables:

| Variable | Purpose |
|----------|--------|
| `OTEL_SERVICE_NAME` | Service name in traces (default: `toy-app-backend`) |
| `OTEL_TRACES_EXPORTER` | `console` for stdout, `otlp` for OTLP (needs endpoint) |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OTLP gRPC endpoint (e.g. `http://localhost:4317`) |
| `OTEL_EXPORTER_OTLP_INSECURE` | Set to `true` for HTTP/no TLS to local collector |
| `OTEL_AGENTS_CAPTURE_CONTENT` | `true` (default) to capture prompts, completions, tool inputs/outputs on SDK spans; set to `false` to reduce attribute size / privacy |

When `OTEL_TRACES_EXPORTER` is unset or empty, tracing is **disabled** so the app runs as before. To disable only the **OpenAI Traces dashboard** and send SDK traces only to OTel, set `OPENAI_AGENTS_DISABLE_TRACING=1` and use `set_trace_processors([...])` in code (see [openai-agents-opentelemetry](https://pypi.org/project/openai-agents-opentelemetry/) “Using OpenTelemetry Only”).

### 3.3 Where Spans Are Created

| Location | Span name / role |
|----------|-------------------|
| Every request | Auto: `HTTP {method}` (e.g. `GET`, `POST`) from FastAPI instrumentation |
| `POST /agent/chat` | Custom: `agent.run` with attributes `session_id`, `message_length` |
| `run_todo_agent` (agent.py) | Optional: child span for agent execution |
| RAG: `retrieve()` | Custom: `rag.retrieve` with `query`, `top_k` |
| RAG: `extract_action_items_from_chunks()` | Custom: `rag.extract_action_items` with `chunk_count` |
| `POST /rag/action-items` | Nested: `rag.retrieve` + `rag.extract_action_items` under the HTTP span |
| **SDK (when OTel enabled)** | `agent: Todo Assistant`, `chat {model}`, `execute_tool list_todos` (etc.), `guardrail: topic_check` (from openai-agents-opentelemetry) |

This gives you one trace per request: HTTP → agent.run → SDK agent/generation/function/guardrail spans (and optionally RAG spans).

### 3.4 Log–Trace Correlation (optional)

To correlate logs with traces, add the **trace ID** (and span ID) to your log formatter when a span is active. Example:

```python
from opentelemetry import trace
span = trace.get_current_span()
if span.is_recording():
    trace_id = span.get_span_context().trace_id
    # Add to log record: e.g. "trace_id=%(trace_id)s"
```

You can set a custom logging filter or formatter that reads `trace.get_current_span()` and appends trace/span IDs to each log line. Then in your log aggregator (e.g. Cloud Logging), you can jump from a log line to the corresponding trace.

---

## 4. Setup: Local UI and Cloud Run

Step-by-step to run **both** a local trace UI (Jaeger) and send traces from **Cloud Run** to Google Cloud Trace.

### 4.A Local UI (Jaeger)

1. **Start Jaeger** (Docker):

   ```bash
   docker run -d --name jaeger \
     -p 16686:16686 \
     -p 4317:4317 \
     jaegertracing/all-in-one:latest
   ```

2. **Run the backend** with OTLP pointing at Jaeger:

   ```bash
   cd backend
   export OTEL_SERVICE_NAME=toy-app-backend
   export OTEL_TRACES_EXPORTER=otlp
   export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317
   export OTEL_EXPORTER_OTLP_INSECURE=true
   uv run uvicorn main:app --reload --port 8000
   ```

3. **Open the UI**: [http://localhost:16686](http://localhost:16686)  
   - **Service** → `toy-app-backend`  
   - Click **Find Traces**  
   - Trigger some requests (e.g. `GET /health`, `POST /agent/chat`), then refresh.

To stop Jaeger: `docker stop jaeger && docker rm jaeger`.

### 4.B Cloud Run (traces to Google Cloud Trace)

1. **Enable APIs and grant IAM** (one-time per project):

   ```bash
   gcloud services enable telemetry.googleapis.com cloudtrace.googleapis.com
   export PROJECT_ID=$(gcloud config get-value project)
   export PROJECT_NUMBER=$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')
   gcloud projects add-iam-policy-binding $PROJECT_ID \
     --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
     --role="roles/telemetry.tracesWriter"
   ```

2. **Deploy the backend** with tracing env vars (add to your existing `gcloud run deploy`):

   ```bash
   gcloud run deploy toy-app-backend \
     --image gcr.io/YOUR_PROJECT_ID/toy-app-backend:latest \
     --region us-central1 \
     --platform managed \
     --set-env-vars="OTEL_SERVICE_NAME=toy-app-backend,OTEL_TRACES_EXPORTER=otlp,OTEL_EXPORTER_OTLP_ENDPOINT=https://telemetry.googleapis.com,OTEL_RESOURCE_ATTRIBUTES=gcp.project_id=YOUR_PROJECT_ID"
   ```

   Replace `YOUR_PROJECT_ID` with your GCP project ID. Cloud Run uses Application Default Credentials; the service account already has `roles/telemetry.tracesWriter` from step 1.

3. **View traces in the console**:  
   [Trace Explorer](https://console.cloud.google.com/traces/explorer) (or **Observability → Trace**). Filter by service `toy-app-backend`, time range, or latency. Traces appear within 1–2 minutes of traffic.

**Traces not visible?** See **§4.B.1 Troubleshooting** below.

**Using both:** Use the **same image** for local and Cloud Run. Locally, set `OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317` (and `OTEL_EXPORTER_OTLP_INSECURE=true`) so traces go to Jaeger. On Cloud Run, set `OTEL_EXPORTER_OTLP_ENDPOINT=https://telemetry.googleapis.com` and `OTEL_RESOURCE_ATTRIBUTES=gcp.project_id=...` so traces go to Cloud Trace. No code change—only environment variables.

#### 4.B.1 Troubleshooting: traces not visible in Cloud Trace

1. **Confirm project**  
   Open [Trace Explorer](https://console.cloud.google.com/traces/explorer) and ensure the project selector at the top is the **same project** where your Cloud Run service runs (e.g. `toyapp-489222`).

2. **Check env vars on Cloud Run**  
   In Cloud Console → **Cloud Run** → your service → **Edit & deploy new revision** → **Variables & secrets**. You must have:
   - `OTEL_SERVICE_NAME` = `toy-app-backend`
   - `OTEL_TRACES_EXPORTER` = `otlp`
   - `OTEL_EXPORTER_OTLP_ENDPOINT` = `https://telemetry.googleapis.com`
   - `OTEL_RESOURCE_ATTRIBUTES` = `gcp.project_id=YOUR_PROJECT_ID` (e.g. `gcp.project_id=toyapp-489222`)

   If any are missing, add them and deploy a new revision.

3. **Enable APIs and IAM** (in the same project as Cloud Run):
   ```bash
   gcloud config set project toyapp-489222   # or your project ID
   gcloud services enable telemetry.googleapis.com cloudtrace.googleapis.com
   export PROJECT_NUMBER=$(gcloud projects describe toyapp-489222 --format='value(projectNumber)')
   gcloud projects add-iam-policy-binding toyapp-489222 \
     --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
     --role="roles/telemetry.tracesWriter"
   ```

4. **Check Cloud Run logs**  
   Cloud Run → your service → **Logs**. After a request you should see a line like `Tracing enabled (exporter=otlp, agents SDK→OTel)`. If you see `Google Cloud Trace exporter failed` or `OTLP exporter not available`, fix the cause (e.g. missing IAM or API).

5. **Generate traffic and wait**  
   Call the backend (e.g. open the frontend and use the app, or `curl https://YOUR_SERVICE_URL/health`). Traces can take **1–2 minutes** to appear. In Trace Explorer, set the time range to **Last 1 hour** and ensure no service filter is hiding your spans.

---

## 5. Running with a Trace Backend (reference)

### 5.1 Local: Console (stdout)

```bash
cd backend
export OTEL_SERVICE_NAME=toy-app-backend
export OTEL_TRACES_EXPORTER=console
uv run uvicorn main:app --reload --port 8000
```

Each request will print span details to stdout (useful for development).

### 5.2 Local: Jaeger

1. Run Jaeger with OTLP (e.g. Docker):

   ```bash
   docker run -d --name jaeger \
     -p 16686:16686 \
     -p 4317:4317 \
     jaegertracing/all-in-one:latest
   ```

2. Run the backend with OTLP:

   ```bash
   export OTEL_SERVICE_NAME=toy-app-backend
   export OTEL_TRACES_EXPORTER=otlp
   export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317
   export OTEL_EXPORTER_OTLP_INSECURE=true
   uv run uvicorn main:app --port 8000
   ```

3. Open http://localhost:16686 and search for traces for service `toy-app-backend`.

### 5.3 Google Cloud Trace

1. Create a trace sink or use the default; ensure the Cloud Run (or GCE) service account has the **Cloud Trace Agent** role.
2. Set the OTLP endpoint to Cloud Trace’s OTLP endpoint (or run the **OpenTelemetry Collector** with the Google Cloud exporter and point the app to the collector).
3. Configure the backend:

   ```bash
   export OTEL_TRACES_EXPORTER=otlp
   export OTEL_EXPORTER_OTLP_ENDPOINT=https://cloudtrace.googleapis.com
   # Or your collector: export OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4317
   ```

See [Google Cloud Trace and OpenTelemetry](https://cloud.google.com/trace/docs/setup/otel) for exact endpoint and auth.

### 5.4 Grafana Tempo

Run Tempo (or Tempo in Grafana Cloud), expose an OTLP gRPC endpoint, and set:

```bash
export OTEL_TRACES_EXPORTER=otlp
export OTEL_EXPORTER_OTLP_ENDPOINT=<tempo-otlp-grpc-host>:4317
```

---

## 6. Visualize and search (local and cloud)

How to **view**, **search**, and **inspect** traces, spans, and logs on your machine and in the cloud.

### 6.1 Local machine

| Goal | Option | How to visualize / search |
|------|--------|----------------------------|
| **Quick dev** | Console | Set `OTEL_TRACES_EXPORTER=console`. Spans print to the terminal; scroll to see hierarchy and attributes. No search—just read stdout. |
| **Trace UI + search** | **Jaeger** | Run Jaeger (e.g. `docker run -d -p 16686:16686 -p 4317:4317 jaegertracing/all-in-one:latest`), point the app to `http://localhost:4317` with `OTEL_TRACES_EXPORTER=otlp`. Open **http://localhost:16686**. **Search**: by **Service** (`toy-app-backend`), **Operation** (e.g. `agent.run`, `POST /agent/chat`), **Tags** (e.g. `session_id`, `http.status_code`), **Min/Max duration**, **Time range**. Click a trace to see the full span tree and attributes. |
| **Logs + traces together** | **Grafana (local)** | Run [Grafana](https://grafana.com/docs/grafana/latest/setup-grafana/installation/docker/) + [Tempo](https://grafana.com/docs/tempo/latest/setup/tempo_with_grafana/) (or [Docker Compose example](https://github.com/grafana/tempo/tree/main/example/docker-compose)). Send OTLP to Tempo (e.g. `4317`). In Grafana: **Explore** → select Tempo data source → search by **Service name**, **Trace ID**, or **Search** (tags). You can add **Loki** for logs and jump from a log line to its trace (when trace ID is in logs). |
| **Agent-centric view** | **OpenAI Traces** | With SDK tracing enabled (default), open **[platform.openai.com/traces](https://platform.openai.com/traces)**. Search/filter by time, workflow, or trace. Best for LLM generations, tool calls, and guardrails. |

**Local search tips (Jaeger):**

- **Service**: `toy-app-backend`
- **Operation**: `POST /agent/chat`, `agent.run`, `rag.retrieve`, `execute_tool list_todos`, etc.
- **Tags**: `http.status_code=200`, `session_id=...`, `rag.query=...`
- **Duration**: e.g. Min duration 2s to find slow agent runs

### 6.2 Cloud

| Goal | Option | How to visualize / search |
|------|--------|----------------------------|
| **Google Cloud (Cloud Run)** | **Cloud Trace** | Send OTLP to [Cloud Trace](https://cloud.google.com/trace/docs/setup/otel) (via collector or direct). In **Google Cloud Console**: **Trace** (or **Observability → Trace**). **Search**: by **Service** (`toy-app-backend`), **Time range**, **Latency**, **Trace ID**. Click a trace for span list and details. Use **Logs** (Logging) and **Metrics** (Monitoring) in the same console; link from log entries to traces if you add trace IDs to logs. |
| **Google Cloud: logs** | **Cloud Logging** | Cloud Run sends stdout/stderr to **Logging**. **Logs Explorer**: filter by resource type `Cloud Run Revision`, service name, severity, or text. Add a **trace** field in your logs (see §3.4) to open the trace from a log line. |
| **Google Cloud: metrics** | **Cloud Monitoring** | **Monitoring → Metrics**: request count, latency, error rate for the Cloud Run service. Create **alerts** (e.g. error rate &gt; 5%). No extra app config if you use Cloud Run. |
| **Grafana Cloud** | **Grafana Cloud Traces** | Sign up at [grafana.com/products/cloud](https://grafana.com/products/cloud/). Get the OTLP endpoint and API key. Set `OTEL_EXPORTER_OTLP_ENDPOINT=<grafana-otlp-endpoint>`, auth as per Grafana docs. In **Grafana Cloud**: **Explore** or **Traces** app; search by **Service**, **Trace ID**, tags, duration. Use **Loki** for logs and **Prometheus** for metrics in the same UI. |
| **Other OTLP backends** | **Datadog, Honeycomb, etc.** | Point `OTEL_EXPORTER_OTLP_ENDPOINT` to the vendor’s OTLP endpoint (and set any required headers/API keys). Use that product’s trace search and dashboards. |

**Cloud Run (GCP) quick path:**

1. **Traces**: Deploy an [OpenTelemetry Collector](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/main/exporter/googlecloudtracesexporter) in the same project (or use a managed OTLP→Cloud Trace pipeline), point the backend’s OTLP to the collector, then open **Trace** in the console.
2. **Logs**: No code change—use **Logging → Logs Explorer** and filter by your Cloud Run service.
3. **Metrics**: Use **Cloud Run → Metrics** tab; optionally export OTel metrics to Cloud Monitoring for custom dashboards.

### 6.3 Summary table

| Where | Traces | Logs | Search / UI |
|-------|--------|------|-------------|
| **Local** | Console, Jaeger, Tempo | Terminal, Loki (optional) | Jaeger: service, operation, tags, duration. Grafana: Explore → Tempo/Loki. |
| **Cloud (GCP)** | Cloud Trace | Cloud Logging | Trace: service, latency, trace ID. Logs: resource, severity, text, trace link. |
| **Cloud (Grafana Cloud)** | Grafana Cloud Traces | Loki | Explore / Traces app: service, trace ID, tags. |
| **Agent-only** | OpenAI Traces | — | [platform.openai.com/traces](https://platform.openai.com/traces): workflow, time. |

---

## 7. Frontend (optional)

For **frontend** observability you can:

- Use **OpenTelemetry JS** with `@opentelemetry/instrumentation-fetch` (or axios) to create spans for API calls.
- Propagate **W3C Trace Context** headers (`traceparent`, `tracestate`) so backend and frontend share the same trace.

Then configure the backend to accept and use the incoming `traceparent` (FastAPI instrumentation typically does this when using the default W3C propagator). This gives end-to-end traces from browser → backend → agent/RAG.

---

## 8. Summary

- **End-to-end tracing**: OpenTelemetry gives one trace from HTTP → app → agent → RAG (and SDK spans).
- **OpenAI Agents SDK capability**: [openai-agents-opentelemetry](https://pypi.org/project/openai-agents-opentelemetry/) bridges agent/generation/function/guardrail spans into the same OTel backend; the OpenAI Traces dashboard still receives SDK traces by default.
- **Spans**: FastAPI (HTTP), custom (`agent.run`, `rag.retrieve`, `rag.extract_action_items`), and SDK (agent, chat, execute_tool, guardrail) in one place.
- **Export**: set `OTEL_TRACES_EXPORTER=console` for dev; use `otlp` and an endpoint for Jaeger, Tempo, or Cloud Trace.
- **Visualize and search**: see **§6** for local (console, Jaeger, Grafana+Tempo) and cloud (Google Cloud Trace/Logging, Grafana Cloud) UIs and how to search traces and logs.
- **Setup**: see **§4** for step-by-step **local UI (Jaeger)** and **Cloud Run → Cloud Trace**.
- **Logs**: optionally add trace IDs to log records for correlation.
