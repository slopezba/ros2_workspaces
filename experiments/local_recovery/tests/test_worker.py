"""Exercise the actual worker and queue without ROS, DDS, or hardware."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def executable(path, text):
    path.write_text(text)
    path.chmod(0o755)


@pytest.fixture
def fake_worker(tmp_path):
    root = tmp_path / "reference experiments"
    scripts = root / "bimanual_hold" / "scripts"
    scripts.mkdir(parents=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    run = tmp_path / "run"
    env_dir = run / "env_0"
    env_dir.mkdir(parents=True)
    events = tmp_path / "events"
    setup = scripts / "setup.bash"
    setup.write_text('printf "setup:%s\\n" "$AMENT_TRACE_SETUP_FILES" >> "$TEST_EVENTS"\n')
    (scripts / "env.sh").write_text(
        f'source {shlex.quote(str(setup))}\n'
        'if [ "${TEST_FAIL_SOURCE:-0}" = 1 ]; then exit 19; fi\n'
    )
    start = root / "start_cart.sh"
    executable(start, '#!/bin/bash\n'
               f'source {shlex.quote(str(scripts / "env.sh"))}\n'
               'echo "start:$SURA_DISTURBANCE_ENABLED" >> "$TEST_EVENTS"\n'
               'exit "${TEST_START_STATUS:-0}"\n')
    executable(scripts / "stop_replica.sh", '#!/bin/bash\necho stop >> "$TEST_EVENTS"\n')
    executable(scripts / "check_replica.sh", '#!/bin/bash\necho "r$1 OK"\n')
    (scripts / "rt_monitor.py").write_text("import time\nwhile True: time.sleep(1)\n")
    executable(bin_dir / "taskset", '#!/bin/bash\n'
               'if [ "${TEST_FAIL_AFFINITY:-0}" = 1 ]; then exit 24; fi\n'
               'shift 2\nexec "$@"\n')
    # Use the real queue and failure-recording entry point. Stub only ROS work.
    executable(bin_dir / "python3", f'''#!/bin/bash
case "$1" in
    */check_disturbance.py)
        echo check >> "$TEST_EVENTS"
        if [ "${{TEST_FAIL_CHECK:-0}}" = 1 ]; then
            echo "sura_bringup lacks SURA_DISTURBANCE_ENABLED support" >&2
            exit 25
        fi
        exit 0 ;;
    */enable_disturbance.py) echo unexpected_reload >> "$TEST_EVENTS"; exit 99 ;;
    */run_trial.py)
        if [[ " $* " != *" --failure "* ]]; then
            echo trial >> "$TEST_EVENTS"
            exec {shlex.quote(sys.executable)} -c 'import json,sys,pathlib
trial=json.loads(sys.argv[2])
path=pathlib.Path(sys.argv[4])/"results"/trial["label"]/"trial.json"
path.parent.mkdir(parents=True,exist_ok=True)
path.write_text(json.dumps({{"parameters":trial,"status":"success"}}))' "${{@:2}}"
        fi ;;
esac
exec {shlex.quote(sys.executable)} "$@"
''')
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}",
               BIMANUAL_EXPERIMENTS_ROOT=str(root), LOCAL_RECOVERY_START_CART=str(start),
               EXP_RUN_ID=str(run), EXP_ENV_DIR=str(env_dir), ROS_DOMAIN_ID="77",
               LOCAL_RECOVERY_CPUS="0", TEST_EVENTS=str(events))
    env.pop("AMENT_TRACE_SETUP_FILES", None)
    env.pop("SURA_DISTURBANCE_ENABLED", None)
    # Leave only one real queue item outstanding, so the complete worker
    # lifecycle can be tested quickly without replacing the queue implementation.
    queue = run / "queue.txt"
    subprocess.run([sys.executable, str(SCRIPTS/"queue.py"), "init", str(queue)], check=True)
    lines = queue.read_text().splitlines()
    queue.with_suffix(".done").write_text("\n".join(lines[1:]) + "\n")
    label = json.loads(lines[0])["label"]
    return env, events, run / "results" / label / "trial.json", env_dir / "worker.log", queue


def invoke(env):
    # Explicitly inherit strict options to reproduce the original bug.
    return subprocess.run(["bash", "-ue", str(SCRIPTS/"worker.sh"), "smoke"],
                          env=env, text=True, capture_output=True, timeout=20)


def test_worker_sources_ros_without_nounset(fake_worker):
    env, events, result, _, queue = fake_worker
    completed = invoke(env)
    assert completed.returncode == 0, completed.stderr
    assert json.loads(result.read_text())["status"] == "success"
    assert events.read_text().splitlines() == ["setup:", "stop", "setup:", "start:1", "check", "trial", "stop"]
    assert len(queue.with_suffix(".done").read_text().splitlines()) == 45


@pytest.mark.parametrize("failure, status, step", [
    ("TEST_START_STATUS", 23, "start_cart"),
    ("TEST_FAIL_SOURCE", 19, "source"),
    ("TEST_FAIL_AFFINITY", 24, "CPU affinity check"),
    ("TEST_FAIL_CHECK", 25, "check_disturbance"),
])
def test_worker_startup_failure(fake_worker, failure, status, step):
    env, events, result, log, queue = fake_worker
    env[failure] = str(status) if failure == "TEST_START_STATUS" else "1"
    completed = invoke(env)
    assert completed.returncode == status, completed.stderr
    error = json.loads(result.read_text())["error"]
    assert step in error and f"exit {status}" in error
    assert error in log.read_text() and error in completed.stderr
    if failure == "TEST_FAIL_CHECK":
        assert "SURA_DISTURBANCE_ENABLED support" in error
    assert "trial" not in events.read_text().splitlines()
    if failure not in ("TEST_START_STATUS", "TEST_FAIL_CHECK"):
        assert "stop" not in events.read_text().splitlines()
    else:
        assert events.read_text().splitlines().count("stop") == 2
    assert len(queue.with_suffix(".done").read_text().splitlines()) == 45

def test_missing_domain_is_reported(fake_worker):
    env, events, result, log, _ = fake_worker
    env.pop("ROS_DOMAIN_ID")
    completed = invoke(env)
    assert completed.returncode == 2
    assert "ROS_DOMAIN_ID" in completed.stderr and "exit 2" in log.read_text()
    assert not result.exists() and not events.exists()

def test_worker_exports_flag_and_checks_without_reload(fake_worker):
    env, events, result, _, _ = fake_worker
    env["SURA_DISTURBANCE_ENABLED"] = "0"
    completed = invoke(env)
    assert completed.returncode == 0, completed.stderr
    steps = events.read_text().splitlines()
    assert steps.index("start:1") < steps.index("check") < steps.index("trial")
    assert "unexpected_reload" not in steps
    assert json.loads(result.read_text())["status"] == "success"
