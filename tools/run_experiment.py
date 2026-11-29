#!/usr/bin/env python3
"""Run an experiment: N isolated simulation environments in tmux.

  run_experiment.py start experiments/<name> [--dry-run]
  run_experiment.py status
  run_experiment.py stop <name>
"""
import argparse
import csv
import datetime as dt
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path

import yaml

import common

DATA = Path.home() / 'experiments_data'
SAMPLE_S = 10
# Without multicast on loopback, Cyclone DDS runs out of participant indexes.
CYCLONE = ('<CycloneDDS><Domain><Discovery><ParticipantIndex>auto</ParticipantIndex>'
           '<MaxAutoParticipantIndex>120</MaxAutoParticipantIndex>'
           '</Discovery></Domain></CycloneDDS>')


def tmux(*args, check=True):
    # Own tmux server, so sessions never inherit the user's shell environment.
    return subprocess.run(['tmux', '-L', 'experiments', *args], check=check,
                          capture_output=True, text=True, env=common.clean_env())


def sessions():
    result = tmux('list-sessions', '-F', '#{session_name}', check=False)
    return result.stdout.split() if result.returncode == 0 else []


def load_experiment(folder):
    folder = Path(folder).resolve()
    experiment = yaml.safe_load((folder / 'experiment.yaml').read_text())
    if not re.fullmatch(r'[A-Za-z0-9_-]+', str(experiment.get('name', ''))):
        raise SystemExit('name must use only letters, digits, "-" and "_"')
    return experiment


def check(experiment, profile):
    problems = []
    envs = experiment['envs']
    first = experiment['base_domain_id']
    domains = range(first, first + envs)
    if envs < 1 or envs > profile['max_envs']:
        problems.append(f'envs={envs}, profile allows 1..{profile["max_envs"]}')
    if domains and (first < 1 or domains[-1] > 99):
        problems.append('domain ids must stay within 1..99 (100 is the interactive one)')
    if not (profile['workspace'] / 'install' / 'setup.bash').exists():
        problems.append('workspace is not built')
    if any(s.startswith(f'exp_{experiment["name"]}_') for s in sessions()):
        problems.append('this experiment is already running')
    if common.running_simulations() and not any(s.startswith('exp_') for s in sessions()):
        problems.append(f'another simulation is running: {common.running_simulations()}')
    reserve, per_env = profile['reserve'], profile['per_env']
    ram = common.ram_available_gb()
    need_ram = reserve['ram_gb'] + envs * per_env['ram_gb']
    if ram < need_ram:
        problems.append(f'RAM: {ram:.1f} GB available, {need_ram:.1f} needed')
    gpu = common.gpu_stats()
    need_vram = reserve['vram_gb'] + envs * per_env['vram_gb']
    if gpu is None:
        problems.append('nvidia-smi gives no GPU data')
    elif gpu['free_gb'] < need_vram:
        problems.append(f'VRAM: {gpu["free_gb"]:.1f} GB free, {need_vram:.1f} needed')
    disk = common.disk_free_gb(DATA)
    if disk < reserve['disk_gb']:
        problems.append(f'disk: {disk:.0f} GB free, {reserve["disk_gb"]} needed')
    return problems


def window_script(experiment, profile, run_dir, env_index, name, delay, command):
    env_dir = run_dir / f'env_{env_index}'
    exports = {
        'DISPLAY': profile['display'],
        'ROS_DOMAIN_ID': experiment['base_domain_id'] + env_index,
        'ROS_LOCALHOST_ONLY': 1,
        'RMW_IMPLEMENTATION': profile['rmw'],
        'CYCLONEDDS_URI': CYCLONE,
        'ROS_LOG_DIR': env_dir / 'ros_log',
        'RCUTILS_COLORIZED_OUTPUT': 0,
        'EXP_RUN_ID': run_dir,
        'EXP_ENV_DIR': env_dir,
    }
    lines = ['#!/usr/bin/env bash',
             f'source {shlex.quote(profile["ros_setup"])}',
             f'source {shlex.quote(str(profile["workspace"] / "install" / "setup.bash"))}']
    lines += [f'export {k}={shlex.quote(str(v))}' for k, v in exports.items()]
    log = shlex.quote(str(env_dir / f'{name}.log'))
    exit_file = shlex.quote(str(env_dir / f'{name}.exit'))
    lines += ["trap : INT",
              f'sleep {int(delay)} && {command} > >(tee -i {log}) 2>&1',
              f'echo $? > {exit_file}']
    return '\n'.join(lines) + '\n'


