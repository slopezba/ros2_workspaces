"""Offline summaries with optional SciPy tests."""
import argparse
from collections import defaultdict
import csv
import itertools
import json
import math
from pathlib import Path
import random
import statistics
import sys

if __name__ == "__main__" and sys.path[0] == str(Path(__file__).resolve().parent):
    sys.path.pop(0)

PAIR_FIELDS = ("problem", "target", "family", "s_star", "tangent_norm", "normal_norm", "seed")
CONTINUOUS = ("time_to_recover", "t_operational_recovery", "t_nominal_recovery", "t_total", "t_nominal", "cartesian_rms_m", "cartesian_max_m",
              "e_g_rms", "recovery_activations", "joint_displacement", "progress_lost", "local_compute_seconds")
ACTION_SETS = {"stpik_nominal": set(), "slowed": {"slow"}, "stop_and_recover": {"hold"},
               "hold": {"hold", "search"}, "monotone": {"hold", "search", "advance"},
               "full": {"hold", "search", "advance", "retreat"}}


def flatten(record):
    row = dict(record.get("parameters", {}))
    row.update({k: v for k, v in record.items() if k != "parameters"})
    for field in ("disturbance_result", "first_diagnostics", "last_diagnostics"):
        for k, v in (row.get(field) or {}).items():
            row[field+"."+k] = v
    return row


def write_csv(path, rows):
    fields = sorted(set().union(*(row.keys() for row in rows)))
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def bootstrap(rows, value=lambda row: row["status"] == "success"):
    by_target = defaultdict(list)
    for row in rows:
        by_target[row["target"]].append(value(row))
    groups = list(by_target.values())
    if not groups:
        return "NA"
    rng = random.Random(7)
    estimates = sorted(statistics.mean(itertools.chain.from_iterable(
        rng.choices(groups, k=len(groups)))) for _ in range(1000))
    return f"[{estimates[25]:.3f}, {estimates[974]:.3f}]"


def realised_norm(row, component):
    achieved = row.get(f"disturbance_result.achieved_{component}_norm")
    if achieved is not None:
        return achieved
    prefix = "applied_" if row.get("disturbance_result.relative_to_current") else ""
    return row.get(f"disturbance_result.{prefix}{component}_norm")


def analyze(root):
    root = Path(root)
    rows = [flatten(json.loads(p.read_text())) for p in sorted(root.glob("results/*/trial.json"))]
    output = root/"analysis"
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output/"trials.csv", rows)
    valid = [r for r in rows if r["status"] not in ("infeasible", "error")]
    groups = defaultdict(list)
    for row in rows:
        group = groups[tuple(row.get(k) for k in ("method", "family", "target"))]
        if row["status"] not in ("infeasible", "error"):
            group.append(row)
    reached = [r["disturbance_result.reference_reached"] for r in valid
               if r.get("disturbance_result.relative_to_current")
               and not r.get("disturbance_result.canceled")
               and isinstance(r.get("disturbance_result.reference_reached"), bool)]
    unreached = f"{reached.count(False)}/{len(reached)} ({reached.count(False)/len(reached):.1%})" if reached else "NA"
    lines = ["# Recovery summary", "", f"{len(rows)} trials, {sum(r['status'] == 'infeasible' for r in rows)} infeasible, "
             f"{sum(r['status'] == 'error' for r in rows)} errors.", "",
             f"Reference not reached among feasible relative trials with recorded status: {unreached}.", "",
             "| Method | Family | Target | Successes / feasible | Rate |", "|---|---|---|---|---|"]
    for key, group in sorted(groups.items()):
        n = sum(r["status"] == "success" for r in group)
        lines.append("| " + " | ".join(map(str, (*key, f"{n}/{len(group)}", f"{n/len(group):.3f}" if group else "NA"))) + " |")
    lines += ["", "## Target-cluster bootstrap (95% CI)", ""]
    methods = sorted({r["method"] for r in valid})
    for method in methods:
        lines.append(f"- {method}: {bootstrap([r for r in valid if r['method']==method])}")
    matched = defaultdict(dict)
    for row in valid:
        matched[tuple(row.get(k) for k in PAIR_FIELDS)][row["method"]] = row
    map_rows = []
    for key, group in matched.items():
        recovered = [m for m, r in group.items() if r["status"] == "success"]
        minimal = [m for m in recovered if not any(ACTION_SETS.get(other, set()) < ACTION_SETS.get(m, set())
                                                  for other in recovered)]
        for method, row in group.items():
            map_rows.append(dict(zip(PAIR_FIELDS, key), method=method, success=row["status"]=="success",
                achieved_tangent=realised_norm(row, "tangent"),
                achieved_normal=realised_norm(row, "normal"),
                reference_reached=row.get("disturbance_result.reference_reached"),
                smallest_actions=";".join(sorted(minimal))))
    write_csv(output/"recoverability.csv", map_rows)
    lines += ["", "## Paired tests", ""]
    try:
        from scipy.stats import binomtest, chi2, wilcoxon
    except (ImportError, TypeError, ValueError) as exc:
        lines.append(f"SciPy unavailable or incompatible ({exc}). CSV, success tables and bootstrap only.")
        lines.append("McNemar, Wilcoxon and Cochran Q unavailable.")
    else:
        def comparable(group, selected):
            if not all(m in group for m in selected):
                return False
            hashes = [group[m].get("nominal_digest") for m in selected]
            return not any(hashes) or (all(hashes) and len(set(hashes)) == 1)
        for a, b in itertools.combinations(methods, 2):
            pairs = [(g[a], g[b]) for g in matched.values() if comparable(g, [a,b])]
            discordant = [sum(x["status"]=="success" and y["status"]!="success" for x,y in pairs),
                          sum(y["status"]=="success" and x["status"]!="success" for x,y in pairs)]
            p = binomtest(discordant[0], sum(discordant), 0.5).pvalue if sum(discordant) else 1.0
            lines.append(f"- McNemar {a} / {b}: n={len(pairs)}, discordant={discordant}, p={p if pairs else 'NA'}")
            differences = [{"target": x["target"], "difference": int(x["status"]=="success")-int(y["status"]=="success")}
                           for x,y in pairs]
            lines.append(f"  - Paired success difference target-bootstrap CI: {bootstrap(differences, lambda r: r['difference'])}")
            for metric in CONTINUOUS:
                values = [(x[metric], y[metric]) for x,y in pairs if isinstance(x.get(metric),(int,float))
                          and isinstance(y.get(metric),(int,float)) and math.isfinite(x[metric]) and math.isfinite(y[metric])]
                p = (wilcoxon(*zip(*values)).pvalue if any(x!=y for x,y in values) else 1.0) if values else "NA"
                lines.append(f"  - Wilcoxon {metric}: n={len(values)}, p={p}")
        complete = [[int(g[m]["status"]=="success") for m in methods] for g in matched.values() if comparable(g, methods)]
        k = len(methods)
        if complete and k >= 2:
            columns = [sum(col) for col in zip(*complete)]
            total = sum(columns)
            denominator = k*total-sum(sum(row)**2 for row in complete)
            q = (k-1)*(k*sum(c*c for c in columns)-total**2)/denominator if denominator else 0
            lines.append(f"- Cochran Q: n={len(complete)}, Q={q:.6g}, p={chi2.sf(q,k-1):.6g}")
        else:
            lines.append("- Cochran Q: insufficient complete pairs")
    (output/"SUMMARY.md").write_text("\n".join(lines)+"\n")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    analyze(parser.parse_args().run_dir)
