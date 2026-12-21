"""Test-only HTTPS client. No redirects, remote proxies or credential logging."""

import http.client
import json
import os
import re
import stat
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
GEMINI_ROUTE = ("generativelanguage.googleapis.com", "GEMINI_API_KEY")
QWEN = "qwen4-max"
QWEN_HOST = "token-plan.maas.qianwenaiapi.com"
QWEN_PATH = "/compatible-mode/v1"
QWEN_KEY = "QIANWEN_TOKEN_PLAN_API_KEY"
MODELS = {
    "deepseek-flash": ("api.deepseek.com", "DEEPSEEK_API_KEY"),
    "gpt-6-luna": ("api.openai.com", "OPENAI_API_KEY"),
    "gpt-6.3-astra": ("api.openai.com", "OPENAI_API_KEY"),
    "gemini-4-hydrogen": GEMINI_ROUTE,
    QWEN: (QWEN_HOST, QWEN_KEY),
}
GEMINI = "gemini-3.1-flash-lite"
SUPPORTED_MODELS = {
    **MODELS,
    GEMINI: GEMINI_ROUTE,
}


def _private_values(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW)) as stream:
        st = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(st.st_mode)
            or st.st_uid != os.getuid()
            or st.st_mode & 0o077
        ):
            raise PermissionError("Private .env required")
        values = {}
        for line in stream:
            if not line.strip():
                continue
            key, value = line.strip().split("=", 1)
            if key in values:
                raise ValueError("Duplicate test credential")
            values[key] = value
    return values


def qwen_key():
    values = _private_values(ROOT / QWEN / ".env")
    key = values.pop(QWEN_KEY, "")
    if values != {
        "QIANWEN_TOKEN_PLAN_MODEL": QWEN,
        "QIANWEN_TOKEN_PLAN_BASE_URL": f"https://{QWEN_HOST}{QWEN_PATH}",
    } or not re.fullmatch(r"sk-sp-[A-Za-z0-9_.-]+", key):
        raise ValueError("Invalid Qwen Token Plan profile")
    return key


def credentials():
    values = _private_values(ROOT / ".env")
    # Keep single-model runs with the original two credentials working.
    required = {"OPENAI_API_KEY", "DEEPSEEK_API_KEY"}
    if not required <= values.keys() <= required | {"GEMINI_API_KEY"} or any(
        not value.startswith(("AQ.", "AIza") if key == "GEMINI_API_KEY" else "sk-")
        or not value.isprintable()
        or " " in value
        for key, value in values.items()
    ):
        raise ValueError("Invalid test credentials")
    return values


class RemoteError(Exception):
    pass


def request(model, body=None, *, dashscope=False):
    host, name = SUPPORTED_MODELS[model]
    if body is not None and body.get("model") != model:
        raise ValueError("Model mismatch")
    if dashscope:
        if model != QWEN or body is None:
            raise ValueError("Qwen batch model required")
        host, name = "dashscope.aliyuncs.com", "DASHSCOPE_API_KEY"
        key = os.getenv(name, "")
        if not re.fullmatch(r"sk-[A-Za-z0-9_.-]+", key) or key.startswith("sk-sp-"):
            raise RemoteError("Local: ordinary DASHSCOPE_API_KEY required")
        keys = {name: key}
    elif model == QWEN:
        if (
            body is None
            or not sys.stdin.isatty()
            or threading.current_thread() is not threading.main_thread()
        ):
            raise RemoteError("Qwen Token Plan requires an interactive test")
        keys = {name: qwen_key()}
    else:
        keys = credentials()
    if name not in keys:
        raise ValueError("Missing test credential")
    google = (host, name) == GEMINI_ROUTE
    path = "/v1beta/openai/models" if google else "/v1/models"
    if body is not None:
        if model == QWEN:
            path = QWEN_PATH + "/chat/completions"
        elif google:
            path = "/v1beta/openai/chat/completions"
        else:
            path = (
                "/chat/completions" if host == "api.deepseek.com" else "/v1/responses"
            )
    wire = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    proxy = urlsplit(os.getenv("HTTPS_PROXY", os.getenv("https_proxy", "")))
    if proxy.scheme == "http" and proxy.hostname in {"localhost", "127.0.0.1"}:
        conn = http.client.HTTPSConnection(proxy.hostname, proxy.port, timeout=150)
        conn.set_tunnel(host, 443)
    else:
        conn = http.client.HTTPSConnection(host, timeout=150)
    try:
        conn.request(
            "POST" if wire else "GET",
            path,
            wire,
            {
                "Authorization": "Bearer " + keys[name],
                "Content-Type": "application/json",
            },
        )
        response = conn.getresponse()
        data = response.read(4000000)
        if response.status != 200:
            raise RemoteError(f"HTTP {response.status}")
        if any(v.encode() in data for v in keys.values()):
            raise RemoteError("Sensitive response")
        return json.loads(data)
    finally:
        conn.close()


if __name__ == "__main__":
    found = {}
    for model, (host, _) in MODELS.items():
        if model == QWEN:
            print(model, "interactive only")
            continue
        if host not in found:
            try:
                found[host] = {m["id"] for m in request(model)["data"]}
            except (
                OSError,
                http.client.HTTPException,
                ValueError,
                LookupError,
                RemoteError,
            ) as exc:
                print(
                    host,
                    str(exc) if isinstance(exc, RemoteError) else type(exc).__name__,
                )
                found[host] = set()
        print(model, "available" if model in found[host] else "unconfirmed")
    raise SystemExit(
        int(not all(m in found[h] for m, (h, _) in MODELS.items() if m != QWEN))
    )


def generate(model, system, content, structured):
    if model in ("deepseek-flash", QWEN) or SUPPORTED_MODELS[model] == GEMINI_ROUTE:
        body = {
            "model": model,
            "max_tokens": 4096,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
        }
        if model == "deepseek-flash":
            body.update(thinking={"type": "disabled"}, temperature=0)
        if model == QWEN:
            body["enable_thinking"] = False
            if structured:
                body["messages"][0]["content"] = "Return a JSON object.\n" + system
        if structured:
            body["response_format"] = {"type": "json_object"}
        result = request(model, body)
        choice = result["choices"][0]
        text = choice["message"]["content"]
        finish = choice["finish_reason"]
    else:
        body = {
            "model": model,
            "reasoning": {"effort": "low"},
            "max_output_tokens": 4096,
            "store": False,
            "instructions": system,
            "input": content,
        }
        if structured:
            body["text"] = {"format": {"type": "json_object"}}
            body["input"] = "Return a JSON object.\n" + content
        result = request(model, body)
        text = "".join(
            part["text"]
            for item in result["output"]
            if item["type"] == "message"
            for part in item["content"]
            if part["type"] == "output_text"
        )
        finish = {"completed": "stop", "incomplete": "length"}.get(
            result["status"], "failed"
        )
    if finish not in ("stop", "length") or not text or not text.strip():
        raise RemoteError("No visible answer")
    usage = result.get("usage", {})
    return text.strip(), {
        "finish": finish,
        "model": result.get("model", model),
        "input_tokens": usage.get("input_tokens", usage.get("prompt_tokens")),
        "output_tokens": usage.get("output_tokens", usage.get("completion_tokens")),
    }
