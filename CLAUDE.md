# Reglas de trabajo: cirtesub_simulation

Se desarrolla y prueba en `salva-MSI`; las pruebas largas se reproducen en `cirtesu-MS7E06`.
Los repos son los de `<workspace>/src` más este (`ros2_workspaces`). Las rutas de cada
equipo están en `machines/<hostname>.yaml`.

## Commits
- Cada cambio acaba en un commit en cada repo tocado, en su rama actual.
- Solo entran los cambios propios. Si había cambios sin commit del usuario, no incluirlos y avisar.
- Mensajes de commit y de tag en inglés.
- Tras cada cambio, decir repos, commits y cómo probarlo.

## «push»
Nunca hacer push sin que el usuario lo diga (después de probar).
1. Push de todos los repos con commits pendientes. Nunca `--force`; si el remoto va por delante, parar y avisar.
2. Si hay un repo o una rama nuevos, actualizar `cirtesub_sim/cirtesub_sim.repos`.
3. `tools/update_lock.py` y commit del lock en `ros2_workspaces`.
4. Tag anotado `test/AAAA-MM-DD-NN` en los repos subidos y en `ros2_workspaces`.
5. Push de `ros2_workspaces` y de los tags.

## «push pull»
Todo lo de «push» y después actualizar `cirtesu-MS7E06` por Remote Control:
1. Localizar la sesión remota con `ListAgents` (Remote Control activado aquí). La primera vez,
   confirmar con ella el nombre del equipo y las rutas.
2. Allí: si hay cambios sin commit o una prueba en marcha, **parar y avisar**. No tocar nada.
3. Si no: `git pull --ff-only` en `ros2_workspaces`; `vcs import` para repos nuevos y
   `git pull --ff-only` en cada repo de `src`; `tools/build.py`.
4. La sesión remota devuelve los hashes (`vcs export --exact src`) y el resultado del build.
   Compararlos con el lock. Sin respuesta, no darlo por hecho.

## Compilación y recursos
- Antes de compilar o lanzar, usar el perfil `machines/<hostname>.yaml` del equipo actual.
  Si no existe, medir (`nproc`, `free`, `nvidia-smi`), proponerlo y guardarlo.
  No usar los límites de un equipo en otro.
- Compilar con `tools/build.py` (trabajos ≈ min(hilos − 4, RAM disponible en GB / 2),
  limitado por el perfil). Se puede compilar con Stonefish abierto; no compilar
  durante una prueba larga de `tools/run_experiment.py`.
- Si un build muere por memoria, repetir con la mitad de trabajos y anotarlo en el perfil.
- Antes de lanzar entornos, comprobar RAM, VRAM y disco libres. Si no cumplen los
  mínimos del perfil, no lanzar y avisar.

## Pruebas largas
- Una carpeta por prueba en `experiments/<nombre>/` (copiar `experiments/TEMPLATE/`).
- Lanzar con `tools/run_experiment.py`. Datos y rosbags en `~/experiments_data/`, fuera de git.
- Empezar con 1 entorno, medir y subir. Antes de una prueba larga, un humo corto con el mismo tag.
- Grabar cámaras solo si la prueba lo necesita.

## Pruebas de depuración
- Bags, CSV, logs y scripts de una depuración van en `/tmp/cirtesub_debug/<nombre>/`
  (se borra solo al reiniciar el equipo). No dejarlos en el workspace ni en `~/experiments_data/`.
- Los comandos de grabación que se le den al usuario deben crear esa carpeta y guardar ahí.
- Solo se conservan fuera de `/tmp` si el usuario lo pide o si son de una prueba larga.

## Repos sin permiso
`bluerov_stonefish` (de inesperez03) no admite push y apenas se usa. Si hay que tocarlo,
avisar para que el usuario pida acceso; mientras tanto, solo commit local.
