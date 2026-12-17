"""Verify the launch-time disturbance parameters using read-only ROS requests."""
from pathlib import Path
import sys
import time

CONTROLLER = "/cirtesub/alpha/controller/task_priority_controller"
PARAMETERS = ["disturbance.enabled", "disturbance.kinematic"]
REQUIRED_SUPPORT = (
    "sura_bringup must support SURA_DISTURBANCE_ENABLED=1 "
    "(older bringup commits lack this support)"
)


def read_parameters(node, controller, timeout):
    import rclpy
    from rcl_interfaces.msg import ParameterType
    from rcl_interfaces.srv import GetParameters

    client = node.create_client(GetParameters, controller + "/get_parameters")
    deadline = time.monotonic() + timeout
    try:
        if not client.wait_for_service(timeout_sec=timeout):
            raise TimeoutError("get_parameters service unavailable")
        future = client.call_async(GetParameters.Request(names=PARAMETERS))
        rclpy.spin_until_future_complete(node, future, timeout_sec=max(0.0, deadline - time.monotonic()))
        if not future.done():
            raise TimeoutError("get_parameters response timed out")
        values = future.result().values
        if len(values) != len(PARAMETERS) or any(
            value.type != ParameterType.PARAMETER_BOOL for value in values
        ):
            raise RuntimeError("Both disturbance parameters must be present and boolean")
        return tuple(value.bool_value for value in values)
    finally:
        node.destroy_client(client)


def require_disturbance(node, controller=CONTROLLER, timeout=60.0, attempts=5, pause=2.0):
    """Retry the two-parameter read until the simulator configuration is confirmed."""
    for attempt in range(attempts):
        try:
            enabled, kinematic = read_parameters(node, controller, timeout)
            if enabled and not kinematic:
                return
            detail = f"disturbance.enabled={enabled}, disturbance.kinematic={kinematic}"
        except Exception as exc:
            detail = str(exc)
        if attempt + 1 < attempts:
            time.sleep(pause)
    raise RuntimeError(
        f"Disturbance check failed after {attempts} attempts: {detail}. "
        f"Expected disturbance.enabled=true and disturbance.kinematic=false. {REQUIRED_SUPPORT}."
    )


def main():
    # The experiment directory also contains a queue.py CLI; ROS imports the
    # standard-library queue module.
    if sys.path[0] == str(Path(__file__).resolve().parent):
        sys.path.pop(0)
    import rclpy

    rclpy.init()
    node = rclpy.create_node("recovery_disturbance_check")
    try:
        require_disturbance(node)
        print("Verified disturbance.enabled=true and disturbance.kinematic=false")
        return 0
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    sys.exit(main())
