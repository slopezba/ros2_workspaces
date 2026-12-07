#!/usr/bin/env python3
"""Record the current posture of both Alpha arms as a start pose of the facing bench.

Appends to ~/experiments_data/facing_bench/poses.yaml:
  - name: pose_NN
    stamp: ISO time
    joints: {joint_name: position, ...}   # every alpha joint in /cirtesub/joint_states
    enabled_tasks: [task ids enabled in the task priority controller]

Run with the live graph environment (ROS_DOMAIN_ID=100, cyclonedds).
"""
import datetime as dt
import sys
from pathlib import Path

import rclpy
import yaml
from rclpy.node import Node
from sensor_msgs.msg import JointState

OUT = Path.home() / 'experiments_data' / 'facing_bench' / 'poses.yaml'
JOINT_TOPIC = '/cirtesub/joint_states'
CONTROLLER = '/cirtesub/alpha/controller/task_priority_controller'


def enabled_tasks(node):
    """Task ids with tasks.<id>.enabled == true on the controller (empty if unreachable)."""
    from rcl_interfaces.srv import GetParameters
    client = node.create_client(GetParameters, f'{CONTROLLER}/get_parameters')
    if not client.wait_for_service(timeout_sec=3.0):
        return []
    ids = client.call_async(GetParameters.Request(names=['task_ids']))
    rclpy.spin_until_future_complete(node, ids, timeout_sec=3.0)
    if not ids.result() or not ids.result().values:
        return []
    task_ids = list(ids.result().values[0].string_array_value)
    flags = client.call_async(GetParameters.Request(names=[f'tasks.{t}.enabled' for t in task_ids]))
    rclpy.spin_until_future_complete(node, flags, timeout_sec=3.0)
    if not flags.result():
        return []
    return [t for t, v in zip(task_ids, flags.result().values) if v.bool_value]


def main():
    rclpy.init()
    node = Node('facing_bench_record_pose')
    # Two broadcasters share the topic (vehicle and arms): keep only messages with alpha joints.
    received = []
    node.create_subscription(
        JointState, JOINT_TOPIC,
        lambda m: received.append(m) if any('/alpha_' in n for n in m.name) else None, 10)
    deadline = node.get_clock().now().nanoseconds + 5_000_000_000
    while not received and node.get_clock().now().nanoseconds < deadline:
        rclpy.spin_once(node, timeout_sec=0.1)
    if not received:
        print(f'No alpha joints on {JOINT_TOPIC}; is ROS_DOMAIN_ID=100 exported?', file=sys.stderr)
        sys.exit(1)
    msg = received[-1]
    joints = {n: float(p) for n, p in zip(msg.name, msg.position) if '/alpha_' in n}
    tasks = enabled_tasks(node)
    node.destroy_node()
    rclpy.shutdown()

    OUT.parent.mkdir(parents=True, exist_ok=True)
    poses = yaml.safe_load(OUT.read_text()) if OUT.exists() else []
    poses = poses or []
    name = f'pose_{len(poses) + 1:02d}'
    poses.append({'name': name, 'stamp': dt.datetime.now().isoformat(timespec='seconds'),
                  'joints': dict(sorted(joints.items())), 'enabled_tasks': tasks})
    OUT.write_text(yaml.safe_dump(poses, sort_keys=False))
    print(f'{name} saved to {OUT} ({len(joints)} joints, {len(tasks)} enabled tasks)')
    for joint, value in sorted(joints.items()):
        print(f'  {joint}: {value:+.4f}')


if __name__ == '__main__':
    main()
