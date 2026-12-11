"""Fail if any autonomy node reads another drone's topics (Phase 4 rule; Phase 5 adds the /gcs rule).

Looks at the live ROS graph. Every node outside the simulation's own infrastructure (INFRA) is
treated as autonomy. An autonomy node running in namespace /drone_k may subscribe only to topics
under /drone_k/ plus the few global ones in ALLOWED_GLOBAL; one outside a drone namespace may touch
at most one drone. Drones talk to each other only through /drone_k/radio/tx -> relay -> /drone_k/radio/rx.
Also scans the autonomy package sources for hard-coded other-drone topic names.
Prints ISOLATION {json}; exit 1 on any violation.
"""
import json
import os
import re
import sys
import time

import rclpy

INFRA = re.compile(r'^(env_manager|sensor_fx|comms_relay|battery_model|flight_log|comms_probe|scenario|inject_cli|'
                   r'isolation_check|dashboard_feed|foxglove_bridge|ros_gz_bridge|parameter_bridge|hover_test(_\d+)?|'
                   r'survey_check|sensor_rates|sensor_check|sim_control|replay|rosbag2_recorder|_ros2cli_\d+|transform_listener_impl_\w+|rosbridge\w*|rosapi\w*)$')
ALLOWED_GLOBAL = {'/clock', '/parameter_events', '/rosout'}
DRONE = re.compile(r'^/drone_(\d+)(/|$)')
# Ground station (namespace /gcs, Phase 5): may read every drone's downlink, nothing else of theirs.
DOWNLINK = re.compile(r'^/drone_\d+/(map/scan|map/photo|autonomy/status|tf|tf_static)$')
SRC_PATTERN = re.compile(r'["\']/drone_\d+/')


def graph_violations(node):
    bad, seen = [], []
    for name, ns in node.get_node_names_and_namespaces():
        if INFRA.match(name):
            continue
        try:
            subs = node.get_subscriber_names_and_types_by_node(name, ns)
        except Exception:  # noqa: BLE001 - node vanished meanwhile
            continue
        topics = [t for t, _ in subs]
        own = DRONE.match(ns + '/')
        drones = {int(m.group(1)) for t in topics if (m := DRONE.match(t))}
        others = [t for t in topics if not DRONE.match(t) and t not in ALLOWED_GLOBAL]
        seen.append({'node': f'{ns.rstrip("/")}/{name}', 'subs': len(topics), 'drones': sorted(drones)})
        if own:
            k = int(own.group(1))
            wrong = [t for t in topics if (m := DRONE.match(t)) and int(m.group(1)) != k]
            if wrong:
                bad.append({'node': f'{ns}/{name}', 'reads_other_drones': wrong})
            if others:
                bad.append({'node': f'{ns}/{name}', 'reads_global': others})
        elif ns.rstrip('/') == '/gcs' or ns.startswith('/gcs/'):
            wrong = [t for t in topics if DRONE.match(t) and not DOWNLINK.match(t)]
            if wrong:
                bad.append({'node': f'{ns}/{name}', 'gcs_reads_non_downlink': wrong})
        elif len(drones) > 1:
            bad.append({'node': f'{ns}/{name}', 'reads_several_drones': sorted(drones)})
    return bad, seen


def source_violations(root):
    bad = []
    for dirpath, _, files in os.walk(root):
        for f in files:
            if f.endswith(('.py', '.cpp', '.hpp', '.yaml', '.launch.py')):
                p = os.path.join(dirpath, f)
                with open(p, errors='ignore') as fh:
                    for i, line in enumerate(fh, 1):
                        if SRC_PATTERN.search(line):
                            bad.append(f'{p}:{i}: hard-coded drone topic: {line.strip()[:100]}')
    return bad


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--ros-args')]
    repo = os.environ.get('SWARMSIM_ROOT', os.path.expanduser('~/dev/swarmsim'))
    rclpy.init()
    node = rclpy.create_node('isolation_check')
    time.sleep(float(args[0]) if args else 3.0)      # let discovery settle
    for _ in range(5):
        rclpy.spin_once(node, timeout_sec=0.2)
    bad, seen = graph_violations(node)
    src = []
    for d in ('ros2_ws/src/swarmsim_autonomy', 'autonomy'):
        if os.path.isdir(os.path.join(repo, d)):
            src += source_violations(os.path.join(repo, d))
    ok = not bad and not src
    print('ISOLATION ' + json.dumps({'ok': ok, 'graph_violations': bad, 'source_violations': src,
                                     'autonomy_nodes_checked': seen}), flush=True)
    node.destroy_node()
    rclpy.try_shutdown()
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
