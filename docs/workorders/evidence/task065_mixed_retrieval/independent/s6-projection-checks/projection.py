
import json
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import patch
from pathlib import Path
from jsonschema import Draft202012Validator
from rpb.adapters.runs import RunStore
from rpb.modules.account_config.application.ports import AccountError

term_id, rev, source_id, config_rev, cred_rev = [str(uuid4()) for _ in range(5)]
ref = {"source": "user", "config_id": source_id}
policy = {"mode": "selected", "source_refs": [ref]}
term = {"revision": rev, "confirmed_revision": rev,
        "confirmation_history": [{"content": {"query": "catalog", "source_policy": policy}}]}
body = {"selected_terms": [{"term_id": term_id, "confirmed_revision": rev}]}
code = {"value": "deleted"}
def resolve_on(*_):
    if code["value"] == "deleted":
        raise AccountError("CONFIG_CONNECTION_FAILED", 409)
    return {"sources": [], "rejected": [ref | {
        "provider": "ckan", "reason_code": "CONFIG_SOURCE_DISABLED",
        "config_revision": config_rev, "credential_revision": cred_rev,
        "enabled": False, "access_mode": "anonymous", "rate_limit_per_minute": None,
    }], "valid": False}
store = RunStore(SimpleNamespace(account=object(), term=lambda *_: term, sources=SimpleNamespace(resolve_on=resolve_on)))
spec = json.loads(Path("contracts/p0.openapi.json").read_text())
validator = Draft202012Validator({"$ref":"#/components/schemas/RunSourceResolution","components":spec["components"]})
with patch("rpb.adapters.runs.load"):
    for cause in ("deleted", "disabled"):
        code["value"] = cause
        _, result = store.resolve_sources(None, "actor", "project", body)
        validator.validate(result)
        failed, = result["failed"]
        assert failed["query"] == "catalog" and not result["valid"]
        rejected, = failed["resolution"]["rejected"]
        if cause == "deleted":
            assert failed["source_refs"] == [ref]
            assert rejected == {"reason_code": "CONFIG_CONNECTION_FAILED"}
        else:
            assert "source_refs" not in failed and rejected["config_id"] == source_id
            assert rejected["reason_code"] == "CONFIG_SOURCE_DISABLED"
        print(cause, "contract validates resolved failure projection")
