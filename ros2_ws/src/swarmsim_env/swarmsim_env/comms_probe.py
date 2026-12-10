"""Measure the radio link the relay gives (Phase 4 acceptance): loss, latency, jitter, throughput.

Sends from every drone at rate_hz with payload_bytes to "all" for duration_s, listens on every
drone's rx, and compares what arrived with what the relay was configured to do. Test tool only:
it reads all drones' radio topics, which autonomy code must never do.
Prints COMMS_PROBE {json}.
"""
import json
import statistics
import time

import rclpy
from rclpy.node import Node
from std_msgs.msg import String

from swarmsim_interfaces.msg import RadioPacket
from .common import LATCHED, load_swarm
from .comms_relay import RADIO_QOS


class Probe(Node):
    def __init__(self):
        super().__init__('comms_probe')
        p = lambda n, v: self.declare_parameter(n, v).value  # noqa: E731
        self.rate, self.size, self.duration = p('rate_hz', 20.0), int(p('payload_bytes', 200)), p('duration_s', 60.0)
        if self.size == 12:
            self.size = 13                      # 12 bytes is the beacon's packet size
        self.sw = load_swarm()
        self.names = [d['name'] for d in self.sw['drones']]
        self.cfg = None
        self.relay = None
        self.seq = {n: 0 for n in self.names}
        self.sent = {}
        self.rx = {}
        self.pubs = {n: self.create_publisher(RadioPacket, f'/{n}/radio/tx', RADIO_QOS) for n in self.names}
        for n in self.names:
            self.create_subscription(RadioPacket, f'/{n}/radio/rx', lambda m, n=n: self.on_rx(n, m), RADIO_QOS)
        self.create_subscription(String, '/swarm/env_state', lambda m: setattr(self, 'cfg', json.loads(m.data)['comms']), LATCHED)
        self.create_subscription(String, '/swarm/comms/stats', lambda m: setattr(self, 'relay', json.loads(m.data)), 10)

    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def on_rx(self, dst, m):
        if len(m.payload) != self.size or m.seq > self.seq.get(m.src, 0):   # someone else's packet (beacon)
            return
        t = self.now()
        lat = (t - (m.stamp.sec + m.stamp.nanosec * 1e-9)) * 1000
        self.rx.setdefault(f'{m.src}>{dst}', []).append((m.seq, lat, t, len(m.payload)))

    def run(self):
        while self.now() == 0:
            rclpy.spin_once(self, timeout_sec=0.1)
        # wait until the relay has matched every sender and receiver: packets published before
        # discovery completes are dropped by DDS and would count as radio loss
        import time as _t
        deadline = _t.time() + 15
        while _t.time() < deadline and not (all(p.get_subscription_count() > 0 for p in self.pubs.values())
                                            and all(s.get_publisher_count() > 0 for s in self.subscriptions
                                                    if s.topic_name.endswith('/radio/rx'))):
            rclpy.spin_once(self, timeout_sec=0.1)
        for _ in range(20):
            rclpy.spin_once(self, timeout_sec=0.1)
        t0, nxt, period = self.now(), self.now(), 1.0 / self.rate
        payload = bytes(range(256)) * (self.size // 256 + 1)
        while self.now() - t0 < self.duration:
            if self.now() >= nxt:
                nxt += period
                for n in self.names:
                    self.seq[n] += 1
                    m = RadioPacket(src=n, dst='all', seq=self.seq[n], payload=list(payload[:self.size]))
                    m.stamp = self.get_clock().now().to_msg()
                    self.pubs[n].publish(m)
            rclpy.spin_once(self, timeout_sec=0.001)
        end = self.now() + 2.0
        while self.now() < end:
            rclpy.spin_once(self, timeout_sec=0.01)
        links = {}
        for s in self.names:
            for d in self.names:
                if s == d:
                    continue
                r = self.rx.get(f'{s}>{d}', [])
                seqs = {x[0] for x in r}
                lats = [x[1] for x in r]
                links[f'{s}>{d}'] = {'sent': self.seq[s], 'received': len(seqs), 'loss': round(1 - len(seqs) / max(1, self.seq[s]), 4),
                                     'latency_ms': round(statistics.mean(lats), 2) if lats else None,
                                     'jitter_ms': round(statistics.pstdev(lats), 2) if len(lats) > 1 else None,
                                     'kbps': round(sum(x[3] for x in r) * 8 / self.duration / 1000, 1)}
        out = {'config': self.cfg, 'rate_hz': self.rate, 'payload_bytes': self.size, 'duration_s': self.duration,
               'links': links, 'relay': self.relay}
        print('COMMS_PROBE ' + json.dumps(out), flush=True)


def main():
    rclpy.init()
    node = Probe()
    try:
        node.run()
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
