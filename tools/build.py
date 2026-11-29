#!/usr/bin/env python3
"""colcon build limited to what this machine can take.

Extra colcon arguments go after "--", e.g. build.py -- --packages-select sura_msgs
"""
import argparse
import os
import shlex
import subprocess
import sys

import common


def plan_jobs(profile, forced=None):
    cpus = os.cpu_count()
    ram = common.ram_available_gb()
    limits = profile['build']
    total = max(1, min(cpus - 4, int(ram // 2),
                       limits['max_parallel_workers'] * limits['max_make_jobs']))
    if forced:
        total = forced
    workers = max(1, min(limits['max_parallel_workers'], total))
    make_jobs = max(1, min(limits['max_make_jobs'], total // workers))
    return workers, make_jobs, max(1, cpus - 4), ram


def main():
    argv = sys.argv[1:]
    extra = []
    if '--' in argv:
        extra = argv[argv.index('--') + 1:]
        argv = argv[:argv.index('--')]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=int, help='total compile jobs (overrides the formula)')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)

    profile = common.load_profile()
    workers, make_jobs, load, ram = plan_jobs(profile, args.jobs)
    command = ['colcon', 'build', '--symlink-install',
               '--parallel-workers', str(workers), *extra]
    makeflags = f'-j{make_jobs} -l{load}'
    script = (f'source {shlex.quote(profile["ros_setup"])} && '
              f'cd {shlex.quote(str(profile["workspace"]))} && '
              f'MAKEFLAGS={shlex.quote(makeflags)} {shlex.join(command)}')

    print(f'{profile["host"]}: {os.cpu_count()} threads, {ram:.1f} GB RAM available')
    print(f'MAKEFLAGS="{makeflags}" {shlex.join(command)}')
    running = common.running_simulations()
    if running:
        print(f'Simulation running: {running}')
    if args.dry_run:
        return 0
    if running:
        print('Not building while a test is running.')
        return 1
    code = subprocess.call(['bash', '--noprofile', '--norc', '-c', script],
                           env=common.clean_env())
    if code:
        print(f'Build failed ({code}). If it ran out of memory, retry with '
              f'--jobs {max(1, workers * make_jobs // 2)} and note it in the profile.')
    return code


if __name__ == '__main__':
    sys.exit(main())
