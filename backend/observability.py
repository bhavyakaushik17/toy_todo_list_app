"""
Observability: OpenTelemetry tracing for the Todo API.
When OTEL_TRACES_EXPORTER is set (e.g. 'console' or 'otlp'), instruments FastAPI,
registers the OpenAI Agents SDK OpenTelemetry processor (agent/generation/function/guardrail spans),
and provides a tracer for custom spans (agent.run, RAG). End-to-end: HTTP → agent.run → SDK spans.
"""

import os
import logging

logger = logging.getLogger("todo_app")

_tracer = None
_instrumented = False


def get_tracer():
    """Return the OTel tracer for custom spans, or None if tracing is disabled."""
    return _tracer


def _build_span_processor():
    exporter_type = (os.environ.get("OTEL_TRACES_EXPORTER") or "").strip().lower()
    if not exporter_type:
        return None

    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor, BatchSpanProcessor

    if exporter_type == "console":
        from opentelemetry.sdk.trace.export import ConsoleSpanExporter
        return SimpleSpanProcessor(ConsoleSpanExporter())
    if exporter_type == "otlp":
        try:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
            endpoint = (os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or "http://localhost:4317").strip()
            insecure = os.environ.get("OTEL_EXPORTER_OTLP_INSECURE", "false").lower() == "true"

            # Google Cloud Trace (Telemetry API): use ADC for auth
            if "telemetry.googleapis.com" in endpoint:
                try:
                    import google.auth
                    import google.auth.transport.grpc
                    import google.auth.transport.requests
                    import grpc
                    credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
                    request = google.auth.transport.requests.Request()
                    auth_plugin = google.auth.transport.grpc.AuthMetadataPlugin(credentials, request)
                    channel_creds = grpc.composite_channel_credentials(
                        grpc.ssl_channel_credentials(),
                        grpc.metadata_call_credentials(auth_plugin),
                    )
                    # gRPC endpoint: host:port without scheme
                    grpc_endpoint = "telemetry.googleapis.com:443"
                    return BatchSpanProcessor(
                        OTLPSpanExporter(endpoint=grpc_endpoint, credentials=channel_creds)
                    )
                except Exception as gcp_err:
                    logger.warning("Google Cloud Trace exporter failed (use ADC): %s", gcp_err)
                    return None

            return BatchSpanProcessor(
                OTLPSpanExporter(endpoint=endpoint, insecure=insecure)
            )
        except Exception as e:
            logger.warning("OTLP exporter not available: %s", e)
            return None
    return None


def _setup_agents_sdk_otel_processor():
    """
    Register the OpenAI Agents SDK OpenTelemetry processor so agent runs produce
    OTel spans (agent, generation, function, guardrail) in the same backend.
    Uses add_trace_processor so OpenAI's default (Traces dashboard) remains enabled.
    """
    try:
        from agents import add_trace_processor
        from openai_agents_opentelemetry import OpenTelemetryTracingProcessor, ProcessorConfig

        capture = os.environ.get("OTEL_AGENTS_CAPTURE_CONTENT", "true").lower() in ("true", "1", "yes")
        config = ProcessorConfig(
            capture_prompts=capture,
            capture_completions=capture,
            capture_tool_inputs=capture,
            capture_tool_outputs=capture,
        )
        processor = OpenTelemetryTracingProcessor(config=config)
        add_trace_processor(processor)
        logger.info("OpenAI Agents SDK tracing bridged to OpenTelemetry")
    except Exception as e:
        logger.warning("Agents SDK OpenTelemetry processor not registered: %s", e)


def setup_tracing(app):
    """
    Configure OpenTelemetry tracing and instrument the FastAPI app.
    - FastAPI: one span per HTTP request.
    - OpenAI Agents SDK: agent, generation, function, guardrail spans (via openai-agents-opentelemetry).
    - Custom: agent.run, rag.retrieve, rag.extract_action_items.
    Call once at startup. If OTEL_TRACES_EXPORTER is not set, does nothing.
    """
    global _tracer, _instrumented
    if _instrumented:
        return

    exporter_type = (os.environ.get("OTEL_TRACES_EXPORTER") or "").strip().lower()
    if not exporter_type:
        return

    try:
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        attrs = {"service.name": os.environ.get("OTEL_SERVICE_NAME", "toy-app-backend")}
        # Merge OTEL_RESOURCE_ATTRIBUTES (e.g. gcp.project_id=my-project for Cloud Trace)
        for part in (os.environ.get("OTEL_RESOURCE_ATTRIBUTES") or "").split(","):
            part = part.strip()
            if "=" in part:
                k, v = part.split("=", 1)
                attrs[k.strip()] = v.strip()
        if os.environ.get("GOOGLE_CLOUD_PROJECT") and "gcp.project_id" not in attrs:
            attrs["gcp.project_id"] = os.environ.get("GOOGLE_CLOUD_PROJECT")
        resource = Resource.create(attrs)
        provider = TracerProvider(resource=resource)
        processor = _build_span_processor()
        if processor is None:
            return
        provider.add_span_processor(processor)
        trace.set_tracer_provider(provider)
        _tracer = trace.get_tracer(
            "toy-app-backend",
            "0.1.0",
        )
        FastAPIInstrumentor.instrument_app(app)
        _setup_agents_sdk_otel_processor()
        _instrumented = True
        logger.info("Tracing enabled (exporter=%s, agents SDK→OTel)", exporter_type)
    except Exception as e:
        logger.warning("Tracing setup failed: %s", e)
