# Theorem 2 recovery experiments

The P1 Cartesian bench uses the reference bimanual_hold H0 and target, left_position_norm hold, right_pose six-DOF task, WT optimization, pose execution and no tip offset or cameras. The external scripts must be installed on the test machine. Set BIMANUAL_EXPERIMENTS_ROOT if their root differs from the default, /home/cirtesu/Documents/claude-remote/experiments. They are imported and called in place. The reference shell scripts themselves embed their own installation paths, so a relocated reference installation must provide working startup/env scripts.

## Launch

From the repository root, with the J3 ROS Humble overlay built and sourced:

```bash
python3 experiments/local_recovery/scripts/make_experiment.py --preset smoke --dry-run
python3 experiments/local_recovery/scripts/make_experiment.py --preset smoke
python3 tools/run_experiment.py start experiments/local_recovery
```

The smoke is 45 trials in target-major order (three consecutive families per target). Estimate 3.5 hours of planning and execution at 280 seconds per trial, plus H0 reset, recording, lifecycle transitions, analysis and replica recovery. The launcher reserves a longer timeout for worst-case failures. One headless simulator, one ROS domain (77), CPU affinity 16-31 by default (override LOCAL_RECOVERY_CPUS), and disk space for 45 all-topic bags are needed. Check disk and real-time factor during the run.

J3 declares disturbance.enabled read-only at configuration. The test machine requires a sura_bringup revision supporting the SURA_DISTURBANCE_ENABLED environment variable. The worker exports SURA_DISTURBANCE_ENABLED=1 before each replica startup so the generated controller parameters contain disturbance.enabled=true and disturbance.kinematic=false. Startup and each trial verify both flags with a read-only get_parameters request, retrying up to five times with a 60-second timeout and a pause between attempts. The worker reconfigures the Cartesian lifecycle node to load the method before planning, and checks both planner budgets.

For full P1, generate with `--preset full` and use the same launcher command. The `nominal_wt` baseline streams the WT nominal with full progress policy and exploration disabled. The plan specifies four progress values but no numerical amplitude grid or seed count. This preset provisionally uses four norms (0.025, 0.05, 0.10, 0.20) and seeds 7, 8, 9. Each requested norm is the scaled displacement in its tangent or normal component, using `relative_to_current=true` on every injection. The controller freezes progress, waits for low measured whole-body speed before capture, and rebases the displacement onto the measured state at application. The defaults are `disturbance.settle_window=0.3` s, `disturbance.settle_speed=0.01` and `disturbance.settle_timeout=10.0` s. Readiness is checked again after planning, and application starts on a fresh controller update. A transient readiness loss during async preflight is tolerated while progress remains frozen. Persistent unavailability at admission or absence of a fresh update after rebasing is rejected after a 2 s grace period, with failed readiness conditions in the result. At reference tracking timeout a relative kick is released and remains feasible, subject to the safety and hierarchy checks. Adjust config.yaml before launching. P2 is reserved in the schema and needs a facing-specific runtime adapter.

## Data

The launcher writes to ~/experiments_data/local_recovery/<run>/.

- queue.txt and queue.claimed/done track full JSON trial keys.
- results/<label>/trial.json contains the parameters, outcomes, disturbance result (including planned `applied_*` and measured `achieved_*` component norms, `release_residual_norm`, `reference_reached`, `settled_before_capture`, `settle_wait_seconds`, async preflight `plan_seconds` (wall time, elapsed until cancellation if interrupted), initial errors, and relative mode) and metrics. The same `plan_seconds` is also copied to the top level of trial.json. The existing final error norms remain relative to the global nominal. Missing disturbance results are recorded as errors with the action result message. feedback.json, summary.json, diagnostics.json and metrics.json retain supporting observations when available.
- bags/<label>/ records all topics with the reference QoS settings.
- env_0/ contains worker logs and rt.jsonl.

A completed trial.json is immutable on resume. To resume an interrupted run with all workers stopped, use `python3 scripts/queue.py resume <run>/queue.txt` from this experiment directory, then run worker.sh with the original EXP_RUN_ID, EXP_ENV_DIR, ROS_DOMAIN_ID and sourced workspace environment. Failed trials are recorded and marked done. If the first replica cannot start, the worker logs the failed step and exit status to worker.log, records the first claimed trial as failed, and exits nonzero. The remaining queue entries are available for a corrected run. ROS setup scripts run with nounset and errexit disabled. A restart can pick up abandoned claims.

## Analysis

```bash
python3 experiments/local_recovery/scripts/analyze.py ~/experiments_data/local_recovery/<run>
```

The analysis writes trials.csv, recoverability.csv and SUMMARY.md under analysis/. Infeasible disturbances and trials with missing disturbance results are excluded from success denominators and paired tests. The recovery map uses achieved component norms for realised amplitudes, requested norms, trigger progress, method outcomes and inclusion-minimal successful action sets among observed methods. The summary reports the fraction of feasible, uncanceled relative trials with a recorded `reference_reached=false`. Tracking timeout alone leaves a trial eligible for recovery analysis. SciPy supplies exact McNemar, Cochran Q and Wilcoxon tests when importable. Bootstrap resamples entire targets.

The action interface generates a WT nominal independently for each goal. There is no input to supply a saved nominal. The runner saves a digest of returned nominal trajectories and the analysis restricts paired tests to identical digests when available. Thus the intended identical-WT comparison still needs an upstream nominal-replay interface or confirmation that repeated planning yields identical trajectories. The reference metrics are calculated from the bag when possible. The summary supplies `proposal: null` for feedback entries without a proposal. Analysis exceptions are saved as `metric_error`. Recovery time uses the executor's local_rejoined event after injection completion. `diagnostics.json` collects `local_diagnostics` JSON feedback for the matching disturbance ID, including nominal and unsuccessful prediction attempts. e_g RMS uses finite first (projected decision-state) diagnostics, and first/last diagnostics retain the first available decision and last available rollout sample. Missing numerical observations remain null. Older controller versions can use the strategy/cost/time visualization match when no diagnostic feedback arrives. t_nominal is the returned nominal trajectory duration; t_operational_recovery and t_nominal_recovery use the first post-injection decision samples within the baseline tolerances (0.05 for e_H and 0.15 for e_g, or the configured stop_and_recover thresholds). Compute time sums the available post-injection prediction compute times, with the older segment-feedback sum as a fallback. Actual live e_g, exact total compute time, and rejoin times for runs that never emit local_rejoined may be unavailable from these interfaces. No simulation validation has been performed locally.

## Offline checks

```bash
python3 -m pytest experiments/local_recovery/tests
python3 -m py_compile experiments/local_recovery/scripts/*.py
bash -n experiments/local_recovery/scripts/worker.sh
```
