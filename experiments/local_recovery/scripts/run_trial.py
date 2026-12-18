"""Run one P1 goal using the reference bench's setup and metric routines."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
import traceback

from common import write_json
from check_disturbance import require_disturbance

# Avoid shadowing Python's standard-library queue with the CLI script.
if __name__ == "__main__" and sys.path[0] == str(Path(__file__).resolve().parent):
    sys.path.pop(0)

DEFAULT_ROOT = "/home/cirtesu/Documents/claude-remote/experiments"


def rms(values):
    return math.sqrt(sum(x*x for x in values)/len(values)) if values else None


def prediction_diagnostics(feedback, disturbance_time, disturbance_id=None):
    """Collect completed prediction attempts belonging to this disturbance."""
    diagnostics = []
    for entry in feedback:
        if entry["stage"] != "local_diagnostics":
            continue
        try:
            sample = json.loads(entry["message"])
        except (ValueError, TypeError):
            continue
        if not isinstance(sample, dict) or "first" not in sample or "last" not in sample:
            continue
        if disturbance_id is not None and "disturbance_id" in sample:
            if sample["disturbance_id"] != disturbance_id:
                continue
        elif disturbance_time is None or entry["t"] < disturbance_time:
            continue
        # ROS action feedback and disturbance results arrive on different topics.
        # The disturbance ID identifies the prediction epoch even if receipts reorder.
        sample["t"] = entry["t"]
        diagnostics.append(clean(sample))
    return diagnostics


def finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def metrics(feedback, disturbance_time, diagnostics, operational_tolerance=0.05, nominal_tolerance=0.15):
    tracking = [f for f in feedback if f["stage"] in ("local_tracking", "tracking_pose")]
    local = [f for f in feedback if f["stage"].startswith("local_")]
    progress = [f["progress"] for f in tracking]
    lost = sum(max(0.0, a-b) for a, b in zip(progress, progress[1:]))
    rejoin = next((f["t"] for f in local if disturbance_time is not None
                   and f["t"] >= disturbance_time and f["stage"] == "local_rejoined"), None)
    errors = [math.sqrt(sum(x*x for x in f["tip_error"][:3])) for f in tracking]
    def available(sample):
        return isinstance(sample, dict) and any(finite_number(value) for value in sample.values())
    first = [d for d in diagnostics if available(d.get("first"))]
    last = [d for d in diagnostics if available(d.get("last"))]
    eg = [d["first"]["e_g_norm"] for d in first if finite_number(d["first"].get("e_g_norm"))]
    compute = [d["compute_seconds"] for d in diagnostics if finite_number(d.get("compute_seconds"))]
    if not compute:
        compute = [float(m.group(1)) for f in local if (m := re.search(r"compute_s=([0-9.eE+-]+)", f["message"]))]
    def time_within(field, tolerance):
        for d in first:
            value = d["first"].get(field)
            if disturbance_time is not None and finite_number(value) and value <= tolerance:
                return max(0.0, d["t"] - disturbance_time)
        return None
    return dict(t_operational_recovery=time_within("e_h_norm", operational_tolerance),
                t_nominal_recovery=time_within("e_g_norm", nominal_tolerance),
                time_to_recover=None if rejoin is None else rejoin-disturbance_time,
                cartesian_rms_m=rms(errors), cartesian_max_m=max(errors, default=None),
                e_g_rms=rms(eg), recovery_activations=sum(f["stage"] == "local_mode_recovery" for f in local),
                progress_lost=lost, local_compute_seconds=sum(compute) if compute else None,
                joint_displacement=None, t_nominal=None,
                first_diagnostics=first[0]["first"] if first else None,
                last_diagnostics=last[-1]["last"] if last else None)


def clean(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


def record_disturbance(report, disturbance):
    report["disturbance_result"] = clean(dict(disturbance))
    report["plan_seconds"] = report["disturbance_result"].get("plan_seconds")


def run(key, root, report):
    scripts = Path(os.environ.get("BIMANUAL_EXPERIMENTS_ROOT", DEFAULT_ROOT)) / "bimanual_hold/scripts"
    sys.path.insert(0, str(scripts))
    import run_experiment as bench
    import tp
    tp.E = str(scripts.parent)
    import rclpy
    from rclpy.action import ActionClient
    from rclpy.parameter import Parameter
    from rclpy.qos import QoSProfile, DurabilityPolicy
    from rcl_interfaces.srv import GetParameters, SetParameters
    from rcl_interfaces.msg import Parameter as ParameterMessage
    from rosidl_runtime_py.convert import message_to_ordereddict
    from sura_manipulation_actions.msg import DisturbanceResult, LocalPredictionVisualization
    from sura_manipulation_actions.srv import InjectDisturbance

    label = key["label"]
    out = root / "results" / label
    if key["problem"] != "P1" or key["plan_mode"] != "wt":
        raise ValueError("Only P1 WT is implemented")
    if bench.go_home.main(240.0) != 0:
        raise RuntimeError("H0 not reached")
    rclpy.init()
    n = bench.TP("recovery_trial")
    recorder = None
    goal_handle = None
    future = None
    armed = None
    feedback, results, visualizations = [], [], []
    diagnostics = None
    method = key["method_parameters"]
    tolerances = dict(operational_tolerance=method.get("stop_and_recover.operational_tolerance", 0.05),
                      nominal_tolerance=method.get("stop_and_recover.nominal_tolerance", 0.15))
    t0 = time.time()
    try:
        hierarchy = bench.configure(n, "left_position_norm")
        settings = {"local_planner." + k: v for k, v in key["method_parameters"].items()}
        settings["local_planner.enabled"] = True
        settings.update({"planning.budget": key["planning_budget"], "planning.wt_budget": key["wt_budget"]})
        # Settings are cached at lifecycle configure, so reload for each method.
        def transition(state):
            subprocess.run(["ros2", "lifecycle", "set", bench.PLANNER, state],
                           check=True, timeout=60)
        transition("deactivate")
        transition("cleanup")
        setter = n.create_client(SetParameters, bench.PLANNER + "/set_parameters")
        getter = n.create_client(GetParameters, bench.PLANNER + "/get_parameters")
        for attempt in range(10):
            response = n.call(setter, SetParameters.Request(parameters=[
                Parameter(k, value=v).to_parameter_msg() for k, v in settings.items()]))
            expected = dict(settings, **{"planning.budget": key["planning_budget"],
                                       "planning.wt_budget": key["wt_budget"]})
            def verify():
                values = n.call(getter, GetParameters.Request(names=list(expected))).values
                return all(Parameter.from_parameter_msg(
                    ParameterMessage(name=k, value=v)
                ).value == expected[k] for k, v in zip(expected, values)) and len(values) == len(expected)
            if all(verify() for _ in range(10)):
                break
        else:
            raise RuntimeError("Planner parameters failed live verification")
        transition("configure")
        transition("activate")
        # Check both same-named nodes for the required live budgets.
        budget_names = ["planning.budget", "planning.wt_budget"]
        budget_values = [key["planning_budget"], key["wt_budget"]]
        for _ in range(10):
            n.call(setter, SetParameters.Request(parameters=[
                Parameter(k, value=v).to_parameter_msg() for k, v in zip(budget_names, budget_values)]))
            if all([v.double_value for v in n.call(getter, GetParameters.Request(names=budget_names)).values]
                   == budget_values for _ in range(10)):
                break
        else:
            raise RuntimeError("Live planner budgets changed during configure")
        require_disturbance(n, bench.TPC)
        qos = QoSProfile(depth=10, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        n.create_subscription(DisturbanceResult, bench.TPC + "/disturbance_result",
                              lambda m: results.append((time.time()-t0, m)), qos)
        n.create_subscription(LocalPredictionVisualization,
                              bench.CTRL.rsplit("/", 1)[0] + "/task_priority/check_cartesian_trajectory/local_prediction_visualization",
                              lambda m: visualizations.append((time.time()-t0, m)), 10)
        target = dict(bench.load_h0()["target"])
        dz = int(key["target"].removeprefix("up").removeprefix("down")) / 100
        dz *= -1 if key["target"].startswith("up") else 1
        target["xyz_original"] = list(target["xyz"])
        target["xyz"] = list(target["xyz"])
        target["xyz"][2] += dz
        target["dz"] = dz
        bag = root / "bags" / label
        bag.parent.mkdir(parents=True, exist_ok=True)
        if bag.exists():
            bag.rename(bag.with_name(label + "_abandoned_" + str(time.time_ns())))
        with (out / "bag_record.log").open("w") as log:
            recorder = subprocess.Popen(["ros2", "bag", "record", "-a", "-o", str(bag),
                "--qos-profile-overrides-path", str(scripts / "qos_overrides.yaml")],
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        n.spin_for(4.0)
        if recorder.poll() is not None:
            raise RuntimeError("Bag recorder exited")
        start = {side: [x.tolist() for x in n.pose(tool)] for side, tool in
                 [("right_tool", bench.RTOOL), ("left_tool", bench.LTOOL)]}
        g = bench.PlanCartesianTrajectory.Goal()
        g.arm = "alpha_right"
        g.target_pose.header.frame_id = target["frame_id"]
        p, q = g.target_pose.pose.position, g.target_pose.pose.orientation
        p.x, p.y, p.z = target["xyz"]
        q.x, q.y, q.z, q.w = target["quat_xyzw"]
        g.tracking_tolerances.tip_path = [0.05]*3 + [0.3]*3
        g.tracking_tolerances.tip_goal = list(g.tracking_tolerances.tip_path)
        g.tracking_tolerances.goal_time_tolerance.nanosec = 500000000
        g.velocity_scaling, g.acceleration_scaling = 0.2, 0.1
        g.execution_backend = "pose"
        g.use_stpik = g.optimize_trajectory_nominal = g.use_predictive_local_planner = True
        g.execute = False
        cli = ActionClient(n, bench.PlanCartesianTrajectory, bench.ACTION)
        if not cli.wait_for_server(timeout_sec=20):
            raise RuntimeError("Planner unavailable")
        t0 = time.time()
        def on_feedback(msg):
            f = msg.feedback
            feedback.append(dict(t=time.time()-t0, stage=f.current_stage, progress=f.progress,
                                 message=f.message, tip_error=list(f.tip_error)))
        def wait(future, seconds):
            deadline = time.monotonic()+seconds
            while not future.done() and time.monotonic()<deadline:
                rclpy.spin_once(n, timeout_sec=0.1)
            if not future.done():
                raise RuntimeError("Action timeout")
            return future.result()
        goal_handle = wait(cli.send_goal_async(g, feedback_callback=on_feedback), 20)
        if not goal_handle.accepted:
            raise RuntimeError("Goal rejected")
        future = goal_handle.get_result_async()
        deadline = time.monotonic()+300
        while not future.done() and time.monotonic()<deadline:
            rclpy.spin_once(n, timeout_sec=0.1)
            if any(f["stage"] == "waiting_for_execute" for f in feedback):
                break
        if not any(f["stage"] == "waiting_for_execute" for f in feedback):
            raise RuntimeError("No pending WT plan")
        report["plan_success"] = True
        report["planning_wall_seconds"] = time.time()-t0
        injection = n.create_client(InjectDisturbance, bench.TPC + "/inject_disturbance")
        req = InjectDisturbance.Request(mode=key["family"], tangent_norm=key["tangent_norm"],
            normal_norm=key["normal_norm"], duration=key["duration"], trigger_progress=key["s_star"],
            seed=key["seed"], relative_to_current=True)
        armed = n.call(injection, req)
        if not armed.accepted:
            raise RuntimeError(armed.message)
        ok, message = bench.trigger_execute(n)
        if not ok:
            raise RuntimeError(message)
        # A stale snapshot can leave the pending plan waiting for another
        # execute request, as in the reference Cartesian bench.
        retries = 0
        seen = len(feedback)
        deadline = time.monotonic() + 600
        while not future.done() and time.monotonic() < deadline:
            rclpy.spin_once(n, timeout_sec=0.1)
            new = feedback[seen:]
            seen = len(feedback)
            if any(f["stage"] == "waiting_for_execute" and "STALE_SNAPSHOT" in f["message"] for f in new):
                if retries >= bench.MAX_RETRIES:
                    raise RuntimeError("Persistent stale snapshot")
                retries += 1
                ok, message = bench.trigger_execute(n)
                if not ok:
                    raise RuntimeError(message)
        result = wait(future, 0).result
        report["execute_retries"] = retries
        report["execution_success"] = result.success
        report["message"] = result.message
        report["goal_wall_seconds"] = time.time()-t0
        report["t_total"] = report["goal_wall_seconds"] - report["planning_wall_seconds"]
        n.spin_for(5.0)
        matching = [(t, m) for t, m in results if m.id == armed.id]
        if not matching:
            deadline = time.monotonic() + 15
            while not matching and time.monotonic() < deadline:
                n.spin_for(0.1)
                matching = [(t, m) for t, m in results if m.id == armed.id]
        if not matching:
            report["status"] = "error"
            raise RuntimeError(f"No matching disturbance result: {result.message}")
        disturbance_time, disturbance = matching[-1]
        # Keep the complete result, including planned and achieved norms, settling, planning time and release status.
        record_disturbance(report, message_to_ordereddict(disturbance))
        report["status"] = "infeasible" if disturbance.infeasible else (
            "success" if result.success and not disturbance.canceled else "failure")
        nominal = bench.nominal_from_result(result)
        if nominal:
            report["nominal_digest"] = hashlib.sha256(json.dumps(nominal, sort_keys=True).encode()).hexdigest()
        diagnostics = prediction_diagnostics(feedback, disturbance_time, armed.id)
        # Older controllers only expose diagnostics through candidate visualization.
        if not diagnostics:
            for f in feedback:
                match = re.search(r"selected_strategy=(\S+).*? cost=([0-9.eE+-]+)", f["message"])
                if not match or f["t"] < disturbance_time:
                    continue
                candidates = [(abs(t-f["t"]), c) for t, v in visualizations if abs(t-f["t"]) < 2
                              for c in v.explored_paths if c.strategy == match[1]
                              and math.isclose(c.cost, float(match[2]), rel_tol=1e-5)]
                if candidates:
                    c = min(candidates, key=lambda x: x[0])[1]
                    diagnostics.append(dict(t=f["t"], first=clean(dict(message_to_ordereddict(c.first_diagnostics))),
                                            last=clean(dict(message_to_ordereddict(c.last_diagnostics)))))
        report.update(metrics(feedback, disturbance_time, diagnostics, **tolerances))
        write_json(out/"diagnostics.json", diagnostics)
        if nominal:
            report["t_nominal"] = nominal["joint_points"][-1]["t"]
        end = {side: [x.tolist() for x in n.pose(tool)] for side, tool in
               [("right_tool", bench.RTOOL), ("left_tool", bench.LTOOL)]}
        write_json(out/"summary.json", clean(dict(label=label, hold_task="left_position_norm", mode="wt",
            goal_start_wall=t0, duration=report["goal_wall_seconds"], hierarchy=hierarchy, target=target,
            start=start, end=end, result=dict(success=result.success, message=result.message),
            feedback=feedback, nominal=nominal, t_tracking_start=next(
                (f["t"] for f in feedback if f["stage"] in ("local_tracking", "tracking_pose")), None))))
    finally:
        try:
            if armed is not None and armed.accepted:
                matching = [(t, m) for t, m in results if m.id == armed.id]
                if matching:
                    record_disturbance(report, message_to_ordereddict(matching[-1][1]))
                    if matching[-1][1].infeasible:
                        report["status"] = "infeasible"
                if diagnostics is None:
                    disturbance_time = matching[-1][0] if matching else None
                    diagnostics = prediction_diagnostics(feedback, disturbance_time, armed.id)
                    report.update(metrics(feedback, disturbance_time, diagnostics, **tolerances))
                    write_json(out/"diagnostics.json", diagnostics)
            write_json(out/"feedback.json", clean(feedback))
        finally:
            # Even a failed ROS cancellation must not leave the detached bag
            # recorder alive after the worker's timeout.
            try:
                if goal_handle is not None and goal_handle.accepted and (future is None or not future.done()):
                    goal_handle.cancel_goal_async()
                    n.spin_for(1.0)
                if armed is not None and armed.accepted and not any(m.id == armed.id for _, m in results):
                    n.call(injection, InjectDisturbance.Request(mode="cancel", relative_to_current=True))
            except Exception as exc:
                report["cleanup_error"] = str(exc)
                report.setdefault("error", f"ROS cleanup failed: {exc}")
                traceback.print_exc()
            finally:
                try:
                    if recorder is not None and recorder.poll() is None:
                        try:
                            os.killpg(recorder.pid, signal.SIGINT)
                            recorder.wait(timeout=30)
                        except ProcessLookupError:
                            recorder.wait()
                        except subprocess.TimeoutExpired:
                            try:
                                os.killpg(recorder.pid, signal.SIGKILL)
                            except ProcessLookupError:
                                pass
                            recorder.wait(timeout=10)
                finally:
                    n.destroy_node()
                    if rclpy.ok():
                        rclpy.shutdown()
    analyze_reference(scripts, root, label, report)


def analyze_reference(scripts, root, label, report):
    out = root / "results" / label
    try:
        summary = json.loads((out/"summary.json").read_text())
        for entry in summary["feedback"]:
            entry.setdefault("proposal", None)
        write_json(out/"summary.json", summary)
        subprocess.run([sys.executable, str(scripts/"analyze.py"), "--results-dir", str(root/"results"),
                        "--bag-dir", str(root/"bags"), label], check=True, timeout=180)
        reference = json.loads((out/"metrics.json").read_text())
        cart = reference["right_pose_tracking"]
        report.update(cartesian_rms_m=cart["pos_rms_m"], cartesian_max_m=cart["pos_max_m"],
                      cartesian_orientation_rms_deg=cart["ori_rms_deg"], cartesian_orientation_max_deg=cart["ori_max_deg"],
                      joint_displacement=reference["joints"]["travel_rad"])
    except Exception as exc:
        report["metric_error"] = str(exc)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trial", required=True, type=json.loads)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--failure")
    args = parser.parse_args()
    def interrupted(signum, frame):
        raise RuntimeError(f"Trial interrupted by signal {signum}")
    signal.signal(signal.SIGTERM, interrupted)
    path = args.run_dir/"results"/args.trial["label"]/"trial.json"
    if path.exists():
        return
    report = dict(parameters=args.trial, status="failure", plan_success=False, execution_success=False,
                  disturbance_result=None, plan_seconds=None, t_total=None, **metrics([], None, []))
    report["recovery_activations"] = None
    report["progress_lost"] = None
    try:
        if args.failure:
            raise RuntimeError(args.failure)
        path.parent.mkdir(parents=True, exist_ok=True)
        run(args.trial, args.run_dir, report)
    except Exception as exc:
        report["error"] = str(exc)
        print(f"Trial {args.trial['label']} failed: {exc}", file=sys.stderr)
        if not args.failure:
            traceback.print_exc()
    finally:
        write_json(path, clean(report))


if __name__ == "__main__":
    main()
