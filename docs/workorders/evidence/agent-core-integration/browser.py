"""Run isolated research-agent integration cases and retain the exact baseline."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

run = Path(__file__).resolve().parent / sys.argv[1]
run.mkdir()
root = Path("backend")
test = root / "tests/integration/test_browser_research_agent.py"
sources = [test, root / "tests/integration/test_research_agent_core.py",
           Path("frontend/src/ResearchConversation.tsx"), Path("frontend/dist/index.html"),
           *Path("frontend/dist/assets").glob("*"), *(root / "src/rpb/adapters").glob("research*.py"),
           *(root / "src/rpb/modules/research").rglob("*.py")]
def snapshot(name):
    (run / name).write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(sources)
    }, indent=2))
snapshot("baseline.json")
env = os.environ.copy()
env["AGENT_BROWSER_EVIDENCE"] = str(run)
if sys.argv[2] == "lint":
    command = ["backend/.venv/bin/ruff", "check", str(test)]
else:
    command = ["backend/.venv/bin/python", "scripts/run_storage_tests.py", "--postgres-bin",
               "/private/tmp/rpb-k3-toml-pg17-clean/bin", "--pgvector"]
    env["PYTEST_ADDOPTS"] = f"-k '{sys.argv[2]}' --junitxml={run}/tests.xml"
with (run / "run.log").open("x") as stream:
    code = subprocess.call(command, env=env, stdout=stream, stderr=subprocess.STDOUT)
snapshot("after.json")
(run / "run.json").write_text(json.dumps({"command": command, "PYTEST_ADDOPTS": env.get("PYTEST_ADDOPTS"), "exit_code": code}))
for name, options in (("run.log", ["--log"]), ("tests.xml", [])):
    path = run / name
    if path.exists():
        args = ["python3", "scripts/delivery_summary.py", str(path), *options,
                "--exit-code", str(code), "--chars", "1600"]
        out = subprocess.run(args, capture_output=True, text=True)
        (run / (name + ".json")).write_text(out.stdout)
        if not options or not (run / "tests.xml").exists():
            print(out.stdout)
        if out.stderr:
            print(out.stderr)
sys.exit(code)
