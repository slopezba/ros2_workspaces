#!/usr/bin/env bash
# One worker per launcher environment. Queue locking is inside queue.py.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=${BIMANUAL_EXPERIMENTS_ROOT:-/home/cirtesu/Documents/claude-remote/experiments}
S="$ROOT/bimanual_hold/scripts"
K=$((ROS_DOMAIN_ID - 77))
export CIRTESUB_REPLICA=$K PIN_PLANNER=1 BIMANUAL_EXPERIMENTS_ROOT="$ROOT"
unset ROS_LOCALHOST_ONLY CYCLONEDDS_URI
Q="$EXP_RUN_ID/queue.txt"
RT=
started=0
cleanup() {
    if [ -n "$RT" ]; then kill "$RT" 2>/dev/null || true; fi
    bash "$S/stop_replica.sh" "$K" || true
}
trap cleanup EXIT
trap 'exit 130' INT TERM
python3 "$HERE/queue.py" init "$Q" --preset "${1:-smoke}" || exit 1
source "$S/env.sh"
# CPU affinity can be overridden on machines with different CPU layouts.
CPU=${LOCAL_RECOVERY_CPUS:-16-31}
start() {
    cleanup
    timeout 1200 bash "${LOCAL_RECOVERY_START_CART:-$ROOT/cartesian_dt_16-04/start_cart.sh}" "$K" 150.0 60.0 || return 1
    python3 "$HERE/enable_disturbance.py" "$EXP_ENV_DIR/disturbance_controller.yaml" || return 1
    bash "$S/check_replica.sh" "$K" | grep -q "r$K OK" || return 1
    taskset -c "$CPU" python3 "$S/rt_monitor.py" "$EXP_ENV_DIR/rt.jsonl" 5 &
    RT=$!
}
while true; do
    T=$(python3 "$HERE/queue.py" claim "$Q") || exit 1
    [ -n "$T" ] || break
    LAB=$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["label"])' "$T")
    if [ "$started" = 0 ] || ! bash "$S/check_replica.sh" "$K" | grep -q "r$K OK"; then
        if start; then started=1; else started=0; fi
    fi
    if [ "$started" = 1 ]; then
        taskset -c "$CPU" timeout --kill-after=90 1350 python3 "$HERE/run_trial.py" --trial "$T" --run-dir "$EXP_RUN_ID" > "$EXP_ENV_DIR/run_$LAB.log" 2>&1
        status=$?
        if [ "$status" != 0 ]; then
            started=0
            python3 "$HERE/run_trial.py" --trial "$T" --run-dir "$EXP_RUN_ID" --failure "Runner exit $status"
        fi
    else
        python3 "$HERE/run_trial.py" --trial "$T" --run-dir "$EXP_RUN_ID" --failure "Replica startup failed"
    fi
    if [ -s "$EXP_RUN_ID/results/$LAB/trial.json" ]; then
        if python3 -c 'import json,sys; sys.exit(0 if "error" in json.load(open(sys.argv[1])) else 1)' "$EXP_RUN_ID/results/$LAB/trial.json"; then
            started=0
        fi
        python3 "$HERE/queue.py" done "$Q" "$T" || exit 1
    else
        exit 1
    fi
done
