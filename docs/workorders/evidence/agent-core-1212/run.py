from pathlib import Path
import subprocess as s, sys,json
folder=Path('docs/workorders/evidence/agent-core-1212')/sys.argv[1]
folder.mkdir()
cmd=sys.argv[2:]
j='pytest' in cmd
if j: cmd.append('--junitxml='+str(folder/'tests.xml'))
log=folder/'run.log'
with log.open('w') as out:
 code=s.call(cmd,stdout=out,stderr=s.STDOUT)
(folder/'run.json').write_text(json.dumps(dict(command=cmd,exit_code=code)))
summary=s.run(['python3','scripts/delivery_summary.py',str(folder/'tests.xml' if j else log),*([] if j else ['--log']),'--exit-code',str(code),'--chars','1300'],capture_output=True).stdout
(folder/'summary.json').write_bytes(summary)
print(summary.decode())
sys.exit(code)
