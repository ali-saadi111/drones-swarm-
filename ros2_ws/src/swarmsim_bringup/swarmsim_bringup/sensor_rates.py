"""Measure sensor topic rates and the real-time factor over a fixed wall-clock window.

For each topic: wall-clock rate (what `ros2 topic hz` reports) and simulation-time rate (from
message header stamps; this is what the sensor is configured for). RTF comes from /clock:
simulated seconds elapsed / wall seconds elapsed.

  ros2 run swarmsim_bringup sensor_rates --ros-args -p duration_s:=60.0 \
      -p image_topics:="['/cam/image']" -p cloud_topics:="['/lidar/points']"

Prints 'SENSOR_RATES {json}'.
"""
import json
import sys
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import Image, PointCloud2


class Counter:
    def __init__(self):
        self.n = 0
        self.first_wall = None
        self.last_wall = None
        self.first_stamp = None
        self.last_stamp = None
        self.bytes = 0

    def add(self, stamp_s, nbytes):
        w = time.monotonic()
        if self.first_wall is None:
            self.first_wall, self.first_stamp = w, stamp_s
        self.last_wall, self.last_stamp = w, stamp_s
        self.n += 1
        self.bytes += nbytes

    def summary(self):
        if self.n < 2:
            return {'msgs': self.n, 'wall_hz': 0.0, 'sim_hz': 0.0}
        dw = self.last_wall - self.first_wall
        ds = self.last_stamp - self.first_stamp
        return {'msgs': self.n,
                'wall_hz': round((self.n - 1) / dw, 2) if dw > 0 else 0.0,
                'sim_hz': round((self.n - 1) / ds, 2) if ds > 0 else 0.0,
                'mbit_s_wall': round(self.bytes * 8 / 1e6 / dw, 1) if dw > 0 else 0.0}


class SensorRates(Node):
    def __init__(self):
        super().__init__('sensor_rates')
        self.declare_parameter('duration_s', 60.0)
        self.declare_parameter('warmup_s', 5.0)
        self.declare_parameter('image_topics', [''])
        self.declare_parameter('cloud_topics', [''])
        self.duration = float(self.get_parameter('duration_s').value)
        self.warmup = float(self.get_parameter('warmup_s').value)
        self.start_wall = time.monotonic()
        self.counters = {}
        for t in self.get_parameter('image_topics').value:
            if t:
                self._sub(Image, t)
        for t in self.get_parameter('cloud_topics').value:
            if t:
                self._sub(PointCloud2, t)
        self.clock_first = None   # (wall, sim)
        self.clock_last = None
        self.create_subscription(Clock, '/clock', self.on_clock, 10)

    def measuring(self):
        return time.monotonic() - self.start_wall >= self.warmup

    def _sub(self, typ, topic):
        c = Counter()
        self.counters[topic] = c

        def cb(msg, c=c):
            if self.measuring():
                st = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9
                c.add(st, len(msg.data))
        self.create_subscription(typ, topic, cb, qos_profile_sensor_data)

    def on_clock(self, msg):
        if not self.measuring():
            return
        s = msg.clock.sec + msg.clock.nanosec * 1e-9
        w = time.monotonic()
        if self.clock_first is None:
            self.clock_first = (w, s)
        self.clock_last = (w, s)

    def done(self):
        return time.monotonic() - self.start_wall >= self.warmup + self.duration

    def report(self):
        out = {'duration_s': self.duration, 'topics': {t: c.summary() for t, c in self.counters.items()}}
        if self.clock_first and self.clock_last and self.clock_last[0] > self.clock_first[0]:
            out['rtf'] = round((self.clock_last[1] - self.clock_first[1]) /
                               (self.clock_last[0] - self.clock_first[0]), 3)
        else:
            out['rtf'] = None
        return out


def main():
    rclpy.init()
    node = SensorRates()
    while rclpy.ok() and not node.done():
        rclpy.spin_once(node, timeout_sec=0.05)
    print('SENSOR_RATES ' + json.dumps(node.report(), sort_keys=True), flush=True)
    node.destroy_node()
    rclpy.try_shutdown()
    sys.exit(0)


if __name__ == '__main__':
    main()
