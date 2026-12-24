"""Opt-in local Qwen profiles for the Mac demo and Linux member service."""

import json
import logging
import os
from contextlib import nullcontext
from time import monotonic
from typing import Any

from rpb.adapters.llm_provider import HTTPProvider, ProviderFailure
from rpb.adapters.local_stream import LocalStream
from rpb.adapters.research_capacity import CapacityProof
from rpb.adapters.research_dispatch import policy
from rpb.adapters.research_observation import measure, turn_key
from rpb.adapters.research_provider import SYSTEM, ResearchProvider
from rpb.modules.knowledge.domain.evidence_budget import GenerationCapacity

BASE = "http://127.0.0.1:18000"
MODEL = "qwen3.8-27b"
CONTEXT = 262144
FREE_TARIFF = {"embedding": 0, "count": 0, "metadata": 0, "generation": 0, "limit": 0}


def enable_local_research() -> None:
    if not all(os.environ.get(k) for k in ("RPB_EMBEDDING_PYTHON", "RPB_EMBEDDING_MODEL_DIR")):
        raise SystemExit("Local research requires the offline E5 runtime.")
    os.environ.setdefault("RPB_RESEARCH_STRATEGY", "E")
    os.environ.setdefault("RPB_RESEARCH_TARIFF", json.dumps(FREE_TARIFF))
    if policy() != {"research_strategy": "E", "agent_tariff": FREE_TARIFF}:
        raise SystemExit("Local research requires the free E profile.")


def usage_counts(usage):
    if isinstance(usage, dict):
        prompt, output = usage.get("prompt_tokens"), usage.get("completion_tokens")
        if all(type(n) is int and 0 <= n <= CONTEXT for n in (prompt, output)):
            return prompt, output
    return None, None


class LocalHTTP(HTTPProvider):
    def __init__(self, *, linux_member: bool = False) -> None:
        self.streaming_chat = linux_member
        port = 8000 if linux_member else 18000
        self.base = f"http://127.0.0.1:{port}"
        super().__init__(frozenset({("127.0.0.1", port)}))

    def request(
        self,
        base_url: str,
        path: str,
        secret: str,
        protocol: str,
        api_version: str,
        payload: dict[str, Any] | None,
        timeout: int,
        authorize: Any = nullcontext,
        response_format: str = "json",
        *,
        stage: str | None = None,
        progress: Any = None,
    ) -> Any:
        # Local deadlines and metrics are owned by this verified transport.
        if progress is not None:
            raise ProviderFailure("CONFIG_CONNECTION_FAILED")
        endpoint = (base_url.rstrip("/"), path)
        if payload is None:
            valid = endpoint in {
                (self.base, "/version"),
                (self.base, "/v1/models"),
                (self.base + "/v1", "/models"),
            }
        else:
            valid = payload.get("model") == MODEL and endpoint in {
                (self.base + "/v1", "/chat/completions"),
                (self.base, "/tokenize"),
            }
        if not valid or protocol != "openai_chat" or response_format != "json":
            raise ProviderFailure("CONFIG_CONNECTION_FAILED")
        if self.streaming_chat and stage and path == "/chat/completions" and payload is not None:
            progress = LocalStream(timeout, payload, chapter=stage == "review_chapter")
            status = "failed"
            tokens = (None, None)
            try:
                with measure("chat"):
                    result = super().request(
                        base_url,
                        path,
                        secret,
                        protocol,
                        api_version,
                        {**payload, "stream": True, "stream_options": {"include_usage": True}},
                        timeout,
                        authorize,
                        response_format,
                        progress=progress,
                    )
                tokens = usage_counts(result.get("usage"))
                finish = result["choices"][0]["finish_reason"]
                status = (
                    "received"
                    if finish == "stop"
                    else ("length" if finish == "length" else "unexpected_finish")
                )
                return result
            except ProviderFailure as exc:
                status = exc.code
                raise
            finally:
                logging.getLogger(__name__).warning(
                    "local_chat id=%s stage=%s status=%s phase=%s elapsed=%.2f "
                    "chars=%d turn=%s prompt_tokens=%s completion_tokens=%s",
                    progress.key,
                    stage,
                    status,
                    progress.phase,
                    monotonic() - progress.start,
                    progress.chars,
                    turn_key(),
                    *tokens,
                )
        with measure(
            "tokenize"
            if path == "/tokenize"
            else "chat"
            if path == "/chat/completions"
            else "metadata"
        ):
            return super().request(
                base_url,
                path,
                secret,
                protocol,
                api_version,
                payload,
                timeout,
                authorize,
                response_format,
            )


