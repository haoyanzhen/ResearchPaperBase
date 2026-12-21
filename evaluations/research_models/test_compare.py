import sys
from threading import current_thread, main_thread
from types import SimpleNamespace

import client
import compare
import pytest

AUTOMATIC = {"deepseek-flash", "gpt-6-luna", "gpt-6.3-astra", "gemini-4-hydrogen"}
QWEN = "qwen4-max"
DEFAULT_MODELS = AUTOMATIC | {QWEN}
GOOGLE_MODELS = ("gemini-3.1-flash-lite", "gemini-4-hydrogen")


def test_dataset_is_frozen():
    assert len(compare.dataset()["cases"]) == 31
    assert set(client.MODELS) == DEFAULT_MODELS


@pytest.mark.parametrize("model", client.SUPPORTED_MODELS)
def test_both_arms(monkeypatch, model):
    seen = []
    case = {
        "question": "Where?",
        "docs": ["The result is here."],
        "reference": "SECRET_GOLD",
        "points": "SECRET_GOLD",
    }

    def fake(m, system, content, structured):
        assert m == model and "SECRET_GOLD" not in content
        seen.append(structured)
        if system.startswith("Plan"):
            text = "invalid plan"
        elif system.startswith("Review"):
            text = '{"issues":[]}'
        else:
            text = "Here. [s1:1]" if system.startswith("Write") else "Here. [1]"
        return text, {"finish": "stop", "model": model}

    monkeypatch.setattr(compare, "generate", fake)
    direct = compare.run_case(model, case, "Direct", "direct")
    agent = compare.run_case(model, case, "Direct", "agent")
    assert direct["answer"] == agent["answer"] == "Here. [1]"
    assert agent["refs"] == [[1, 0, len(case["docs"][0])]]
    assert seen == [False, True, False, True]


@pytest.mark.parametrize("model", client.SUPPORTED_MODELS)
def test_official_routing_and_errors(monkeypatch, model):
    calls = []

    class Fake:
        def __init__(self, host, *args, **kwargs):
            self.host = host

        def request(self, method, path, body, headers):
            calls.append((self.host, path, headers["Authorization"]))

        def getresponse(self):
            return self

        status = 401

        def read(self, n):
            return b"not for logging"

        def close(self):
            pass

    monkeypatch.setattr(client.http.client, "HTTPSConnection", Fake)
    monkeypatch.setenv("HTTPS_PROXY", "http://not-local.invalid:1234")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(client, "qwen_key", lambda: "dummy-qwen")
    monkeypatch.setattr(
        client,
        "credentials",
        lambda: {
            "DEEPSEEK_API_KEY": "dummy-ds",
            "OPENAI_API_KEY": "dummy-oa",
            "GEMINI_API_KEY": "dummy-google",
        },
    )
    with pytest.raises(client.RemoteError, match="^HTTP 401$"):
        client.request(model, {"model": model})
    if model.startswith("deepseek"):
        assert calls == [("api.deepseek.com", "/chat/completions", "Bearer dummy-ds")]
    elif model == QWEN:
        assert calls == [
            (
                "token-plan.maas.qianwenaiapi.com",
                "/compatible-mode/v1/chat/completions",
                "Bearer dummy-qwen",
            )
        ]
    elif model in GOOGLE_MODELS:
        assert calls == [
            (
                "generativelanguage.googleapis.com",
                "/v1beta/openai/chat/completions",
                "Bearer dummy-google",
            )
        ]
    else:
        assert calls == [("api.openai.com", "/v1/responses", "Bearer dummy-oa")]
    with pytest.raises(ValueError):
        client.request(model, {"model": "other"})
    assert len(calls) == 1


def test_key_file_access(monkeypatch, tmp_path):
    monkeypatch.setattr(client, "ROOT", tmp_path)
    path = tmp_path / ".env"
    path.write_text("OPENAI_API_KEY=sk-fake\nDEEPSEEK_API_KEY=sk-fake2\n")
    path.chmod(0o644)
    with pytest.raises(PermissionError):
        client.credentials()
    path.chmod(0o600)
    assert len(client.credentials()) == 2
    path.rename(tmp_path / "real")
    path.symlink_to(tmp_path / "real")
    with pytest.raises(OSError):
        client.credentials()


def test_optional_google_credential(monkeypatch, tmp_path):
    monkeypatch.setattr(client, "ROOT", tmp_path)
    path = tmp_path / ".env"
    original = "OPENAI_API_KEY=sk-fake\nDEEPSEEK_API_KEY=sk-fake2\n"
    path.write_text(original)
    path.chmod(0o600)
    monkeypatch.setattr(
        client.http.client, "HTTPSConnection", lambda *a, **kw: pytest.fail("network")
    )
    for model in GOOGLE_MODELS:
        with pytest.raises(ValueError, match="Missing test credential"):
            client.request(model)
    google = "GEMINI_API_KEY=AQ.fake\n"
    path.write_text(original + google)
    assert client.credentials()["GEMINI_API_KEY"] == "AQ.fake"
    for bad in (
        original + google * 2,
        original + "GEMINI_API_KEY=sk-wrong",
        original + "OTHER=AQ.fake",
        original.replace("sk-fake2", "AQ.fake") + google,
    ):
        path.write_text(bad)
        with pytest.raises(ValueError):
            client.credentials()