def window_plan(experiment):
    plan = [(p['name'], p.get('delay_s', 0), p['command']) for p in experiment['processes']]
    record = experiment.get('record')
    if record:
        plan.append(('record', record.get('delay_s', 0),
                     'ros2 bag record -o "$EXP_ENV_DIR/bag" ' + shlex.join(record['topics'])))
    return plan


def start(folder, dry_run):
    experiment = load_experiment(folder)
    profile = common.load_profile()
    stamp = dt.datetime.now().strftime('%Y%m%d-%H%M%S')
    run_dir = DATA / experiment['name'] / stamp
    problems = check(experiment, profile)
    print(f'{experiment["name"]} on {profile["host"]}: {experiment["envs"]} env(s), '
          f'{experiment["duration_min"]} min -> {run_dir}')
    for i in range(experiment['envs']):
        print(f'  env_{i}: ROS_DOMAIN_ID={experiment["base_domain_id"] + i}')
        for name, delay, command in window_plan(experiment):
            print(f'    {name} (+{delay}s): {command}')
    for problem in problems:
        print(f'PROBLEM: {problem}')
    if dry_run or problems:
        return 1 if problems else 0

    run_dir.mkdir(parents=True)
    src = profile['workspace'] / 'src'
    (run_dir / 'repos.lock.repos').write_text(
        subprocess.check_output(['vcs', 'export', '--exact', str(src)], text=True))
    dirty = [d.name for d in sorted(src.iterdir()) if (d / '.git').exists() and
             subprocess.check_output(['git', '-C', str(d), 'status', '--porcelain'])]
    gpu = common.gpu_stats()
    version = subprocess.run(['pkg-config', '--modversion', 'stonefish'],
                             capture_output=True, text=True).stdout.strip()
    (run_dir / 'meta.yaml').write_text(yaml.safe_dump({
        'host': profile['host'], 'start': stamp, 'gpu': gpu['name'],
        'stonefish': version or 'unknown', 'uncommitted_repos': dirty,
        'experiment': experiment}, sort_keys=False))
    if dirty:
        print(f'WARNING: uncommitted changes in {dirty}')

    for i in range(experiment['envs']):
        if i:
            time.sleep(experiment.get('env_start_gap_s', 0))
        session = f'exp_{experiment["name"]}_{i}'
        (run_dir / f'env_{i}').mkdir()
        for n, (name, delay, command) in enumerate(window_plan(experiment)):
            script = run_dir / f'env_{i}' / f'{name}.sh'
            script.write_text(window_script(experiment, profile, run_dir, i, name,
                                            delay, command))
            where = (['new-session', '-d', '-s', session] if n == 0
                     else ['new-window', '-d', '-t', session])
            tmux(*where, '-n', name, shlex.join(['bash', '--noprofile', '--norc', str(script)]))

    monitor_cmd = shlex.join([sys.executable, str(Path(__file__).resolve()),
                              'monitor', str(run_dir)])
    tmux('new-session', '-d', '-s', f'exp_{experiment["name"]}_monitor',
         f'{monitor_cmd} > {shlex.quote(str(run_dir / "monitor.log"))} 2>&1')
    print(f'Started. Watch with: tmux -L experiments attach -t exp_{experiment["name"]}_0')
    return 0


def run_processes(run_dir):
    marker = f'EXP_RUN_ID={run_dir}'.encode()
    pids = []
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if marker in (proc / 'environ').read_bytes().split(b'\0'):
                pids.append(int(proc.name))
        except OSError:
            continue
    return pids


