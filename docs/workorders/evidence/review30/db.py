from pathlib import Path
import subprocess as s, os, sys, json
d=Path(__file__).resolve().parent/sys.argv[1]
d.mkdir()
cmd=['backend/.venv/bin/python','scripts/run_storage_tests.py','--postgres-bin','/private/tmp/rpb-q23-db/bin','--pgvector']
opts=f"-k '{sys.argv[2]}' --junitxml={d}/tests.xml"
with (d/'run.log').open('w') as f:
 code=s.call(cmd,env=dict(os.environ,PYTEST_ADDOPTS=opts),stdout=f,stderr=s.STDOUT)
(d/'run.json').write_text(json.dumps(dict(command=cmd,PYTEST_ADDOPTS=opts,exit_code=code)))
for name,flags in [('run.log',['--log']),('tests.xml',[])]:
 if (d/name).exists():
  (d/(name+'.json')).write_bytes(s.run(['python3','scripts/delivery_summary.py',str(d/name),*flags,'--exit-code',str(code),'--chars','1600'],capture_output=True).stdout)
print(code)
sys.exit(code)
