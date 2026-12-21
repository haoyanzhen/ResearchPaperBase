"""Resume R18 free/strict with a standard DashScope key, stopping on first failure."""
import fcntl
import json
import sys
from functools import partial
from unittest.mock import patch

import live


def pending():
    model = live.client.QWEN
    for key, case in live.cases.items():
        for arm in ('free', 'strict'):
            path = live.D/'results'/model/arm/(key+'.json')
            if not path.exists():
                yield model,key,arm
                continue
            r = json.loads(path.read_text())
            if (r['model'],r['key'],r['arm'],r['question']) != (model,key,arm,case['question']) or not r['answer'].strip():
                raise ValueError(f'Invalid existing result: {path}')
            for n,x,y in r['refs']:
                if not (1<=n<=len(case['docs']) and 0<=x<y<=len(case['docs'][n-1])):
                    raise ValueError(f'Invalid reference: {path}')


def main():
    with (live.D/'qwen.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        jobs=list(pending())
        print('R18 Qwen4-Max remaining',len(jobs),'of 62')
        standard=partial(live.client.request,dashscope=True)
        with patch.object(live.client,'request',standard), patch.object(live,'Provider',live.compare.Provider):
            for job in jobs:
                if not live.run(job):
                    return 1
        return 0


if __name__=='__main__':
    sys.exit(main())
