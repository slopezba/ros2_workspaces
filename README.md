# ros2_workspaces

Definiciones de workspaces ROS 2 Humble para [vcstool](https://github.com/dirk-thomas/vcstool).

## cirtesub_sim: simulación del CIRTESUB para manipulación

| Archivo | Contenido |
|---|---|
| `cirtesub_sim/cirtesub_sim.repos` | Ramas: descarga lo último de cada una |
| `cirtesub_sim/cirtesub_sim.lock.repos` | Commits exactos: reproduce una versión concreta |

Requisitos: `python3-vcstool`, ROS 2 Humble y la librería Stonefish 1.6.0.

### Montar el workspace en otro ordenador

```bash
git clone https://github.com/slopezba/ros2_workspaces.git
mkdir -p cirtesub_ws/src
vcs import cirtesub_ws/src < ros2_workspaces/cirtesub_sim/cirtesub_sim.repos
cd cirtesub_ws
source /opt/ros/humble/setup.bash
rosdep install --from-paths src --ignore-src -r -y
colcon build --symlink-install
```

Para una versión exacta, usa `cirtesub_sim.lock.repos` en `vcs import`.

### Actualizar

Traer los cambios de las ramas (desde `cirtesub_ws`):

```bash
vcs pull src
```

Fijar los commits actuales, después de hacer push en cada paquete (conserva la
cabecera y comprueba que cada commit está en el remoto):

```bash
python3 ros2_workspaces/tools/update_lock.py
```

Después haz commit y push en `ros2_workspaces`.

## Reglas de trabajo, compilación y pruebas largas

Las reglas de commit, push y pull están en [CLAUDE.md](CLAUDE.md). En un equipo nuevo,
crea `<workspace>/CLAUDE.md` con una línea `@<ruta a ros2_workspaces>/CLAUDE.md` y un
perfil `machines/<hostname>.yaml` (copia `machines/salva-MSI.yaml` y ajústalo).

Compilar con los límites del equipo (`--dry-run` solo muestra el comando):

```bash
python3 tools/build.py
```

Preparar una prueba: copiar `experiments/TEMPLATE` a `experiments/<nombre>`, editar
`experiment.yaml` (el campo `name` debe cambiarse) y lanzar:

```bash
python3 tools/run_experiment.py start experiments/<nombre> --dry-run
```

```bash
python3 tools/run_experiment.py start experiments/<nombre>
```

```bash
python3 tools/run_experiment.py status
```

```bash
python3 tools/run_experiment.py stop <nombre>
```

Cada entorno usa su propio `ROS_DOMAIN_ID` (desde 20) y solo la red local. Para ver sus
topics desde otra terminal: `export ROS_DOMAIN_ID=20 ROS_LOCALHOST_ONLY=1`.
Los datos quedan en `~/experiments_data/`.
