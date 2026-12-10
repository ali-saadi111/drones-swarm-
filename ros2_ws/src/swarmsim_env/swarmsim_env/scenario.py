"""Run a scenario file: timed calls to /swarm/inject (Phase 4).

scenarios/<name>.yaml
    name: wind_and_gps
    flight: {hover_s: 150, altitude_m: 5}      # used by tools/swarm.sh --scenario
    start: airborne                            # t = 0 when every drone is up (or: now)
    events:
      - "0s -> world: wind speed=2 dir=250 turb=light"
      - "60s -> drone_3: gps_loss"             # 'at -> target: action args'
      - {at: 90, target: drone_3, action: gps_restore}
Times are simulation seconds. Each call and its answer is logged (SCENARIO lines, events.jsonl).
"""
import json
import os
import re
import sys
import time

import rclpy
import yaml
from rclpy.node import Node
from px4_msgs.msg import VehicleLocalPosition

from swarmsim_interfaces.srv import Inject
from .common import PX4_QOS, load_swarm

LINE = re.compile(r'^\s*(?:at\s*:?\s*)?([\d.]+)\s*(s|min)?\s*->\s*([\w]+)\s*:\s*(\w+)\s*(.*)$')


def parse_events(spec):
    out = []
    for e in spec.get('events', []):
        if isinstance(e, str):
            m = LINE.match(e)
            if not m:
                raise ValueError(f'cannot read event {e!r}; expected "60s -> drone_3: gps_loss [k=v ...]"')
            t = float(m.group(1)) * (60 if m.group(2) == 'min' else 1)
            out.append({'at': t, 'target': m.group(3), 'action': m.group(4), 'args': m.group(5).strip()})
        else:
            at = e['at']
            t = float(str(at).rstrip('s')) if not str(at).endswith('min') else float(str(at)[:-3]) * 60
            out.append({'at': t, 'target': e.get('target', 'all'), 'action': e['action'], 'args': e.get('args', '')})
    return sorted(out, key=lambda x: x['at'])


class Scenario(Node):
    def __init__(self, path):
        super().__init__('scenario')
        with open(path) as f:
            self.spec = yaml.safe_load(f)
        self.events = parse_events(self.spec)
        self.sw = load_swarm()
        self.alt = float(self.spec.get('flight', {}).get('altitude_m', 5.0))
        self.z = {}
        for d in self.sw['drones']:
            self.create_subscription(VehicleLocalPosition, f"/{d['name']}/fmu/out/vehicle_local_position_v1",
                                     lambda m, n=d['name']: self.z.__setitem__(n, m.z), PX4_QOS)
        self.cli = self.create_client(Inject, '/swarm/inject')
        self.log_path = os.path.join(os.environ.get('RUN_DIR', '.'), 'scenario_events.jsonl')

    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def run(self):
        if not self.cli.wait_for_service(timeout_sec=60):
            print('SCENARIO ERROR /swarm/inject not available', flush=True)
            return 1
        while self.now() == 0:
            rclpy.spin_once(self, timeout_sec=0.1)
        if self.spec.get('start', 'airborne') == 'airborne':
            n = len(self.sw['drones'])
            deadline = time.time() + 300
            while time.time() < deadline:
                rclpy.spin_once(self, timeout_sec=0.1)
                up = [k for k, z in self.z.items() if z < -(self.alt - 0.5)]
                if len(up) == n:
                    break
            else:
                print(f'SCENARIO ERROR drones not airborne: {self.z}', flush=True)
                return 1
        t0 = self.now()
        print(f'SCENARIO start "{self.spec.get("name", "")}" at sim {t0:.1f} s, {len(self.events)} events', flush=True)
        bad = 0
        with open(self.log_path, 'a') as log:
            log.write(json.dumps({'kind': 'start', 'name': self.spec.get('name', ''), 't_sim': round(t0, 2)}) + '\n')
            log.flush()
            for e in self.events:
                while self.now() - t0 < e['at']:
                    rclpy.spin_once(self, timeout_sec=0.05)
                req = Inject.Request(target=e['target'], action=e['action'], args=e['args'])
                fut = self.cli.call_async(req)
                rclpy.spin_until_future_complete(self, fut, timeout_sec=20)
                r = fut.result()
                rec = dict(e, t_sim=round(self.now() - t0, 2), t_abs=round(self.now(), 2), ok=bool(r and r.ok), message=r.message if r else 'timeout')
                bad += not rec['ok']
                print('SCENARIO ' + json.dumps(rec), flush=True)
                log.write(json.dumps(rec) + '\n')
        end = float(self.spec.get('duration_s', 0))
        while end and self.now() - t0 < end:
            rclpy.spin_once(self, timeout_sec=0.1)
        print(f'SCENARIO done, {bad} failed calls', flush=True)
        return 1 if bad else 0


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--ros-args')]
    rclpy.init()
    node = Scenario(args[0])
    try:
        rc = node.run()
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
    sys.exit(rc)


if __name__ == '__main__':
    main()
