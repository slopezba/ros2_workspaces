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

Fijar los commits actuales, después de hacer push en cada paquete:

```bash
vcs export --exact src > ../ros2_workspaces/cirtesub_sim/cirtesub_sim.lock.repos
```

`vcs export` incluye todos los repositorios que haya en `src`: úsalo en un workspace
creado con este `.repos`. Después haz commit y push en `ros2_workspaces`.
