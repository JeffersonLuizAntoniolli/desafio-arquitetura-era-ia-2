import httpx
from opentelemetry.trace import SpanKind

from . import config, telemetry

_client = httpx.Client(
    base_url=config.PROVIDER_BASE_URL,
    headers={"Authorization": f"Bearer {config.PROVIDER_API_KEY}"},
    timeout=20.0,
)


def chat(messages: list[dict]) -> tuple[str, dict]:
    """Devolve o texto gerado e o objeto usage do provider."""
    with telemetry.stage("llm.chat", kind=SpanKind.CLIENT) as span:
        span.set_attribute("gen_ai.request.model", config.CHAT_MODEL)
        span.set_attribute("gen_ai.operation.name", "chat")
        for message in messages:
            telemetry.capture(span, f"app.prompt.{message['role']}", message["content"])
        response = _client.post("/chat/completions", json={"model": config.CHAT_MODEL, "messages": messages})
        response.raise_for_status()
        body = response.json()
        usage = body.get("usage", {})
        span.set_attribute("gen_ai.usage.input_tokens", usage.get("prompt_tokens", 0))
        span.set_attribute("gen_ai.usage.output_tokens", usage.get("completion_tokens", 0))
        span.set_attribute("gen_ai.usage.cache_read.input_tokens", usage.get("prompt_tokens_details", {}).get("cached_tokens", 0))
        return body["choices"][0]["message"]["content"], usage


def embed(texts: list[str]) -> list[list[float]]:
    with telemetry.stage("llm.embed", kind=SpanKind.CLIENT) as span:
        span.set_attribute("gen_ai.request.model", config.EMBEDDING_MODEL)
        span.set_attribute("gen_ai.operation.name", "embeddings")
        response = _client.post("/embeddings", json={"model": config.EMBEDDING_MODEL, "input": texts})
        response.raise_for_status()
        body = response.json()
        span.set_attribute("gen_ai.usage.input_tokens", body.get("usage", {}).get("prompt_tokens", 0))
        data = sorted(body["data"], key=lambda item: item["index"])
        return [item["embedding"] for item in data]
