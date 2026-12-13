#!/usr/bin/env python3
"""Shared run queue for worker.sh. queue.txt holds 'robot pose mode' per line; claimed/done in side files.
usage: queue.py init <queue> <robot> <poses_yaml> [poses...]  |  claim <queue> <robot>  |  done <queue> <line>"""
import sys
import yaml
from pathlib import Path

cmd, q = sys.argv[1], Path(sys.argv[2])
claimed, done = Path(str(q) + '.claimed'), Path(str(q) + '.done')
if cmd == 'init':
    robot, poses_yaml, only = sys.argv[3], sys.argv[4], sys.argv[5:]
    names = [p['name'] for p in yaml.safe_load(open(poses_yaml))]
    names = [n for n in names if not only or n in only]
    with open(q, 'a') as f:
        for n in names:
            for m in ('stpik', 'ip', 'wt'):
                f.write(f'{robot} {n} {m}\n')
elif cmd == 'claim':
    robot = sys.argv[3]
    taken = set(claimed.read_text().splitlines()) if claimed.exists() else set()
    for line in q.read_text().splitlines():
        if line.startswith(robot + ' ') and line not in taken:
            with open(claimed, 'a') as f:
                f.write(line + '\n')
            print(line)
            break
elif cmd == 'done':
    with open(done, 'a') as f:
        f.write(sys.argv[3] + '\n')
