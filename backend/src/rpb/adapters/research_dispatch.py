"""Attempt-scoped model transport. Never replay a persisted reservation."""

import copy
import json
import os
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from rpb.adapters.knowledge_baseline_papers import content_digest
from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.research_turn_tables import turns
from rpb.modules.account_config.application.ports import AccountError

# Independent buckets keep packing/counting from spending the answer reserve.
LIMITS = {"embedding": 3, "count": 512, "metadata": 64, "generation": 22}


def enabled() -> None:
    if os.getenv("RPB_RESEARCH_AGENT_DISABLED") == "1":
        raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")


def policy() -> dict[str, object]:
    value = os.getenv("RPB_RESEARCH_STRATEGY", "B")
    if value == "B":
        return {"research_strategy": value}
    try:
        enabled()
        tariff = json.loads(os.environ["RPB_RESEARCH_TARIFF"])
        if (
            value not in ("B+", "E")
            or type(tariff) is not dict
            or set(tariff) != {*LIMITS, "limit"}
            or any(type(n) is not int or not 0 <= n <= 10**15 for n in tariff.values())
            or sum(n * tariff[k] for k, n in LIMITS.items()) > tariff["limit"]
        ):
            raise ValueError()
    except ValueError, KeyError, ProviderFailure, RecursionError:
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409) from None
    return {"research_strategy": value, "agent_tariff": tariff}


def save_calls(conn, row):
    conn.execute(turns.update().where(turns.c.id == row["id"]).values(payload=row["payload"]))


def close_unknown(payload: dict[str, Any]) -> None:
    for call in payload.get("agent_calls", []):
        if call["status"] in ("reserved", "sending"):
            call["status"] = "unknown"


def check_budget(calls, kind, inputs, outputs, planning):
    """Reserve the full 20-call answer path before spending the two planner slots."""
    generated = [r for r in calls if r["kind"] == "generation"]
    if kind != "generation":
        # _complete can count the base, actual input and an empty evidence request.
        # Reserve four count and two metadata requests per remaining answer call.
        reserve = {"count": 80, "metadata": 40}.get(kind, 0) if planning else 0
        if sum(c["kind"] == kind for c in calls) >= LIMITS[kind] - reserve:
            raise ProviderFailure("CONFIG_CONNECTION_FAILED")
        return
    planned = sum(r["planning"] for r in generated)
    if (planning and planned >= 2) or (not planning and len(generated) - planned >= 20):
        raise ProviderFailure("CONFIG_CONNECTION_FAILED")
    if not 0 < inputs <= 262144 or not 0 < outputs <= 65536:
        raise ProviderFailure("CONFIG_CONNECTION_FAILED")


