# facing_noroff_all: results (2026-12-13)

Tag test/2026-12-13-01, code unchanged. 40 start postures × stpik/ip/wt × 2 robots = 240 runs, RIGHT zip-tie offset
OFF (left on, checked live on every replica). CIRTESUB with the noRoff goal (0.10 m, right axis −z); Girona with its usual
goal (0.08 m, right +z). 4 environments (profile max_envs), tools/run_experiment.py, run 20261213-164922 in
~/experiments_data/facing_noroff_all/ (bags kept there). Smoke run before: ../facing_noroff_smoke (6/6).

## Summary

| Robot | stpik | ip | wt | ip level (stpik/ip/wt) | wt level (stpik/ip/wt) | Planning median / max [s] stpik · ip · wt |
|---|---|---|---|---|---|---|
| Girona | 35/40 | 36/40 | 36/40 | 12 / 24 / 0 | 32 / 3 / 1 | 9.3/18.6 · 37.5/49.0 · 30.0/45.0 |
| CIRTESUB | 22/40 | 22/40 | 22/40 | 13 / 9 / 0 | 16 / 3 / 3 | 8.7/17.7 · 30.0/44.4 · 30.0/44.7 |

success(wt) ≥ success(ip) ≥ success(stpik) holds on every posture of both robots (no exceptions).

## Failures
- Girona: g12, g23, g24, g35 fail in all 3 modes; g22 fails only in stpik.
  - g23: start pose not reached (go_pose).
  - g12: STPIK COLLISION_CLEARANCE. g24: STPIK PATH_TRACKING. g35: STPIK GOAL_TOLERANCE (distance).
  - g22 stpik: execution "PATH_TRACKING distance drift, row 5 distance error 0.100049 (limit 0.1)"; ip and wt succeed.
- CIRTESUB: the same 18 postures fail in all 3 modes, always in the baseline STPIK check (before IP/WT).
  - pose_02, 03, 09, 10, 11, 12, 13, 15, 16, 20, 22, 23, 24, 25, 31, 36, 37, 38.
  - stpik: 13 "distance settle" (row 5 above 0.05; e.g. pose_09 0.0528, pose_10 0.0545, pose_02 0.089), 3 "distance drift"
    (row 5 above 0.1), 1 COLLISION_CLEARANCE, 1 "pointing recovery".

## Kept reasons (ip/wt that stayed on a lower level)
- Girona ip: "No lower-cost initial posture passed validation within the budget" ×8, "No feasible null-space step lowered the rollout cost" ×4.
- Girona wt: "No lower-cost nominal passed validation within the budget" ×35, "No feasible null-space step…" ×1.
- CIRTESUB ip: "No lower-cost initial posture…" ×10, "No feasible null-space step…" ×3.
- CIRTESUB wt: "No lower-cost nominal…" ×19, "No feasible null-space step…" ×3.

## Raw summary
```
===== girona
stpik: 35/40 | level {'stpik': 35} | planning median 9.3 s max 18.6 s
ip: 36/40 | level {'stpik': 12, 'ip': 24} | planning median 37.5 s max 49.0 s
    kept x8: No lower-cost initial posture passed validation within the b
    kept x4: No feasible null-space step lowered the rollout cost
wt: 36/40 | level {'wt': 1, 'stpik': 32, 'ip': 3} | planning median 30.0 s max 45.0 s
    kept x35: No lower-cost nominal passed validation within the budget
    kept x1: No feasible null-space step lowered the rollout cost
  stpik failures: {'STPIK PATH_TRACKING': 1, 'PATH_TRACKING distance drift, row 5 distance error 0.100049 (limit 0.1).': 1, 'start pose not reached': 1, 'STPIK COLLISION_CLEARANCE': 1, 'STPIK GOAL_TOLERANCE': 1}
  ip failures: {'STPIK PATH_TRACKING': 1, 'start pose not reached': 1, 'STPIK COLLISION_CLEARANCE': 1, 'STPIK GOAL_TOLERANCE': 1}
  wt failures: {'STPIK PATH_TRACKING': 1, 'start pose not reached': 1, 'STPIK COLLISION_CLEARANCE': 1, 'STPIK GOAL_TOLERANCE': 1}
  failing poses: {'stpik': ['g12', 'g22', 'g23', 'g24', 'g35'], 'ip': ['g12', 'g23', 'g24', 'g35'], 'wt': ['g12', 'g23', 'g24', 'g35']}
  BREAKS: []
  ip/wt succeed where stpik fails: ['g22']
===== cirtesub
stpik: 22/40 | level {'stpik': 22} | planning median 8.7 s max 17.7 s
ip: 22/40 | level {'stpik': 13, 'ip': 9} | planning median 30.0 s max 44.4 s
    kept x10: No lower-cost initial posture passed validation within the b
    kept x3: No feasible null-space step lowered the rollout cost
wt: 22/40 | level {'stpik': 16, 'wt': 3, 'ip': 3} | planning median 30.0 s max 44.7 s
    kept x19: No lower-cost nominal passed validation within the budget
    kept x3: No feasible null-space step lowered the rollout cost
  stpik failures: {'STPIK PATH_TRACKING': 17, 'STPIK COLLISION_CLEARANCE': 1}
  ip failures: {'STPIK PATH_TRACKING': 16, 'STPIK COLLISION_CLEARANCE': 2}
  wt failures: {'STPIK PATH_TRACKING': 18}
  failing poses: {'stpik': ['pose_02', 'pose_03', 'pose_09', 'pose_10', 'pose_11', 'pose_12', 'pose_13', 'pose_15', 'pose_16', 'pose_20', 'pose_22', 'pose_23', 'pose_24', 'pose_25', 'pose_31', 'pose_36', 'pose_37', 'pose_38'], 'ip': ['pose_02', 'pose_03', 'pose_09', 'pose_10', 'pose_11', 'pose_12', 'pose_13', 'pose_15', 'pose_16', 'pose_20', 'pose_22', 'pose_23', 'pose_24', 'pose_25', 'pose_31', 'pose_36', 'pose_37', 'pose_38'], 'wt': ['pose_02', 'pose_03', 'pose_09', 'pose_10', 'pose_11', 'pose_12', 'pose_13', 'pose_15', 'pose_16', 'pose_20', 'pose_22', 'pose_23', 'pose_24', 'pose_25', 'pose_31', 'pose_36', 'pose_37', 'pose_38']}
  BREAKS: []
  ip/wt succeed where stpik fails: []
```
