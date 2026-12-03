"""Traces da aplicação, exportados por OTLP/HTTP."""

from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.trace import SpanKind, StatusCode
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from . import config


def setup() -> None:
    resource = Resource.create({"service.name": config.OTEL_SERVICE_NAME,
                                "deployment.environment.name": config.APP_ENV})
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=f"{config.OTEL_EXPORTER_OTLP_ENDPOINT}/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter, schedule_delay_millis=1000))
    trace.set_tracer_provider(provider)


tracer = trace.get_tracer("assistant")


@contextmanager
def stage(name: str, kind=SpanKind.INTERNAL):
    # Exceções automáticas podem levar mensagens/dados de entrada ao trace.
    # Mantém atribuição de erro sem capturar mensagem ou stack trace.
    with tracer.start_as_current_span(name, kind=kind, record_exception=False,
                                      set_status_on_exception=False) as span:
        try:
            yield span
        except Exception as exc:
            span.set_attribute("error.type", type(exc).__name__)
            span.set_status(StatusCode.ERROR)
            raise


def capture(span, key: str, content: str) -> None:
    """APP_ENV é a única chave de captura. Redação de PII acontece no Collector."""
    if config.APP_ENV == "development":
        span.set_attribute(key, content)