class LocalResearchProvider(ResearchProvider):
    """Revalidate the tested FP8 deployment before every capacity decision."""

    def capacity(
        self,
        config: Any,
        model: str,
        history: Any,
        query: str,
        *,
        secret: str | None = None,
        authorize: Any = None,
        record_capacity: Any = None,
        system: str = SYSTEM,
    ) -> GenerationCapacity:
        base = self.http.base if isinstance(self.http, LocalHTTP) else BASE
        if (
            config["base_url"].rstrip("/") != base + "/v1"
            or config["protocol"] != "openai_chat"
            or model != MODEL
            or authorize is None
        ):
            raise ProviderFailure("CONFIG_CONNECTION_FAILED")

        def send(path: str, body: Any = None) -> Any:
            return self.http.request(
                base,
                path,
                secret or "",
                "openai_chat",
                config["api_version"],
                body,
                config["timeout_seconds"],
                authorize,
            )

        matches = [m for m in send("/v1/models")["data"] if m.get("id") == MODEL]
        if (
            len(matches) != 1
            or matches[0].get("root") != "/data/llm_models/Qwen3.8-27B-FP8"
            or matches[0].get("max_model_len") != CONTEXT
            or send("/version") != {"version": "0.28.0"}
        ):
            raise ProviderFailure("CONFIG_CONNECTION_FAILED")

        def count(body: dict[str, Any]) -> int:
            allowed = {
                "model",
                "messages",
                "stream",
                "max_tokens",
                "temperature",
                "response_format",
                "reasoning_effort",
            }
            if (
                set(body) - allowed
                or body["model"] != MODEL
                or body.get("reasoning_effort") != "none"
                or body.get("response_format", {"type": "json_object"}) != {"type": "json_object"}
            ):
                raise ProviderFailure("CONFIG_CONNECTION_FAILED")
            result = send(
                "/tokenize",
                {
                    "model": MODEL,
                    "messages": body["messages"],
                    "add_generation_prompt": True,
                    "chat_template_kwargs": {"enable_thinking": False},
                },
            )
            n = result.get("count")
            if type(n) is not int or n <= 0 or result.get("max_model_len") != CONTEXT:
                raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
            return n

        proof = CapacityProof(
            MODEL, "vllm-0.28.0-qwen3.8-27b-fp8-none-v1", CONTEXT, 8192, 1024, count, 8192
        )
        return ResearchProvider(self.http, lambda *_: proof).capacity(
            config,
            model,
            history,
            query,
            secret=secret,
            authorize=authorize,
            record_capacity=record_capacity,
            system=system,
        )


class MemberResearchProvider(LocalResearchProvider):
    """Use the free advisory writer only after the member B worker finishes retrieval."""

    def generate(
        self,
        config,
        model,
        secret,
        history,
        query,
        evidence,
        authorize,
        publish,
        *,
        record_capacity=None,
    ):
        from rpb.adapters.research_agent import ResearchAgent

        if not any(item.get("excerpt", "").strip() for item in evidence):
            return super().generate(
                config,
                model,
                secret,
                history,
                query,
                evidence,
                authorize,
                publish,
                record_capacity=record_capacity,
            )
        writer = ResearchAgent(self, "B", config, model, secret, history, query)
        writer.advisory = True
        writer.constraint = "free"
        writer.memory.questions = [dict(id="q1", need=query, gap="")]
        writer.memory.stop = "stop"
        answer = writer.generate(
            config,
            model,
            secret,
            history,
            query,
            evidence,
            authorize,
            publish,
            record_capacity=record_capacity,
        )
        logging.getLogger(__name__).warning(
            "research_light turn=%s summary=%s", turn_key(), writer.delivery_summary
        )
        return answer
