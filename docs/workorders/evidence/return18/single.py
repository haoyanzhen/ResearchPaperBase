"""Run one explicitly selected interactive trial."""
import fcntl
import sys
from unittest.mock import patch

import live


def main(key,level):
    if not sys.stdin.isatty():
        raise SystemExit('Requires interactive selection')
    if level not in ('free','strict') or key not in live.cases:
        raise SystemExit('Unknown question or level')
    with (live.D/'qwen.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with patch.object(live,'Provider',live.compare.Provider):
            return int(not live.run((live.client.QWEN,key,level)))


if __name__=='__main__':
    sys.exit(main(*sys.argv[1:]))
