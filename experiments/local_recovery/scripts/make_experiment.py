import argparse
import shlex

import yaml
from common import ROOT, trials

parser = argparse.ArgumentParser()
parser.add_argument("--preset", choices=["smoke", "full"], required=True)
parser.add_argument("--dry-run", action="store_true")
args = parser.parse_args()
entries = list(trials(args.preset))
if args.dry_run:
    import json
    for entry in entries:
        print(json.dumps(entry))
    print(f"{len(entries)} trials; estimated {len(entries)*280/3600:.2f} hours")
else:
    experiment = dict(name="local_recovery", objective="Theorem 2 recovery sweep", tag="",
                      success_criteria=["A trial.json for every queue entry"], envs=1,
                      base_domain_id=77, env_start_gap_s=90,
                      duration_min=len(entries)*20+30,
                      processes=[dict(name="worker", command=f"bash {shlex.quote(str(ROOT/'scripts/worker.sh'))} {args.preset}")])
    (ROOT / "experiment.yaml").write_text(yaml.safe_dump(experiment, sort_keys=False))
