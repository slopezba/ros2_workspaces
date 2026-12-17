#!/usr/bin/env bash
# One worker per launcher environment. Queue locking is inside queue.py.
# ROS/ament setup scripts expect unset variables to expand to empty strings.
# Keep nounset and errexit disabled for this shell and its reference scripts.
set +u
set +e
set -o pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=${BIMANUAL_EXPERIMENTS_ROOT:-/home/cirtesu/Documents/claude-remote/experiments}
S="$ROOT/bimanual_hold/scripts"
RT=
started=0
ever_started=0
replica_attempted=0
T=
LAB=
STEP="worker configuration"

log_error() {
    local message="worker: $1"
    printf '%s\n' "$message" >&2
    if [ -n "${EXP_ENV_DIR:-}" ]; then
        printf '%s\n' "$message" >> "$EXP_ENV_DIR/worker.log"
    fi
}

if [ -n "${EXP_ENV_DIR:-}" ]; then
    mkdir -p "$EXP_ENV_DIR" || {
        status=$?
        printf 'worker: cannot create EXP_ENV_DIR %s (exit %s)\n' "$EXP_ENV_DIR" "$status" >&2
        exit "$status"
    }
fi
if [ -z "${EXP_RUN_ID:-}" ] || [ -z "${EXP_ENV_DIR:-}" ]; then
    log_error "startup failed: EXP_RUN_ID and EXP_ENV_DIR are required (exit 2)"
    exit 2
fi
if [[ ! "${ROS_DOMAIN_ID:-}" =~ ^[0-9]+$ ]]; then
    log_error "startup failed: ROS_DOMAIN_ID must be an integer >= 77 (exit 2)"
    exit 2
