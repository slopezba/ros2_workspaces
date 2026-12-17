"""Shared configuration and stable trial identities."""
import hashlib
import itertools
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def trials(preset):
    config = yaml.safe_load((ROOT / "config.yaml").read_text())
    config.update(yaml.safe_load((ROOT / f"{preset}.yaml").read_text()))
    for target, s, seed in itertools.product(config["targets"], config["s_star"], config["seeds"]):
        grids = {
            "in_manifold": (config["tangent_norm"], [0.0]),
            "off_manifold": ([0.0], config["normal_norm"]),
            "combined": (config["tangent_norm"], config["normal_norm"]),
        }
        for family in config["families"]:
            for tangent, normal, method in itertools.product(*grids[family], config["methods"]):
                key = dict(problem=config["problem"], target=target, plan_mode=config["plan_mode"],
                           s_star=s, seed=seed, family=family, tangent_norm=tangent, normal_norm=normal,
                           duration=config["duration"] if family == "in_manifold" else 0.0,
                           method=method, method_parameters=config["method_parameters"][method],
                           planning_budget=config["planning_budget"], wt_budget=config["wt_budget"])
                digest = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:16]
                yield dict(key, label=f"{target}_{family}_{method}_{digest}")


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)
