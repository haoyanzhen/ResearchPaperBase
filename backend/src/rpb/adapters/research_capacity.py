"""Endpoint-bound research token accounting. No generic text-length fallback."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from rpb.adapters.llm_provider import ProviderFailure


@dataclass(frozen=True)
class CapacityProof:
    model_id: str
    tokenizer_revision: str
    context_limit: int
    default_output_reserve: int
    safety_margin: int
    count_request: Callable[[dict[str, Any]], int]
    max_output_tokens: int = 1048576


# Verified official model cards, 2026-11-06. Exact IDs, never prefix matching.
# https://developers.openai.com/api/docs/models/gpt-6-astra
# https://developers.openai.com/api/docs/models/gpt-5
OPENAI_LIMITS = {
    "gpt-6-astra": (1050000, 128000),
    "gpt-5": (400000, 128000),
    "gpt-5-2025-08-07": (400000, 128000),
}


def positive(value: Any) -> int:
    if type(value) is not int or value <= 0:
        raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
    return value


def official_capacity(http, config, model, secret, authorize) -> CapacityProof | None:
    """Only original endpoints inherit official guarantees; gateways need a resolver."""
    endpoint = config["base_url"].rstrip("/")
    protocol = config["protocol"]
    if (endpoint, protocol) not in {
        ("https://api.openai.com/v1", "openai_responses"),
        ("https://api.anthropic.com/v1", "anthropic_messages"),
        ("https://generativelanguage.googleapis.com/v1beta", "gemini_content"),
    }:
        return None
    if not secret or authorize is None:
        raise ProviderFailure("CONFIG_SECRET_UNAVAILABLE")

    def send(path, body):
        return http.request(
            endpoint,
            path,
            secret,
            protocol,
            config["api_version"],
            body,
            config["timeout_seconds"],
            authorize,
        )

    if protocol == "openai_responses":
        if model not in OPENAI_LIMITS:
            return None
        context, output = OPENAI_LIMITS[model]
        path, key = "/responses/input_tokens", "input_tokens"
        mode = "official-count-v1"

        def payload(body):
            return {
                k: v
                for k, v in body.items()
                if k in {"model", "instructions", "input", "reasoning", "text", "tools"}
            }
    elif protocol == "anthropic_messages":
        metadata = send("/models/" + quote(model, safe=""), None)
        # Do not silently swap an alias to a different served identity.
        if metadata.get("id") != model:
            raise ProviderFailure("CONFIG_CONNECTION_FAILED")
        context = positive(metadata.get("max_input_tokens"))
        output = positive(metadata.get("max_tokens"))
        path, key = "/messages/count_tokens", "input_tokens"
        mode = "official-estimate-plus-5pct-v1"

        def payload(body):
            return {
                k: v
                for k, v in body.items()
                if k in {"model", "system", "messages", "thinking", "tools"}
            }
    else:
        metadata = send("/models/" + quote(model, safe=""), None)
        if metadata.get("name") != "models/" + model:
            raise ProviderFailure("CONFIG_CONNECTION_FAILED")
        if not {"generateContent", "countTokens"} <= set(
            metadata.get("supportedGenerationMethods", [])
        ):
            raise ProviderFailure("CONFIG_CONNECTION_FAILED")
        context = positive(metadata.get("inputTokenLimit"))
        output = positive(metadata.get("outputTokenLimit"))
        path, key = "/models/" + quote(model, safe="") + ":countTokens", "totalTokens"
        mode = "official-count-plus-5pct-v1"

        def payload(body):
            return {"generateContentRequest": {"model": "models/" + model, **body}}

    def count(body):
        result = send(path, payload(body))
        value = result.get(key)
        if type(value) is not int or value < 0:
            raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
        return value if protocol == "openai_responses" else (value * 105 + 99) // 100

    # Use the documented input limit as a conservative total ceiling where an
    # independent total-window field is unavailable. Output is additionally capped.
    return CapacityProof(model, mode + ":" + model, context, min(4096, output), 1024, count, output)
