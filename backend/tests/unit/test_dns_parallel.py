"""DNS capacity queues within the existing request deadline."""

from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore, Event, Lock
from time import monotonic

import pytest

from rpb.adapters import llm_provider as module


def test_fifth_resolution_waits_for_capacity(monkeypatch):
    slots = BoundedSemaphore(4)
    entered, release, lock = Event(), Event(), Lock()
    state = {"active": 0, "peak": 0, "calls": 0}
    monkeypatch.setattr(module, "_DNS_SLOTS", slots)

    def resolve(*args, **kwargs):
        with lock:
            state["active"] += 1
            state["calls"] += 1
            state["peak"] = max(state["peak"], state["active"])
            if state["active"] == 4:
                entered.set()
        assert release.wait(5)
        with lock:
            state["active"] -= 1
        return ["address"]

    monkeypatch.setattr(module.socket, "getaddrinfo", resolve)
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [
            pool.submit(module.resolve_addresses, "example.test", 443, monotonic() + 10)
            for _ in range(5)
        ]
        try:
            assert entered.wait(5)
            assert state["calls"] == 4
        finally:
            release.set()
        assert [f.result() for f in futures] == [["address"]] * 5
    assert state["peak"] <= 4 and state["calls"] == 5


def test_capacity_wait_expires_without_dns_or_dispatch(monkeypatch):
    monkeypatch.setattr(module, "_DNS_SLOTS", BoundedSemaphore(0))
    monkeypatch.setattr(module.socket, "getaddrinfo", lambda *a, **k: pytest.fail("DNS started"))
    with pytest.raises(module.ProviderFailure) as caught:
        module.resolve_addresses("example.test", 443, monotonic())
    assert caught.value.code == "PROVIDER_TIMEOUT"
    assert caught.value.submitted is False
