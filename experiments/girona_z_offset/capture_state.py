#!/usr/bin/env python3
"""Snapshot the live Girona500 state (vehicle pose, bravo joints, current plan, task targets,
enabled tasks) into experiments/girona_z_offset/start_state.yaml.

Run with the live graph environment (ROS_DOMAIN_ID=100, cyclonedds) and the workspace sourced.
"""
import datetime as dt
import sys
from pathlib import Path

import rclpy
import yaml
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
from rosidl_runtime_py import message_to_ordereddict
from rosidl_runtime_py.utilities import get_message

NS = '/girona500'
TP = f'{NS}/bravo/controller/task_priority'
CONTROLLER = f'{NS}/bravo/controller/task_priority_controller'
OUT = Path(__file__).resolve().parent / 'start_state.yaml'
TOPICS = [
    f'{NS}/navigator/navigation',
    f'{NS}/stonefish/odometry',
    f'{NS}/bravo/joint_states',
    f'{NS}/joint_states',
    f'{NS}/cartesian_planner/desired_path',
    f'{NS}/cartesian_planner/path',
    f'{NS}/cartesian_planner/base_path',
    f'{NS}/cartesian_planner/joint_trajectory',
    f'{NS}/manipulation/planning_targets/bimanual/state',
    f'{NS}/manipulation/planning_targets/cartesian/state',
    f'{TP}/tasks/ee_plan_relative_pose/target',
    f'{TP}/tasks/ee_plan_relative_pose/state',
    f'{TP}/tasks/EndEffectors_Relative_pose/target',
    f'{TP}/tasks/base_pose/target',
    f'{TP}/tasks/left_pose/target',
    f'{TP}/tasks/right_pose/target',
]


def params(node, names):
    from rcl_interfaces.srv import GetParameters
    from rclpy.parameter import parameter_value_to_python
    c = node.create_client(GetParameters, f'{CONTROLLER}/get_parameters')
    if not c.wait_for_service(timeout_sec=3.0):
        return None
    f = c.call_async(GetParameters.Request(names=names))
    rclpy.spin_until_future_complete(node, f, timeout_sec=3.0)
    return [parameter_value_to_python(v) for v in f.result().values] if f.result() else None


def main():
    rclpy.init()
    node = Node('girona_z_offset_capture')
    types = dict(node.get_topic_names_and_types()) if False else {}
    end = node.get_clock().now().nanoseconds + 2_000_000_000
    while node.get_clock().now().nanoseconds < end:
        rclpy.spin_once(node, timeout_sec=0.1)
    types = dict(node.get_topic_names_and_types())
    got = {}
    for topic in TOPICS:
        if topic not in types:
            continue
        cls = get_message(types[topic][0])
        for dur in (DurabilityPolicy.TRANSIENT_LOCAL, DurabilityPolicy.VOLATILE):
            qos = QoSProfile(depth=1, durability=dur, reliability=ReliabilityPolicy.RELIABLE)
            sub = node.create_subscription(cls, topic, lambda m, t=topic: got.setdefault(t, m), qos)
            end = node.get_clock().now().nanoseconds + 2_500_000_000
            while topic not in got and node.get_clock().now().nanoseconds < end:
                rclpy.spin_once(node, timeout_sec=0.05)
            node.destroy_subscription(sub)
            if topic in got:
                break
    ids = params(node, ['task_ids'])
    tasks = {}
    if ids and ids[0]:
        flags = params(node, [f'tasks.{t}.enabled' for t in ids[0]]) or []
        tasks = {'task_ids': list(ids[0]), 'enabled': [t for t, v in zip(ids[0], flags) if v]}
    node.destroy_node()
    rclpy.shutdown()

    def plain(o):
        return yaml.safe_load(yaml.safe_dump(o, default_flow_style=None)) if False else o
    data = {'stamp': dt.datetime.now().isoformat(timespec='seconds'),
            'tasks': tasks,
            'missing_topics': [t for t in TOPICS if t not in got],
            'topics': {t: _to_plain(message_to_ordereddict(m)) for t, m in got.items()}}
    OUT.write_text(yaml.safe_dump(data, sort_keys=False, width=120))
    print(f'saved {OUT}: {len(got)} topics, missing {data["missing_topics"]}')


def _to_plain(o):
    if isinstance(o, dict):
        return {k: _to_plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_to_plain(v) for v in o]
    if hasattr(o, 'tolist'):
        return o.tolist()
    return o


if __name__ == '__main__':
    main()
