"""Bounded vLLM chat stream. Only validated adapter responses leave the worker."""

import http.client
import json
import logging
import math
from collections.abc import Callable
from contextvars import ContextVar
from threading import Condition, Thread
from time import monotonic
from typing import Any
from uuid import uuid4

from rpb.adapters.llm_provider import ProviderFailure

log = logging.getLogger(__name__)


# Bound only while generating a publishable, free-form answer in this execution.
answer_content: ContextVar[Callable[[str], None] | None] = ContextVar(
    "answer_content", default=None
)


class InterruptedChapterStream(ProviderFailure):
    """Private partial response, never a completed chat or a public error message."""

    def __init__(self, parts: list[str]):
        super().__init__("PROVIDER_RESPONSE_INVALID", submitted=True)
        self.text = "".join(parts)


class LocalStream:
    def __init__(self, timeout: int, body: dict[str, Any], *, chapter: bool = False) -> None:
        self.chapter = chapter
        self.start = monotonic()
        self.first = min(timeout, 120)
        self.idle = min(timeout, 60)
        # Local Qwen profile: measured ~46 tokens/s, reserve for slower concurrent runs.
        tokens = body.get("max_tokens", body.get("max_completion_tokens", 8192))
        if type(tokens) is not int or tokens <= 0:
            raise ValueError("invalid token budget")
        self.deadline = self.start + self.first + min(480, math.ceil(tokens / 32))
        self.phase = "connect"
        self.next = self.start + min(10, timeout)
        self.changed = Condition()
        self.done = False
        self.chars = 0
        self.key = uuid4().hex[:12]

    def watch(self, expire: Callable[[], None]) -> None:
        # One watchdog per request. Heartbeats and empty deltas never extend the budget.
        def run() -> None:
            with self.changed:
                while not self.done:
                    left = min(self.next, self.deadline) - monotonic()
                    if left <= 0:
                        expire()
                        return
                    self.changed.wait(left)

        Thread(target=run, daemon=True).start()

    def close(self) -> None:
        with self.changed:
            self.done = True
            self.changed.notify()

    def advance(self, phase: str, seconds: float) -> None:
        with self.changed:
            self.check()
            self.phase = phase
            new = monotonic() + seconds
            if new < self.next:
                self.changed.notify()
            self.next = new

    def sent(self) -> None:
        self.advance("first_token", self.first)

    def check(self) -> None:
        if monotonic() >= min(self.next, self.deadline):
            raise TimeoutError()

    def read(self, response: Any) -> dict[str, Any]:
        if response.getheader("Content-Type", "").split(";")[0].strip() != "text/event-stream":
            raise ValueError("expected SSE")
        parts: list[str] = []
        try:
            return self._receive(response, parts)
        except OSError, http.client.IncompleteRead:
            if self.chapter and parts:
                raise InterruptedChapterStream(parts) from None
            raise

    def _receive(self, response: Any, parts: list[str]) -> dict[str, Any]:
        finish = None
        usage = None
        remaining = 8 * 1024 * 1024
        last = self.start
        while True:
            line = response.readline(65537)
            self.check()
            remaining -= len(line)
            if not line and self.chapter and parts:
                raise InterruptedChapterStream(parts)
            if not line or len(line) > 65536 or remaining < 0:
                raise ValueError("incomplete or oversized stream")
            terminated = line.endswith((b"\n", b"\r"))
            line = line.strip()
            if not line or line.startswith(b":"):
                continue
            if not line.startswith(b"data:"):
                raise ValueError("unexpected event")
            data = line[5:].strip()
            if data == b"[DONE]":
                if finish is None:
                    if self.chapter and parts:
                        raise InterruptedChapterStream(parts)
                    raise ValueError("missing completion")
                break
            try:
                event = json.loads(data)
            except ValueError:
                # readline returned the last bytes of a broken frame. Never use
                # those bytes as content, or tolerate a complete malformed event.
                if self.chapter and parts and not terminated and data.startswith(b"{"):
                    raise InterruptedChapterStream(parts) from None
                raise
            if self.chapter and "error" in event:
                # Only the observed abnormal JSON generation abort is recoverable.
                error = event["error"]
                if (
                    parts
                    and isinstance(error, dict)
                    and error.get("code") == "invalid_parameter_error"
                    and error.get("type") == "invalid_request_error"
                    and str(error.get("message")).startswith(
                        "Model output became abnormal while generating "
                        "a JSON response for response_format."
                    )
                ):
                    raise InterruptedChapterStream(parts)
                raise ValueError("provider rejected the stream")
            choices = event["choices"]
            if event.get("usage") is not None:
                usage = event["usage"]
            if choices == [] and usage is not None:
                continue
            if len(choices) != 1 or choices[0]["index"] != 0 or finish is not None:
                raise ValueError("unexpected choice")
            choice = choices[0]
            delta = choice["delta"]
            if not isinstance(delta, dict):
                raise ValueError("invalid delta")
            if self.chapter and (
                delta.get("refusal")
                or delta.get("tool_calls")
                or delta.get("function_call")
                or choice.get("finish_reason") not in (None, "stop", "length")
            ):
                raise ValueError("unsupported chapter response")
            content = delta.get("content")
            if content is not None and not isinstance(content, str):
                raise ValueError("invalid content")
            if content:
                parts.append(content)
                self.chars += len(content)
                if self.chars > 1048576:
                    raise ValueError("oversized response")
            if content or delta.get("reasoning_content") or delta.get("reasoning"):
                now = monotonic()
                if self.phase == "first_token" or now - last >= 30:
                    log.warning(
                        "local_stream id=%s phase=%s elapsed=%.2f chars=%d",
                        self.key,
                        self.phase,
                        now - self.start,
                        self.chars,
                    )
                    last = now
                self.advance("generation", self.idle)
            sink = answer_content.get()
            if content and not self.chapter and sink is not None:
                sink(content)
            finish = choice.get("finish_reason")
        result: dict[str, Any] = {
            "choices": [
                {
                    "message": {"role": "assistant", "content": "".join(parts)},
                    "finish_reason": finish,
                }
            ]
        }
        if usage is not None:
            result["usage"] = usage
        if len(json.dumps(result, ensure_ascii=False).encode()) > 1048576:
            raise ValueError("oversized response")
        self.check()
        return result
