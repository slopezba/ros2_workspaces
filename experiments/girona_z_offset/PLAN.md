# girona_z_offset

Repetir la trayectoria cartesiana del brazo derecho del Girona500 que se estaba ejecutando
en `salva-MSI` el 2026-12-11, desplazando el objetivo en z.

## Estado inicial (`start_state.yaml`, capturado con `capture_state.py`)
- Vehículo (NED, `world_ned`): x 0.261, y −1.469, z 0.831; yaw 0.357 rad (roll/pitch ≈ 0).
- Brazos: posiciones de `girona500/bravo_left/*` y `girona500/bravo_right/*` en
  `topics./girona500/joint_states`.
- Tareas activas: joint_limits, self_collision_avoidance, stabilize_limits, stabilize,
  right_pose, left_pose, base_pose, robot_nominal.
- Plan: acción `/girona500/manipulation/plan_cartesian_trajectory`, brazo `bravo_right`,
  objetivo en `world_ned` (1.567, −1.408, 1.259); trayectoria deseada de 44 poses en
  `topics./girona500/cartesian_planner/desired_path`.

## Procedimiento
1. Lanzar los procesos de `experiment.yaml` (1 entorno).
2. Llevar el vehículo a la pose inicial (base_pose) y los brazos a las articulaciones guardadas;
   esperar a que se estabilicen.
3. Para cada `dz` de `z_offsets_m` (−0.10, −0.05, 0, +0.05, +0.10 m; + = más profundo) y cada
   repetición (3): enviar el mismo objetivo con `z + dz`, ejecutar y volver al estado inicial.
4. Registrar por intento: plan encontrado, tiempo, error final de posición/orientación de la
   herramienta, deriva del vehículo, violaciones de límites o colisión.
5. Primero un humo corto (solo `dz = 0`, 1 repetición) con el mismo tag.

Criterios de éxito en `experiment.yaml`. Resultados en `RESULTS.md`, datos en
`~/experiments_data/girona_z_offset/`.
