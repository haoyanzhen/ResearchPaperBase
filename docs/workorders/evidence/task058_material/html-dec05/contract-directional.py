import json
from pathlib import Path
import subprocess
import sys
sys.path.insert(0, str(Path.cwd() / "scripts"))
import check_api_contracts as contract

previous = json.loads(subprocess.check_output(["git", "show", "b89089dd:contracts/p0.openapi.json"]))
current = json.loads(contract.SPEC.read_text())
contract.check(current, json.loads(contract.COVERAGE.read_text()))
schemas = current["components"]["schemas"]
older = previous["components"]["schemas"]
arrays = [
    (schemas["RetrievalRunView"]["properties"]["material_inputs"]["items"]["properties"]["content_format"],
     older["RetrievalRunView"]["properties"]["material_inputs"]["items"]["properties"]["content_format"]),
    (schemas["PublishedMaterialView"]["properties"]["content_format"],
     older["PublishedMaterialView"]["properties"]["content_format"]),
]
for modified, original in arrays:
    assert original["enum"] == ["txt", "md", "rst"]
    assert modified["enum"] == [*original["enum"], "html", "htm"]
    modified["enum"] = original["enum"]
prefix = "/projects/{project_id}"
project = prefix + "/materials"
workspace = prefix + "/construction-workspace/pending-revisions"
for path, trail, name in ((project, ("get",), "x-contract-scope"), (workspace, ("get", "responses", "200"), "description")):
    a, b = current["paths"][path], previous["paths"][path]
    for field in trail:
        a, b = a[field], b[field]
    assert "HTML" in a[name]
    a[name] = b[name]
assert not (issues := contract.compatibility(previous, current)), issues
print("Only the two response enums gain html and htm, and the two documented format scopes expand; existing input/response operations and compatibility invariants verified.")
