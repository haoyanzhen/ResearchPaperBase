import http.client
import json
import sys
from contextlib import contextmanager
from unittest.mock import patch

from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.material_retrieval import MaterialRetrieval

CONFIG = {"provider": "ckan", "base_url": "https://open.canada.ca/data/en", "access_mode": "anonymous"}
QUERY = "id:2d90548d-50ef-4802-91f8-c59c5cf68251"
request_count = 0
original_response = http.client.HTTPConnection.getresponse


@contextmanager
def authorize(secret):
    global request_count
    if request_count or secret:
        raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED", submitted=False)
    request_count += 1
    yield


def record_status(connection):
    response = original_response(connection)
    print(json.dumps({"provider_http_status": response.status}))
    return response


try:
    with patch.object(http.client.HTTPConnection, "getresponse", record_status):
        output = MaterialRetrieval().search(CONFIG, lambda: "", QUERY, {
            "published_from": None, "published_until": None,
        }, 1, authorize)
except ProviderFailure as exc:
    print(json.dumps({"outbound_get_attempts": request_count, "classification": exc.code}))
    sys.exit(1)
items = output["items"]
print(json.dumps({
    "outbound_get_attempts": request_count, "query": QUERY,
    "candidate_count": len(items), "formats": [item["content_format"] for item in items],
    "candidates": [{"title": item["title"], "url": item["url"]} for item in items],
    "diagnostics": output["diagnostics"],
}, ensure_ascii=False))
sys.exit(0 if request_count == 1 and len(items) == 1 and items[0]["content_format"] == "json" else 2)
