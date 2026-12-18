import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

SCRIPTS = Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0, str(SCRIPTS))
from common import trials
import importlib.util
spec = importlib.util.spec_from_file_location("recovery_queue", SCRIPTS/"queue.py")
queue = importlib.util.module_from_spec(spec)
spec.loader.exec_module(queue)
from analyze import analyze
from run_trial import metrics, analyze_reference
sys.path.remove(str(SCRIPTS))


def test_queue(tmp_path):
    path = tmp_path/"queue.txt"
    queue.operate(path, "init")
    with ThreadPoolExecutor(max_workers=8) as pool:
        claimed = list(pool.map(lambda _: queue.operate(path, "claim"), range(50)))
    entries = [x for x in claimed if x]
    assert len(entries) == len(set(entries)) == 45
    queue.operate(path, "done", line=entries[0])
    queue.operate(path, "resume")
    assert queue.operate(path, "claim") != entries[0]


def test_dry_run(tmp_path):
    output = subprocess.check_output([sys.executable, str(SCRIPTS/"queue.py"), "init",
                                      str(tmp_path/"queue.txt"), "--dry-run"], text=True)
    assert "45 trials" in output
    assert not list(tmp_path.iterdir())
    entries = list(trials("smoke"))
    assert [r["family"] for r in entries[:3]] == ["in_manifold", "off_manifold", "combined"]
    assert len({r["target"] for r in entries[:3]}) == 1


def test_analysis(tmp_path):
    for i, method in enumerate(["full", "hold"]):
        for seed in range(4):
            path = tmp_path/"results"/f"{method}{seed}"/"trial.json"
            path.parent.mkdir(parents=True)
            data = dict(parameters=dict(method=method, target="up00", family="combined", seed=seed,
                                        s_star=.4, tangent_norm=.05, normal_norm=.05),
                        status="infeasible" if seed==3 else ("success" if i==0 or seed==0 else "failure"),
                        t_total=seed+i+1)
            path.write_text(json.dumps(data))
    analyze(tmp_path)
    summary = (tmp_path/"analysis/SUMMARY.md").read_text()
    assert "3/3" in summary and "1/3" in summary
    try:
        from scipy.stats import wilcoxon
    except (ImportError, TypeError, ValueError):
        assert "SciPy unavailable" in summary
    else:
        assert "McNemar" in summary and "Wilcoxon" in summary and "Cochran Q" in summary


def test_trace():
    trace = [dict(t=t, stage=stage, progress=s, message="", tip_error=[.1,0,0])
             for t,stage,s in [(0,"local_tracking",.4),(1,"local_mode_recovery",.4),
                               (2,"local_tracking",.3),(3,"local_rejoined",.4)]]
    result = metrics(trace, 1, [])
    assert result["time_to_recover"] == 2
    assert abs(result["progress_lost"]-.1) < 1e-9


def test_reference_metrics_summary_compatibility(tmp_path, monkeypatch):
    out = tmp_path/"results"/"trial"
    out.mkdir(parents=True)
    summary = out/"summary.json"
    summary.write_text(json.dumps({"feedback": [{"stage": "tracking_pose"}, {"proposal": {"cost": 1}}]}))
    report = {}

    def analyzer(*args, **kwargs):
        feedback = json.loads(summary.read_text())["feedback"]
        assert feedback == [{"stage": "tracking_pose", "proposal": None}, {"proposal": {"cost": 1}}]
        raise subprocess.CalledProcessError(1, args[0])

    monkeypatch.setattr(subprocess, "run", analyzer)
    analyze_reference(tmp_path, tmp_path, "trial", report)
    assert "metric_error" in report


def test_relative_analysis_uses_displacement(tmp_path):
    import csv
    for label, status in [("applied", "success"), ("missing", "error")]:
        path = tmp_path/"results"/label/"trial.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(dict(parameters=dict(method="full", target="down10", family="combined",
            seed=7, s_star=.4, tangent_norm=.05, normal_norm=.05), status=status,
            disturbance_result=dict(relative_to_current=True, tangent_norm=.063, normal_norm=.088,
                                    applied_tangent_norm=.05, applied_normal_norm=.05))))
    analyze(tmp_path)
    with (tmp_path/"analysis/recoverability.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 1
    assert float(rows[0]["achieved_tangent"]) == float(rows[0]["achieved_normal"]) == .05
    assert "1 errors" in (tmp_path/"analysis/SUMMARY.md").read_text()


def test_relative_analysis_counts_partial_release_as_feasible(tmp_path):
    import csv
    for seed, reached in [(7, False), (8, True)]:
        path = tmp_path/"results"/str(seed)/"trial.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(dict(parameters=dict(method="full", target="down10", family="combined",
            seed=seed, s_star=.4, tangent_norm=.05, normal_norm=.05), status="success",
            disturbance_result=dict(relative_to_current=True, reference_reached=reached,
                                    applied_tangent_norm=.05, applied_normal_norm=.05,
                                    achieved_tangent_norm=.0 if not reached else .05,
                                    achieved_normal_norm=.02 if not reached else .05,
                                    plan_seconds=2.4 if not reached else .1))))
    analyze(tmp_path)
    with (tmp_path/"analysis/recoverability.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 2
    partial = next(r for r in rows if r["seed"] == "7")
    assert float(partial["achieved_tangent"]) == 0.0
    assert float(partial["achieved_normal"]) == .02
    assert partial["reference_reached"] == "False"
    summary = (tmp_path/"analysis/SUMMARY.md").read_text()
    assert "2/2" in summary
    assert "1/2 (50.0%)" in summary
    with (tmp_path/"analysis/trials.csv").open() as stream:
        trials = list(csv.DictReader(stream))
    assert float(next(r for r in trials if r["seed"] == "7")["disturbance_result.plan_seconds"]) == 2.4
