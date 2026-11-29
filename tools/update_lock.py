#!/usr/bin/env python3
"""Pin the pushed commits of <workspace>/src into the .lock.repos file."""
import argparse
import subprocess
import sys

import yaml

import common

LOCK = common.REPO / 'cirtesub_sim' / 'cirtesub_sim.lock.repos'
NO_PUSH = {'bluerov_stonefish'}  # no push access: keep the previously locked commit


def git(path, *args):
    return subprocess.check_output(['git', '-C', str(path), *args], text=True).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true', help='print instead of writing')
    args = parser.parse_args()
    src = common.load_profile()['workspace'] / 'src'
    old_text = LOCK.read_text()
    old = yaml.safe_load(old_text)['repositories']
    new = yaml.safe_load(subprocess.check_output(
        ['vcs', 'export', '--exact', str(src)], text=True))['repositories']

    errors = []
    for name, entry in new.items():
        path = src / name
        if git(path, 'branch', '-r', '--contains', 'HEAD'):
            continue
        if name in NO_PUSH and name in old:
            print(f'warning: {name} has unpushed commits; keeping {old[name]["version"][:9]}',
                  file=sys.stderr)
            new[name] = old[name]
        else:
            errors.append(f'{name}: HEAD is not on any remote branch (push it first)')
    errors += [f'{name}: in the lock but missing from src' for name in old.keys() - new.keys()]
    if errors:
        raise SystemExit('\n'.join(errors))

    header = ''.join(l for l in old_text.splitlines(True) if l.startswith('#'))
    text = header + yaml.safe_dump({'repositories': new}, sort_keys=True,
                                   default_flow_style=False)
    if args.dry_run:
        changed = [n for n in new if old.get(n) != new[n]]
        print(f'{len(new)} repositories, changed: {changed or "none"}')
    else:
        LOCK.write_text(text)
        print(f'Written {LOCK}')


if __name__ == '__main__':
    main()
