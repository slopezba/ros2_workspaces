#!/usr/bin/env bash
# One environment of the facing_noroff_all experiment (launched by tools/run_experiment.py).
# usage: worker.sh <robot for env 0>,<robot for env 1>,... [poses]   (robot = girona | cirtesub | both;
#        poses = all (default) or a comma list such as g01,pose_01 for a smoke run)
# Env index k = ROS_DOMAIN_ID - 77 (base_domain_id 77), so the replica scripts of
# ~/Documents/claude-remote/experiments (CIRTESUB_REPLICA=k, domain 77+k, CPU pinning) line up with tmux env k.
# Takes runs of its robot from the shared queue (flock) and runs run_facing.py; resumable.
set -o pipefail
K=$((ROS_DOMAIN_ID - 77)); IFS=, read -ra ROBOTS <<< "$1"; ROBOT=${ROBOTS[$K]}
HERE=$(cd "$(dirname "$0")" && pwd); E=/home/cirtesu/Documents/claude-remote/experiments
D=$EXP_RUN_ID/data; Q=$EXP_RUN_ID/queue.txt; LOG=$EXP_ENV_DIR/worker.log
export CIRTESUB_REPLICA=$K PIN_PLANNER=1
# The replica scripts use their own Cyclone config (localhost interface, participant index): run_experiment.py's
# ROS_LOCALHOST_ONLY=1 and CYCLONEDDS_URI select lo a second time ("the same interface may not be selected twice").
unset ROS_LOCALHOST_ONLY CYCLONEDDS_URI
log() { echo "$(date +%T) [env$K $1] ${*:2}" | tee -a $LOG; }
claim() {   # next pending run of robot $1, or nothing
  ( flock 9; python3 "$HERE/queue.py" claim "$Q" "$1" ) 9>"$Q.lock"
}
start() {   # robot
  local R=$1 S; S=$([ $R = girona ] && echo $E/facing_bench_girona/scripts || echo $E/facing_bench/scripts)
  cd $S; bash stop_replica.sh $K >/dev/null 2>&1
  bash start_replica.sh $K | tail -1 | tee -a $LOG
  bash check_replica.sh $K | tail -1 | tee -a $LOG
  source env.sh
  local C=$([ $R = girona ] && echo /girona500/bravo/controller/task_priority_controller || echo /cirtesub/alpha/controller/task_priority_controller)
  for t in Facing_pointing Facing_roll Facing_distance Facing_max_distance; do timeout 15 ros2 param set $C tasks.$t.use_right_offset false >/dev/null; done
  for t in Facing_pointing Facing_roll Facing_distance Facing_max_distance; do
    log $R "live $t: left=$(timeout 10 ros2 param get $C tasks.$t.use_left_offset | awk '{print $NF}') right=$(timeout 10 ros2 param get $C tasks.$t.use_right_offset | awk '{print $NF}')"; done
  kill $RT 2>/dev/null; taskset -c 16-31 python3 rt_monitor.py $EXP_ENV_DIR/rt_$R.jsonl 5 >/dev/null 2>&1 & RT=$!
}
POSES=${2:-all}; SEL=$([ "$POSES" = all ] && echo "" || echo "${POSES//,/ }")
( flock 9; [ -s $Q ] || { python3 "$HERE/queue.py" init $Q girona $E/facing_bench_girona/poses.yaml $(for p in $SEL; do [[ $p == g* ]] && echo $p; done)
  python3 "$HERE/queue.py" init $Q cirtesub $E/facing_bench/poses.yaml $(for p in $SEL; do [[ $p == pose_* ]] && echo $p; done); } ) 9>"$Q.lock"
log init "queue: $(wc -l < $Q) runs ($(grep -c '^girona' $Q) girona, $(grep -c '^cirtesub' $Q) cirtesub)"
CUR=""
for R in $([ "$ROBOT" = both ] && echo "girona cirtesub" || echo $ROBOT); do
  while true; do
    T=$(claim $R); [ -z "$T" ] && break
    read -r RR P M <<< "$T"
    [ "$CUR" != "$R" ] && { start $R; CUR=$R; }
    bash check_replica.sh $K | grep -q "r$K OK" || { log $R "replica unhealthy before ${P}_$M: restart"; start $R; }
    if [ $R = girona ]; then ARGS="--no-right-offset"; else ARGS="--no-right-offset --right-axis-z -1 --distance 0.10"; fi
    log $R "--- ${P}_$M"
    t0=$(date +%s)
    taskset -c 16-31 timeout 900 python3 run_facing.py $P $M --data $D/$R $ARGS > $EXP_ENV_DIR/run_${R}_${P}_$M.log 2>&1
    log $R "    ${P}_$M exit $? $(( $(date +%s) - t0 )) s: $(grep -o "'success': [A-Za-z]*, 'message': '[^']\{0,110\}" $EXP_ENV_DIR/run_${R}_${P}_$M.log | tail -1)"
    ( flock 9; python3 "$HERE/queue.py" done "$Q" "$T" ) 9>"$Q.lock"
  done
done
kill $RT 2>/dev/null; bash stop_replica.sh $K | tail -1 | tee -a $LOG
log end "queue empty for $ROBOT"
