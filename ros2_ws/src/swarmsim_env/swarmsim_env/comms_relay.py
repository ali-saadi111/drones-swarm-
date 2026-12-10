"""Drone-to-drone radio emulation (Phase 4). The only path between drones.

  /drone_N/radio/tx  (swarmsim_interfaces/RadioPacket, dst "all" or "drone_M")
      -> relay -> /drone_M/radio/rx  for every receiver M != N the packet survives to

Per packet and receiver, using the drones' TRUE positions from Gazebo (dynamic_pose/info):
  loss     p = 1 - (1 - loss) * (1 - p_range(d));  p_range = logistic, 50 % at range_m, ~100 % at
           max_range_m (and beyond: always lost); a radio that is down sends and hears nothing.
  delay    queueing behind the sender's earlier packets at bw_kbps (shared per sender; a backlog
           over 1 s is dropped as queue overflow) + transmit time (bytes * 8 / bw) + latency_ms
           + jitter (normal, sd jitter_ms, floored at 0).
All randomness from one seeded generator (comms seed), so a run with the same traffic and seed
repeats. This is a statistical link model: no terrain shadowing, multipath, interference or
antenna patterns (SIM_VS_REALITY #21). The PX4 <-> companion link (uXRCE-DDS) is not degraded.
"""
import heapq
import json
import math
import threading

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from std_msgs.msg import String

from swarmsim_interfaces.msg import RadioPacket
from .common import LATCHED, load_swarm

RADIO_QOS = QoSProfile(reliability=ReliabilityPolicy.RELIABLE, history=HistoryPolicy.KEEP_LAST, depth=500)
DEFAULT = {'range_m': 400.0, 'max_range_m': 800.0, 'loss': 0.01, 'latency_ms': 20.0, 'jitter_ms': 5.0,
           'bw_kbps': 250.0, 'seed': 1}


def p_range(d, r50, rmax):
    if d >= rmax:
        return 1.0
    s = max(1.0, (rmax - r50) / 4.6)          # ~1 % at r50 - 4.6 s, ~99 % at rmax
    return 1.0 / (1.0 + math.exp(-(d - r50) / s))


class CommsRelay(Node):
    def __init__(self):
        super().__init__('comms_relay')
        self.sw = load_swarm(self.declare_parameter('swarm_json', '').value or None)
        self.names = [d['name'] for d in self.sw['drones']]
        self.cfg = dict(DEFAULT)
        self.down = set()
        self.seed = None
        self.rng = np.random.default_rng(1)
        self.pos = {}
        self.lock = threading.Lock()
        self.queue = []               # (deliver_at_s, counter, dst, packet)
        self.counter = 0
        self.busy_until = {n: 0.0 for n in self.names}
        self.stats = {}
        self.pubs = {n: self.create_publisher(RadioPacket, f'/{n}/radio/rx', RADIO_QOS) for n in self.names}
        for n in self.names:
            self.create_subscription(RadioPacket, f'/{n}/radio/tx', lambda m, n=n: self.on_tx(n, m), RADIO_QOS)
        self.create_subscription(String, '/swarm/env_state', self.on_state, LATCHED)
        self.pub_stats = self.create_publisher(String, '/swarm/comms/stats', 10)
        self.create_timer(0.002, self.flush)
        self.create_timer(2.0, self.publish_stats)
        from gz.transport13 import Node as GzNode
        from gz.msgs10.pose_v_pb2 import Pose_V
        self.gz = GzNode()
        self.gz.subscribe(Pose_V, f"/world/{self.sw['world_name']}/dynamic_pose/info", self.on_pose)
        self.get_logger().info(f'comms relay up for {len(self.names)} drones')

    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def on_pose(self, msg):
        with self.lock:
            for p in msg.pose:
                if p.name in self.busy_until:
                    self.pos[p.name] = (p.position.x, p.position.y, p.position.z)

    def on_state(self, m):
        st = json.loads(m.data)
        with self.lock:
            old = dict(self.cfg)
            self.cfg.update(st.get('comms', {}))
            if self.cfg != old:
                self.stats = {}           # counters are per configuration, so expected values match
            self.down = {n for n, d in st.get('drones', {}).items() if d.get('comms') == 'down'}
            if self.cfg.get('seed') != self.seed:
                self.seed = self.cfg.get('seed')
                self.rng = np.random.default_rng(int(self.seed))

    def link_stats(self, src, dst):
        return self.stats.setdefault(f'{src}>{dst}', {'sent': 0, 'delivered': 0, 'lost_range': 0, 'lost_random': 0,
                                                      'lost_down': 0, 'lost_queue': 0, 'lat_sum_ms': 0.0,
                                                      'p_expected_sum': 0.0, 'dist_m': None})

    def on_tx(self, src, pkt):
        if pkt.src != src:   # a drone can only send as itself
            pkt.src = src
        now = self.now()
        with self.lock:
            c = self.cfg
            dsts = [n for n in self.names if n != src] if pkt.dst in ('all', '') else [pkt.dst]
            nbytes = len(pkt.payload) + 32                    # + header overhead
            tx_s = nbytes * 8 / (c['bw_kbps'] * 1000.0)
            start = max(now, self.busy_until[src])
            backlog = start - now
            self.busy_until[src] = start + tx_s if backlog <= 1.0 else self.busy_until[src]
            for dst in dsts:
                if dst not in self.pubs:
                    continue
                s = self.link_stats(src, dst)
                s['sent'] += 1
                if src in self.down or dst in self.down:
                    s['lost_down'] += 1
                    continue
                if backlog > 1.0:
                    s['lost_queue'] += 1
                    continue
                a, b = self.pos.get(src), self.pos.get(dst)
                d = math.dist(a, b) if a and b else 0.0
                s['dist_m'] = round(d, 1)
                pr = p_range(d, c['range_m'], c['max_range_m'])
                p = 1 - (1 - c['loss']) * (1 - pr)
                s['p_expected_sum'] += p
                u = self.rng.random()
                if u < p:
                    s['lost_range' if u < pr else 'lost_random'] += 1
                    continue
                delay = backlog + tx_s + max(0.0, (c['latency_ms'] + c['jitter_ms'] * self.rng.standard_normal()) / 1000)
                self.counter += 1
                heapq.heappush(self.queue, (now + delay, self.counter, dst, pkt))

    def flush(self):
        now = self.now()
        out = []
        with self.lock:
            while self.queue and self.queue[0][0] <= now:
                _, _, dst, pkt = heapq.heappop(self.queue)
                out.append((dst, pkt))
                s = self.link_stats(pkt.src, dst)
                s['delivered'] += 1
                s['lat_sum_ms'] += (now - (pkt.stamp.sec + pkt.stamp.nanosec * 1e-9)) * 1000
        for dst, pkt in out:
            self.pubs[dst].publish(pkt)

    def publish_stats(self):
        with self.lock:
            out = {'config': self.cfg, 'down': sorted(self.down), 'links': {}}
            for k, s in self.stats.items():
                n = max(1, s['sent'])
                out['links'][k] = {'sent': s['sent'], 'delivered': s['delivered'],
                                   'loss': round(1 - s['delivered'] / n, 4),
                                   'loss_expected': round(s['p_expected_sum'] / n, 4),
                                   'latency_ms': round(s['lat_sum_ms'] / max(1, s['delivered']), 2),
                                   'dist_m': s['dist_m'], 'lost_down': s['lost_down'], 'lost_queue': s['lost_queue']}
        self.pub_stats.publish(String(data=json.dumps(out)))


def main():
    rclpy.init()
    node = CommsRelay()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
