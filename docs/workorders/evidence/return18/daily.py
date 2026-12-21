"""Resume only the fixed Gemini R18 experiment. One process, 20 requests per Pacific day."""
import fcntl
import json
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import live

MODEL = 'gemini-4-hydrogen'


def today():
    return datetime.now(ZoneInfo('America/Los_Angeles')).date().isoformat()


class Budget:
    def __init__(self, folder, request, interval=16):
        self.path = folder / (today() + '.requests')
        self.used = len(self.path.read_text().splitlines()) if self.path.exists() else 0
        self.request = request
        self.interval = interval
        self.deadline = 0
        self.marker = self.path.with_suffix('.stopped')
        self.blocked = self.marker.exists()

    def stop(self):
        self.marker.touch()
        self.blocked = True

    def __call__(self, model, body):
        if model != MODEL or body['model'] != MODEL:
            raise ValueError('Unexpected model')
        if self.blocked or self.used >= 20 or today() != self.path.stem:
            raise live.client.RemoteError('Daily stop')
        time.sleep(max(0, self.deadline-time.monotonic()))
        if today() != self.path.stem:
            raise live.client.RemoteError('Pacific date changed')
        with self.path.open('a') as f:
            print(time.time_ns(), file=f)
        self.used += 1
        self.deadline = time.monotonic()+self.interval
        try:
            return self.request(model, body)
        except live.client.RemoteError as e:
            self.stop()
            print('Provider stopped:', e, flush=True)
            raise live.client.RemoteError('Provider stop') from e


def pending():
    for k,c in live.cases.items():
        for level in live.arms:
            file = live.D/'results'/MODEL/level/(k+'.json')
            if not file.exists():
                yield (MODEL,k,level)
                continue
            r = json.loads(file.read_text())
            if (r['key'],r['arm'],r['model'],r['question']) != (k,level,MODEL,c['question']) or not r['answer'].strip():
                raise ValueError(f'Check {file}')
            for n,x,y in r['refs']:
                if not (1<=n<=len(c['docs']) and 0<=x<y<=len(c['docs'][n-1])):
                    raise ValueError(f'Invalid source {file}')


def resume(budget):
    jobs = list(pending())
    print('Remaining',len(jobs),'of 62')
    for job in jobs:
        if budget.blocked or budget.used + (6 if job[2]=='strict' else 2)>20:
            break
        if not live.run(job):
            budget.stop()
            print('Incomplete',job,'stop for today')
            return 1
    print('Remaining',len(list(pending())),'of 62. Requests attempted today',budget.used)
    return 0


def main():
    if sys.argv[1:]==['--status']:
        jobs=list(pending())
        print({l:31-sum(j[2]==l for j in jobs) for l in live.arms},'remaining',len(jobs))
        return 0
    if sys.argv[1:]!=['--resume']:
        raise SystemExit('Specify --status or --resume')
    folder = live.D/'daily-budget'
    folder.mkdir(exist_ok=True)
    with (folder/'lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        budget = Budget(folder,live.real_request)
        live.real_request=budget
        live.client.request=live.tracked
        live.compare.generate=live.generate
        return resume(budget)


if __name__=='__main__':
    sys.exit(main())