class Dispatch:
    def __init__(self, worker, row, execution, scope, dependencies, transport):
        self.worker = worker
        self.transport = transport
        self.identity = row["id"]
        self.execution = execution
        self.scope = scope
        self.dependencies = dependencies
        self.audit = {}
        self.deadline = datetime.fromisoformat(row["payload"]["lease_until"])
        self.receipts = []
        self.collecting = True
        self.tariff = row["payload"]["agent_tariff"]
        self.binding = content_digest(
            [
                str(row["project_id"]),
                str(row["knowledge_version_id"]),
                str(row["attempt_id"]),
                execution,
                row["payload"]["config"],
                self.tariff,
            ]
        )

    def embedding(self, query, profile, operation):
        call_id = self._reserve("embedding", content_digest([query, profile]))
        try:
            vector, windows = operation()
        except BaseException:
            self._settle(call_id, "unknown", None)
            raise
        self._settle(call_id, "settled", {"windows": windows, "vector": vector})
        return vector, windows

    def record(self, summary):
        self.audit = dict(summary)

    def _reserve(self, kind, digest):
        enabled()
        with self.worker.store.account.engine.begin() as conn:
            project, row = self.worker.lock_row(conn, self.identity)
            self.worker.check(conn, project, row, self.execution)
            calls = row["payload"].setdefault("agent_calls", [])
            if calls != self.receipts or row["payload"]["agent_tariff"] != self.tariff:
                raise ProviderFailure("STATE_REVISION_CONFLICT")
            inputs = self.audit.get("input_tokens", 0) if kind == "generation" else 0
            outputs = self.audit.get("output_reserve", 0) if kind == "generation" else 0
            planning = self.collecting
            check_budget(calls, kind, inputs, outputs, planning)
            fee = self.tariff[kind]
            if (
                sum(r["fee_bound"] for r in calls if r["status"] != "not_sent") + fee
                > self.tariff["limit"]
            ):
                raise ProviderFailure("CONFIG_CONNECTION_FAILED")
            call = dict(
                binding=self.binding,
                fee_bound=fee,
                ordinal=len(calls) + 1,
                call_id=str(uuid4()),
                execution=self.execution,
                kind=kind,
                request_digest=digest,
                scope=self.scope.digest,
                dependencies=content_digest(self.dependencies),
                status="reserved",
                input_tokens=inputs,
                output_reserve=outputs,
                planning=planning,
            )
            calls.append(call)
            save_calls(conn, row)
            self.receipts.append(copy.deepcopy(call))
            return call["call_id"]

    def _settle(self, call_id, status, response):
        with self.worker.store.account.engine.begin() as conn:
            _, row = self.worker.lock_row(conn, self.identity)
            calls = row["payload"]["agent_calls"]
            call = next(c for c in calls if c["call_id"] == call_id)
            reserved = next(c for c in self.receipts if c["call_id"] == call_id)
            if call["status"] == "settled":
                return
            if {**call, "status": "reserved"} != {**reserved, "status": "reserved"}:
                raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
            call["status"] = status
            if status == "settled":
                call["result_digest"] = content_digest(response)
                usage = response.get("usage") or {}
                if isinstance(usage, dict):
                    for key in ("output_tokens", "completion_tokens", "total_tokens"):
                        if type(usage.get(key)) is int and usage[key] >= 0:
                            call[key] = usage[key]
            save_calls(conn, row)
            self.receipts[call["ordinal"] - 1] = copy.deepcopy(call)

    def verify(self, row):
        calls = row["payload"].get("agent_calls", [])
        if (
            not calls
            or calls != self.receipts
            or any(
                c["execution"] != self.execution
                or c["status"] != "settled"
                or c["scope"] != self.scope.digest
                for c in calls
            )
        ):
            raise ProviderFailure("PROVIDER_RESPONSE_INVALID")

    def request(self, base, path, secret, protocol, version, body, timeout, authorize):
        kind = (
            "metadata"
            if body is None
            else "count"
            if path.endswith(("/tokenize", "/input_tokens", "/count_tokens", ":countTokens"))
            else "generation"
        )
        wire = copy.deepcopy(body)

        def fingerprint():
            return content_digest([base, path, protocol, version, wire])

        digest = fingerprint()
        call_id = self._reserve(kind, digest)
        sent = False

        @contextmanager
        def fence():
            nonlocal sent
            with authorize() as (conn, live):
                enabled()
                call = live["payload"]["agent_calls"][-1]
                if (
                    sent
                    or call["call_id"] != call_id
                    or call["status"] != "reserved"
                    or call["request_digest"] != fingerprint()
                    or call["dependencies"] != content_digest(self.dependencies)
                    or call != self.receipts[-1]
                ):
                    raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
                call["status"] = "sending"
                save_calls(conn, live)
                sent = True
                yield

        try:
            remaining = (self.deadline - datetime.now(UTC)).total_seconds()
            if remaining <= 0:
                raise ProviderFailure("PROVIDER_TIMEOUT")
            response = self.transport.request(
                base, path, secret, protocol, version, wire, min(timeout, remaining), fence
            )
            if not sent:
                raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
        except BaseException:
            self._settle(call_id, "unknown" if sent else "not_sent", None)
            raise
        self._settle(call_id, "settled", response)
        return response
