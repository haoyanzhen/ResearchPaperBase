import subprocess as sp,sys,json,base64,os,re
from pathlib import Path
r=Path(__file__).resolve().parent
s=r.parent/'review30'
out=r/sys.argv[1]/'capture'
out.mkdir(mode=0o700)
proto=(r.parent/'linux16/restore.py').read_text()
original=json.loads((s/'original-outline.json').read_text())
original.pop('confirmations',None)
code=proto.split('   from rpb.adapters.knowledge_tables import versions')[0]
code+='  original='+repr(original)+'\n'
code+='\n'.join('  '+line for line in (r/'experiment.py').read_text().splitlines())+'\n'
code+='  engine.dispose()\n finally:\n'+proto.split('  engine.dispose()\n finally:\n')[-1]
compile(code,'isolated','exec')
cmd="""set -eu;cd ~/.local/share/rpb-member-1212; repo=$(readlink -f app/repo)
(cd "$repo/..";sha256sum --quiet -c release.sha256;sha256sum release.sha256|grep ^f08226aeb9d87c4dbecc3e0f08628b905f39c21b1ff118caf8cab27b87e9b566)
export PYTHONPATH="$repo/backend/src:$repo/scripts" RPB_MEMBER_QWEN=1 RPB_EMBEDDING_PYTHON="$repo/embedding-runtime/.venv/bin/python" RPB_EMBEDDING_MODEL_DIR="$PWD/models/multilingual-e5-base"
venv/bin/python -u - after30 2dfc438b-2bb1-42ba-ac02-611a4f7c8599"""
with sp.Popen('ssh -o BatchMode=yes -o PreferredAuthentications=publickey -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no -o StrictHostKeyChecking=yes -o ConnectTimeout=12 hyz@192.168.252.143'.split()+[cmd],stdin=sp.PIPE,stdout=sp.PIPE) as p:
    p.stdin.write(code.encode());p.stdin.close()
    for line in p.stdout:
        if line.startswith(b'ARCHIVE '):
            _,name,b=line.split(maxsplit=2)
            assert re.fullmatch(rb'(write|audit)\.(wire.json|request.json|sse|response.json|txt)',name)
            (out/name.decode()).write_bytes(base64.b64decode(b.strip(),validate=True))
        else:print(line.decode().strip(),flush=True)
    sys.exit(p.wait())
