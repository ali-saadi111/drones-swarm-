"""Shared helpers for the swarmsim environment nodes (Phase 4)."""
import json
import os
import subprocess

from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy

REPO = os.environ.get('SWARMSIM_ROOT', os.path.expanduser('~/dev/swarmsim'))
PX4_BUILD = os.path.join(REPO, 'external/PX4-Autopilot/build/px4_sitl_default')

# PX4's offboard example QoS (best effort, transient local, depth 1)
PX4_QOS = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                     history=HistoryPolicy.KEEP_LAST, depth=1)
# Latched state: late joiners get the last value
LATCHED = QoSProfile(reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                     history=HistoryPolicy.KEEP_LAST, depth=1)
EVENTS_QOS = QoSProfile(reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                        history=HistoryPolicy.KEEP_LAST, depth=50)


def load_swarm(path=None):
    """The run's swarm.json (drones, world name, anchor)."""
    for p in (path, os.path.join(os.environ.get('RUN_DIR', ''), 'swarm.json'),
              os.path.join(REPO, 'worlds/generated/swarm.json')):
        if p and os.path.isfile(p):
            with open(p) as f:
                sw = json.load(f)
            if 'world_name' not in sw:          # the gz world name, as in the SDF (gz topics use it)
                sw['world_name'] = sw.get('world', 'default')
                try:
                    import re
                    m = re.search(r'<world name="([^"]+)"', open(sw['world_sdf']).read(4096))
                    if m:
                        sw['world_name'] = m.group(1)
                except (OSError, KeyError):
                    pass
            return sw
    raise FileNotFoundError('swarm.json not found (set RUN_DIR or run tools/swarm_config.py)')


def parse_kv(s):
    """'a=1 b=x' -> {'a': '1', 'b': 'x'}"""
    out = {}
    for tok in (s or '').split():
        if '=' in tok:
            k, v = tok.split('=', 1)
            out[k.strip()] = v.strip()
    return out


def px4_param_set(instance, name, value):
    """Set a PX4 parameter on a running SITL instance (the same tool swarm.sh uses)."""
    r = subprocess.run([os.path.join(PX4_BUILD, 'bin/px4-param'), '--instance', str(instance), 'set', name, str(value)],
                       cwd=os.path.join(PX4_BUILD, 'rootfs'), capture_output=True, text=True, timeout=10)
    return r.returncode == 0, (r.stdout + r.stderr).strip()[-200:]


class Gz:
    """Minimal gz-transport publisher for string / int commands to Gazebo plugins."""

    def __init__(self):
        from gz.transport13 import Node as GzNode
        from gz.msgs10.stringmsg_pb2 import StringMsg
        from gz.msgs10.int32_pb2 import Int32
        self.node = GzNode()
        self.StringMsg, self.Int32 = StringMsg, Int32
        self.pubs = {}

    def _pub(self, topic, cls):
        if topic not in self.pubs:
            self.pubs[topic] = self.node.advertise(topic, cls)
        return self.pubs[topic]

    def send_str(self, topic, text):
        m = self.StringMsg()
        m.data = text
        return self._pub(topic, self.StringMsg).publish(m)

    def send_int(self, topic, value):
        m = self.Int32()
        m.data = int(value)
        return self._pub(topic, self.Int32).publish(m)