fi
K=$((10#$ROS_DOMAIN_ID - 77))
if [ "$K" -lt 0 ]; then
    log_error "startup failed: ROS_DOMAIN_ID must be >= 77 (exit 2)"
    exit 2
fi
export CIRTESUB_REPLICA=$K PIN_PLANNER=1 BIMANUAL_EXPERIMENTS_ROOT="$ROOT"
unset ROS_LOCALHOST_ONLY CYCLONEDDS_URI
Q="$EXP_RUN_ID/queue.txt"
CPU=${LOCAL_RECOVERY_CPUS:-16-31}
PYTHON=$(command -v python3)
if [ -z "$PYTHON" ]; then
    log_error "startup failed: python3 not found (exit 127)"
    exit 127
fi

cleanup() {
    local status=0
    if [ -n "$RT" ]; then
        kill "$RT" 2>/dev/null || true
    fi
    if [ "$replica_attempted" = 1 ]; then
        # A partial start can leave processes running too.
        timeout --kill-after=10 60 bash "$S/stop_replica.sh" "$K" || status=$?
        if [ "$status" != 0 ]; then
            log_error "stop_replica failed (exit $status)"
        else
            replica_attempted=0
        fi
    fi
    if [ -n "$RT" ]; then
        # The reference stop script already gives the monitor time to exit.
        # Do not let an unresponsive monitor block worker cleanup.
        kill -KILL "$RT" 2>/dev/null || true
        wait "$RT" 2>/dev/null || true
        RT=
    fi
    return "$status"
}

record_failure() {
    "$PYTHON" "$HERE/run_trial.py" --trial "$T" --run-dir "$EXP_RUN_ID" --failure "$1"
}

finish_trial() {
    if [ ! -s "$EXP_RUN_ID/results/$LAB/trial.json" ]; then
        log_error "trial $LAB has no trial.json (exit 1)"
        return 1
    fi
    "$PYTHON" "$HERE/queue.py" done "$Q" "$T" || return $?
    T=
    LAB=
}

on_exit() {
    local status=$1
    trap - EXIT INT TERM
    set +u
    set +e
    # Covers a sourced script calling exit or an unexpected worker failure.
    if [ -n "$T" ]; then
        [ "$status" != 0 ] || status=1
        log_error "$STEP failed (exit $status) for $LAB"
        if [ -n "$LAB" ]; then
            if ! { record_failure "$STEP failed (exit $status)" && finish_trial; }; then
                log_error "could not record or complete failed trial $LAB"
            fi
        fi
    elif [ "$status" != 0 ]; then
        log_error "$STEP failed (exit $status)"
    fi
    cleanup
    exit "$status"
}
trap 'on_exit "$?"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

STEP="queue initialization"
"$PYTHON" "$HERE/queue.py" init "$Q" --preset "${1:-smoke}" || exit $?

claim() {
    STEP="queue claim"
    T=$("$PYTHON" "$HERE/queue.py" claim "$Q") || return $?
    if [ -n "$T" ]; then
        STEP="trial label extraction"
        LAB=$("$PYTHON" -c 'import json,sys; print(json.loads(sys.argv[1])["label"])' "$T") || return $?
    fi
}
# Claim before setup so startup failures can be associated with an actual trial.
claim || exit $?
[ -n "$T" ] || exit 0

STEP="source $S/env.sh"
set +u
if source "$S/env.sh"; then
    status=0
else
    status=$?
fi
# A sourced setup script may change shell options.
set +u
set +e
set -o pipefail
[ "$status" = 0 ] || exit "$status"

STEP="CPU affinity check (taskset -c $CPU)"
taskset -c "$CPU" true || exit $?

healthy() {
    local output
    output=$(timeout --kill-after=10 60 bash "$S/check_replica.sh" "$K") || return $?
    printf '%s\n' "$output"
    # Consume the complete output rather than terminating a pipe early with grep -q.
    grep -Fx "r$K OK" <<< "$output" >/dev/null
}

start() {
    STEP="stop previous replica"
    # Preserve the reference worker's initial stop, but only after setup succeeds.
    replica_attempted=1
    cleanup || return $?
    STEP="start_cart"
    export SURA_DISTURBANCE_ENABLED=1
    replica_attempted=1
    timeout --kill-after=30 1200 bash "${LOCAL_RECOVERY_START_CART:-$ROOT/cartesian_dt_16-04/start_cart.sh}" "$K" 150.0 60.0 || return $?
    STEP="check_disturbance (requires sura_bringup with SURA_DISTURBANCE_ENABLED support)"
    local check_output status
    check_output=$(timeout --kill-after=10 330 "$PYTHON" "$HERE/check_disturbance.py" 2>&1)
    status=$?
    if [ "$status" != 0 ]; then
        STEP="$STEP: $check_output"
        return "$status"
    fi
    printf '%s\n' "$check_output"
    STEP="replica health check"
    healthy || return $?
    STEP="start rt_monitor"
    taskset -c "$CPU" "$PYTHON" "$S/rt_monitor.py" "$EXP_ENV_DIR/rt.jsonl" 5 &
    RT=$!
    # Catch immediate import/taskset failures instead of silently losing monitoring.
    sleep 0.1
    if ! kill -0 "$RT" 2>/dev/null; then
        local status=0
        wait "$RT" || status=$?
        RT=
        [ "$status" != 0 ] || status=1
        return "$status"
    fi
}

while [ -n "$T" ]; do
    if [ "$started" = 0 ] || ! healthy || ! kill -0 "$RT" 2>/dev/null; then
        if start; then
            started=1
        else
            status=$?
            # An unusable initial replica is a startup failure. The EXIT trap
            # records the claimed trial and leaves the rest of the queue available.
            if [ "$ever_started" = 0 ]; then
                exit "$status"
            fi
            log_error "$STEP failed (exit $status) for $LAB"
            record_failure "$STEP failed (exit $status)" || exit $?
            finish_trial || exit $?
            started=0
            claim || exit $?
            continue
        fi
    fi
    ever_started=1
    STEP="trial runner"
    taskset -c "$CPU" timeout --kill-after=90 1350 "$PYTHON" "$HERE/run_trial.py" --trial "$T" --run-dir "$EXP_RUN_ID" > "$EXP_ENV_DIR/run_$LAB.log" 2>&1
    status=$?
    if [ "$status" != 0 ]; then
        log_error "$STEP failed (exit $status) for $LAB"
        started=0
        record_failure "Runner exit $status" || exit $?
    fi
    if [ -s "$EXP_RUN_ID/results/$LAB/trial.json" ]; then
        if "$PYTHON" -c 'import json,sys; sys.exit(0 if "error" in json.load(open(sys.argv[1])) else 1)' "$EXP_RUN_ID/results/$LAB/trial.json"; then
            started=0
        fi
    else
        log_error "runner returned $status without trial.json for $LAB"
        started=0
        record_failure "Runner returned $status without trial.json" || exit $?
    fi
    STEP="queue completion"
    finish_trial || exit $?
    claim || exit $?
done
