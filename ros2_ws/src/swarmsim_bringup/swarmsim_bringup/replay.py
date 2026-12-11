"""Replay a recorded dashboard bag into the same dashboard (DECISIONS D-036).

Plays every topic of the bag (recorded by tools/swarm.sh --record: the dashboard topics and /clock)
on its original name and type, so the dashboard cannot tell replay from live, except for:
  /replay/state    std_msgs/String JSON, 4 Hz: {"pos": s, "dur": s, "playing": bool, "rate": x,
                   "sim_t": s, "epoch": n, "marks": [{"pos": s, "t": sim s, "severity": .., "text": ..}]}
                   epoch grows on every seek (the dashboard then clears its history)
  /replay/control  std_msgs/String JSON in: {"cmd": "play"|"pause"|"toggle"|"seek", "pos": s, "rate": x}
Run: ros2 run swarmsim_bringup replay --ros-args -p bag:=BAG_DIR [-p rate:=1.0 -p loop:=false]
"""
import json
import sys
import time

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.serialization import deserialize_message
from rosbag2_py import ConverterOptions, SequentialReader, StorageOptions
from rosidl_runtime_py.utilities import get_message
from std_msgs.msg import String

SEVERITY = {'critical': 'critical', 'warning': 'warning', 'info': 'info'}
STATE_TOPICS = ('/swarm/env_state', '/swarm/sim_state', '/gcs/map_preview', '/swarm/telemetry')  # latest matters
STATE_PREFIX = '/dash/'                                                   # camera images too
EVENT_TOPICS = ('/gcs/events', '/swarm/events')                             # every one matters


def open_reader(path):
    r = SequentialReader()
    r.open(StorageOptions(uri=path), ConverterOptions('', ''))
    return r


class Replay(Node):
    def __init__(self):
        super().__init__('replay')
        self.path = self.declare_parameter('bag', '').value
        parts = self.path.rstrip('/').split('/')
        self.name = parts[-2] if parts[-1] == 'bag' and len(parts) > 1 else parts[-1]   # run dir name
        self.rate = float(self.declare_parameter('rate', 1.0).value)
        self.loop = bool(self.declare_parameter('loop', False).value)
        self.playing = bool(self.declare_parameter('autoplay', True).value)
        r = open_reader(self.path)
        self.types = {t.name: t.type for t in r.get_all_topics_and_types()}
        self.pubs = {}
        for name, typ in self.types.items():
            if name.startswith('/replay/'):
                continue
            self.pubs[name] = self.create_publisher(get_message(typ), name, 10)
        # pre-scan: bag span and the event marks for the timeline
        self.t0 = self.t1 = None
        self.marks = []
        self.state_ts = {t: [] for t in self.types if t in STATE_TOPICS or t.startswith(STATE_PREFIX)}    # timestamps, for seeks
        self.event_msgs = []                                                # (ts, topic, data)
        while r.has_next():
            topic, data, ts = r.read_next()
            if topic in self.state_ts:
                self.state_ts[topic].append(ts)
            if topic in EVENT_TOPICS:
                self.event_msgs.append((ts, topic, data))
            self.t0 = ts if self.t0 is None else min(self.t0, ts)
            self.t1 = ts if self.t1 is None else max(self.t1, ts)
            if topic in ('/gcs/events', '/swarm/events'):
                try:
                    e = json.loads(deserialize_message(data, String).data)
                except ValueError:
                    continue
                if topic == '/gcs/events':
                    sev, text, t = SEVERITY.get(e.get('severity'), 'info'), e.get('ev', ''), e.get('t')
                else:
                    sev = 'warning' if e.get('ok') else 'critical'
                    text, t = f"{e.get('target')}: {str(e.get('action', '')).replace('_', ' ')}", e.get('t_sim')
                self.marks.append({'ts': ts, 't': t, 'severity': sev, 'text': text})
        self.t0 = self.t0 or 0
        self.t1 = self.t1 or 0
        for m in self.marks:
            m['pos'] = round((m.pop('ts') - self.t0) * 1e-9, 2)
        self.dur = (self.t1 - self.t0) * 1e-9
        self.reader = open_reader(self.path)
        self.pos = 0.0
        self.pending = None
        self.epoch = 0
        self.sim_t = None
        self.wall = time.monotonic()
        self.pub_state = self.create_publisher(String, '/replay/state', 10)
        self.create_subscription(String, '/replay/control', self.on_control, 10)
        self.create_timer(0.02, self.step)
        self.create_timer(0.25, self.state)
        self.get_logger().info(f'replay {self.path}: {self.dur:.0f} s, {len(self.pubs)} topics, {len(self.marks)} events')

    def on_control(self, m):
        try:
            c = json.loads(m.data)
        except ValueError:
            return
        cmd = c.get('cmd')
        if 'rate' in c:
            self.rate = max(0.1, min(8.0, float(c['rate'])))
        if cmd == 'play':
            if self.pos >= self.dur - 0.05:
                self.seek(0.0)
            self.playing = True
        elif cmd == 'pause':
            self.playing = False
        elif cmd == 'toggle':
            self.playing = not self.playing
        elif cmd == 'seek':
            self.seek(float(c.get('pos', 0.0)))
        self.state()

    def seek(self, pos):
        self.pos = max(0.0, min(self.dur, pos))
        at = self.t0 + int(self.pos * 1e9)
        self.epoch += 1
        self.state()                                  # the dashboard clears its history first
        time.sleep(0.3)                               # let that arrive before the re-sent state
        for ts, topic, data in self.event_msgs:
            if ts <= at:
                self.pubs[topic].publish(deserialize_message(data, get_message(self.types[topic])))
        for topic, stamps in self.state_ts.items():
            before = [s for s in stamps if s <= at]
            if not before:
                continue
            self.reader.seek(before[-1])
            while self.reader.has_next():
                tp, data, ts = self.reader.read_next()
                if tp == topic:
                    self.pubs[topic].publish(deserialize_message(data, get_message(self.types[topic])))
                    break
        self.reader.seek(at)
        self.pending = None

    def step(self):
        now = time.monotonic()
        dt, self.wall = now - self.wall, now
        if not self.playing:
            return
        self.pos = min(self.dur, self.pos + dt * self.rate)
        limit = self.t0 + int(self.pos * 1e9)
        while True:
            if self.pending is None:
                if not self.reader.has_next():
                    break
                self.pending = self.reader.read_next()
            topic, data, ts = self.pending
            if ts > limit:
                break
            self.pending = None
            pub = self.pubs.get(topic)
            if pub is None:
                continue
            msg = deserialize_message(data, get_message(self.types[topic]))
            if topic == '/clock':
                self.sim_t = msg.clock.sec + msg.clock.nanosec * 1e-9
            pub.publish(msg)
        if self.pos >= self.dur:
            if self.loop:
                self.seek(0.0)
            else:
                self.playing = False

    def state(self):
        self.pub_state.publish(String(data=json.dumps({
            'pos': round(self.pos, 2), 'dur': round(self.dur, 2), 'playing': self.playing, 'rate': self.rate,
            'sim_t': None if self.sim_t is None else round(self.sim_t, 2), 'epoch': self.epoch,
            'bag': self.name, 'marks': self.marks})))


def main():
    rclpy.init(args=sys.argv)
    n = Replay()
    try:
        rclpy.spin(n)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        n.destroy_node()
        rclpy.try_shutdown()
