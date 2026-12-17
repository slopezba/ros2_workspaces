"""Reload the replica's controller with a run-local startup parameter file.

The J3 flag is read-only. Preserve the active launch configuration by taking
a parameter dump before unloading the controller. No installed YAML is edited.
"""
import argparse
from pathlib import Path
import subprocess

import yaml

CONTROLLER = "/cirtesub/alpha/controller/task_priority_controller"
MANAGER = "/cirtesub/alpha/controller/controller_manager"


def cli(*args):
    try:
        return subprocess.check_output(["ros2", *args], text=True, timeout=60)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"ROS command {args!r} failed: {exc}; stdout={exc.stdout!r}") from exc


def boolean_parameter(name):
    value = cli("param", "get", CONTROLLER, name).strip()
    if value == "Boolean value is: True":
        return True
    if value == "Boolean value is: False":
        return False
    raise RuntimeError(f"Unexpected {name} response: {value!r}")


def enabled():
    return (boolean_parameter("disturbance.enabled")
            and not boolean_parameter("disturbance.kinematic"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if enabled():
        return
    config = yaml.safe_load(cli("param", "dump", CONTROLLER))
    parameters = config[CONTROLLER]["ros__parameters"]
    # ROS param dump represents namespaces either as dotted or nested keys.
    if isinstance(parameters.get("disturbance"), dict):
        parameters["disturbance"].update(enabled=True, kinematic=False)
    else:
        parameters.update({"disturbance.enabled": True, "disturbance.kinematic": False})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(yaml.safe_dump(config, sort_keys=False))
    cli("control", "set_controller_state", "-c", MANAGER, "task_priority_controller", "inactive")
    cli("control", "unload_controller", "-c", MANAGER, "task_priority_controller")
    cli("run", "controller_manager", "spawner", "task_priority_controller", "-c", MANAGER,
        "--param-file", str(args.output), "--ros-args", "-r", "__ns:=/cirtesub/alpha/controller")
    if not enabled():
        raise RuntimeError("Reloaded controller did not adopt disturbance.enabled=true and disturbance.kinematic=false")


if __name__ == "__main__":
    main()