def wait_gone(run_dir, seconds):
    end = time.time() + seconds
    while run_processes(run_dir) and time.time() < end:
        time.sleep(1)
    return not run_processes(run_dir)


def stop(name, own_monitor=False):
    runs = sorted((DATA / name).glob('*/meta.yaml'))
    if not runs:
        raise SystemExit(f'No runs of "{name}"')
    run_dir = runs[-1].parent
    envs = [s for s in sessions()
            if re.fullmatch(rf'exp_{re.escape(name)}_\d+', s)]
    # The recorder goes first so the bag is closed properly.
    for session in envs:
        tmux('send-keys', '-t', f'{session}:record', 'C-c', check=False)
    time.sleep(5 if envs else 0)
    for session in envs:
        windows = tmux('list-windows', '-t', session, '-F', '#{window_name}', check=False)
        for window in windows.stdout.split():
            tmux('send-keys', '-t', f'{session}:{window}', 'C-c', check=False)
    for sig in (signal.SIGTERM, signal.SIGKILL):
        if wait_gone(run_dir, 20):
            break
        for pid in run_processes(run_dir):
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                pass
    for session in envs:
        tmux('kill-session', '-t', session, check=False)
    if not own_monitor:
        tmux('kill-session', '-t', f'exp_{name}_monitor', check=False)
    print(f'Stopped {name}. Data in {run_dir}')


def monitor(run_dir):
    run_dir = Path(run_dir)
    meta = yaml.safe_load((run_dir / 'meta.yaml').read_text())
    experiment = meta['experiment']
    reserve = common.load_profile()['reserve']
    end = time.time() + experiment['duration_min'] * 60
    reported = set()
    reason = 'duration reached'
    with open(run_dir / 'resources.csv', 'w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['time', 'load_1min', 'ram_available_gb', 'gpu_util_pct',
                         'vram_used_gb', 'disk_free_gb'])
        while time.time() < end:
            gpu = common.gpu_stats() or {'util': '', 'used_gb': ''}
            disk = common.disk_free_gb(run_dir)
            writer.writerow([dt.datetime.now().isoformat(timespec='seconds'),
                             os.getloadavg()[0], round(common.ram_available_gb(), 2),
                             gpu['util'], gpu['used_gb'], round(disk, 1)])
            stream.flush()
            for exit_file in run_dir.glob('env_*/*.exit'):
                if exit_file not in reported:
                    reported.add(exit_file)
                    print(f'process ended early: {exit_file} -> {exit_file.read_text().strip()}',
                          flush=True)
            if disk < reserve['disk_gb']:
                reason = 'disk below reserve'
                break
            time.sleep(min(SAMPLE_S, max(0, end - time.time())))
    print(f'stopping: {reason}', flush=True)
    stop(experiment['name'], own_monitor=True)


def status():
    active = [s for s in sessions() if s.startswith('exp_')]
    print('\n'.join(active) or 'No experiments running.')
    for csv_file in DATA.glob('*/*/resources.csv'):
        name = csv_file.parent.parent.name
        if f'exp_{name}_monitor' in active and time.time() - csv_file.stat().st_mtime < 60:
            lines = csv_file.read_text().splitlines()
            print(f'{csv_file.parent}\n  {lines[0]}\n  {lines[-1]}')
            for exit_file in csv_file.parent.glob('env_*/*.exit'):
                print(f'  ended: {exit_file.parent.name}/{exit_file.stem}')


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='action', required=True)
    p = sub.add_parser('start')
    p.add_argument('folder')
    p.add_argument('--dry-run', action='store_true')
    sub.add_parser('status')
    sub.add_parser('stop').add_argument('name')
    sub.add_parser('monitor').add_argument('run_dir')
    args = parser.parse_args()
    if args.action == 'start':
        return start(args.folder, args.dry_run)
    if args.action == 'stop':
        stop(args.name)
    elif args.action == 'monitor':
        monitor(args.run_dir)
    else:
        status()
    return 0


if __name__ == '__main__':
    sys.exit(main())