@pytest.mark.parametrize("structured", [False, True])
@pytest.mark.parametrize("selected", GOOGLE_MODELS)
def test_google_generation(monkeypatch, structured, selected):
    def fake(model, body):
        assert model == body["model"] == selected
        assert body["messages"] == [
            {"role": "system", "content": "instructions"},
            {"role": "user", "content": "question"},
        ]
        assert "thinking" not in body
        assert body.get("response_format") == (
            {"type": "json_object"} if structured else None
        )
        return {
            "choices": [{"message": {"content": " OK "}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 2, "completion_tokens": 1},
        }

    monkeypatch.setattr(client, "request", fake)
    text, info = client.generate(selected, "instructions", "question", structured)
    assert text == "OK"
    assert info["input_tokens"] == 2 and info["output_tokens"] == 1


@pytest.mark.parametrize("selected", [None, *GOOGLE_MODELS, QWEN])
def test_model_selection(tmp_path, monkeypatch, selected):
    monkeypatch.setattr(compare, "DEST", tmp_path)
    args = ["compare", "--live-synthetic", "--pilot"]
    if selected:
        args.extend(["--model", selected])
    monkeypatch.setattr(sys, "argv", args)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    seen = []

    def record(model, *args):
        if model == QWEN:
            assert current_thread() is main_thread()
        seen.append(model)
        raise client.RemoteError("mock")

    monkeypatch.setattr(compare, "generate", record)
    assert compare.main() == 1
    expected = {selected} if selected else DEFAULT_MODELS
    assert set(seen) == expected
    assert all(seen.count(model) == 2 for model in expected)


@pytest.mark.parametrize("terminal", [False, True])
def test_pending_qwen_does_not_call_or_pass(tmp_path, monkeypatch, capsys, terminal):
    monkeypatch.setattr(compare, "DEST", tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["compare", "--live-synthetic", "--pilot", "--model", QWEN]
    )
    monkeypatch.setattr(sys.stdin, "isatty", lambda: terminal)

    def decline(prompt):
        assert terminal and QWEN in prompt
        return ""

    monkeypatch.setattr("builtins.input", decline)
    monkeypatch.setattr(
        compare, "generate", lambda *a: pytest.fail("unexpected request")
    )
    assert compare.main() != 0
    output = capsys.readouterr().out
    assert QWEN in output and "pending" in output and "complete 0 of 2" in output
    assert not list(tmp_path.rglob("*.json"))


def test_qwen_private_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(client, "ROOT", tmp_path)
    folder = tmp_path / QWEN
    folder.mkdir()
    path = folder / ".env"
    data = (
        "QIANWEN_TOKEN_PLAN_MODEL=qwen4-max\n"
        "QIANWEN_TOKEN_PLAN_BASE_URL=https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1\n"
        "QIANWEN_TOKEN_PLAN_API_KEY=sk-sp-test\n"
    )
    path.write_text(data)
    path.chmod(0o600)
    assert client.qwen_key() == "sk-sp-test"
    for bad in (
        data * 2,
        data.replace("qwen4-max", "other"),
        data.replace("token-plan.", "bad."),
        data.replace("sk-sp-", "sk-"),
    ):
        path.write_text(bad)
        with pytest.raises(ValueError):
            client.qwen_key()
    path.write_text(data)
    path.chmod(0o644)
    with pytest.raises(PermissionError):
        client.qwen_key()


def test_qwen_never_uses_automated_transport(monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(client, "qwen_key", lambda: pytest.fail("read private key"))
    with pytest.raises(client.RemoteError):
        client.generate(QWEN, "Plan", "Question", True)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    with (
        compare.ThreadPoolExecutor(max_workers=1) as pool,
        pytest.raises(client.RemoteError),
    ):
        pool.submit(client.generate, QWEN, "Plan", "Question", True).result()


def test_qwen_resume_after_one_interactive_answer(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(compare, "DEST", tmp_path)
    monkeypatch.setattr(
        sys, "argv", ["compare", "--live-synthetic", "--pilot", "--model", QWEN]
    )
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    answers = iter(["y", "n"])
    # Simulate elapsed request time above the millisecond rounding threshold.
    clock = iter([0.0, 0.1, 0.2, 0.3])
    monkeypatch.setattr(compare, "time", SimpleNamespace(monotonic=clock.__next__))
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    calls = []

    def reply(model, body):
        assert body["model"] == model == QWEN
        assert body["enable_thinking"] is False
        assert "response_format" not in body
        calls.append(model)
        return {
            "choices": [{"message": {"content": "Answer [1]"}, "finish_reason": "stop"}]
        }

    monkeypatch.setattr(client, "request", reply)
    assert compare.main() == 1
    assert "complete 1 of 2" in capsys.readouterr().out
    assert len(list((tmp_path / QWEN / "direct").glob("*.json"))) == 1
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert compare.main() == 1
    assert "complete 1 of 2" in capsys.readouterr().out
    assert calls == [QWEN]


def test_qwen_structured_plan(monkeypatch):
    def reply(model, body):
        assert model == body["model"] == QWEN
        assert body["response_format"] == {"type": "json_object"}
        assert "JSON" in body["messages"][0]["content"]
        return {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}

    monkeypatch.setattr(client, "request", reply)
    assert client.generate(QWEN, "Plan", "Question", True)[0] == "{}"


def test_resume_never_counts_stale_results_or_spends_on_corruption(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(compare, "DEST", tmp_path)
    monkeypatch.setattr(sys, "argv", ["compare", "--live-synthetic", "--pilot"])
    for model in client.MODELS:
        for arm in ["direct", "agent"]:
            dest = tmp_path / model / arm / "lantern1.json"
            dest.parent.mkdir(parents=True)
            dest.write_text("" if arm == "direct" else "{}")
    monkeypatch.setattr(
        compare, "generate", lambda *a: pytest.fail("unexpected request")
    )
    assert compare.main() == 1
