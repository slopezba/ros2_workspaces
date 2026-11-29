"""Machine profile and resource helpers shared by the tools."""
import os
import shutil
import socket
import subprocess
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
SIM_PROCESSES = ('stonefish_simulator', 'stonefish_net_simulator')


def load_profile():
    host = socket.gethostname()
    path = REPO / 'machines' / f'{host}.yaml'
    if not path.exists():
        raise SystemExit(
            f'No profile for "{host}". Measure it (nproc, free, nvidia-smi) and create {path}.')
    profile = yaml.safe_load(path.read_text())
    profile['host'] = host
    profile['workspace'] = Path(profile['workspace']).expanduser()
    return profile


def ram_available_gb():
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'):
            return int(line.split()[1]) / 1024 ** 2
    raise RuntimeError('MemAvailable not found')


def gpu_stats():
    """Return {util, used_gb, free_gb, name} of the first NVIDIA GPU, or None."""
    try:
        out = subprocess.check_output(
            ['nvidia-smi', '--query-gpu=utilization.gpu,memory.used,memory.free,name',
             '--format=csv,noheader,nounits'], text=True, timeout=10)
        util, used, free, name = [v.strip() for v in out.splitlines()[0].split(',')]
        return {'util': float(util), 'used_gb': float(used) / 1024,
                'free_gb': float(free) / 1024, 'name': name}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def disk_free_gb(path):
    path = Path(path)
    while not path.exists():
        path = path.parent
    return shutil.disk_usage(path).free / 1024 ** 3


def running_simulations():
    """PIDs and names of Stonefish simulators running on this machine."""
    found = []
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            argv0 = (proc / 'cmdline').read_bytes().split(b'\0')[0].decode(errors='replace')
        except OSError:
            continue
        if os.path.basename(argv0) in SIM_PROCESSES:
            found.append((int(proc.name), os.path.basename(argv0)))
    return found


def clean_env(**extra):
    """Minimal environment, so that ~/.bashrc workspaces do not leak in."""
    keep = ('HOME', 'USER', 'LANG', 'TERM', 'DISPLAY', 'XAUTHORITY', 'XDG_RUNTIME_DIR')
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env['PATH'] = '/usr/local/bin:/usr/bin:/bin'
    env.update(extra)
    return env
