"""Pause / resume the simulation from the dashboard (Space). DECISIONS D-037.

Pausing Gazebo stops the sim clock; PX4 SITL (lockstep), the autonomy and every swarmsim node run
on that clock, so nothing times out: tools/phase6_pause_test.sh paused 2 hovering drones for 19 s
of wall time with no failsafe and 3 cm hover error. Nodes on wall time (the dashboard itself) keep
running and must show the pause.
  /swarm/sim_control  std_msgs/String JSON in: {"pause": true|false} or {"cmd": "toggle"}
  /swarm/sim_state    std_msgs/String JSON out (latched, and 1 Hz): {"paused": bool, "world": name}
"""
import json
import os
import subprocess
import sys

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import String

LATCHED = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)


class SimControl(Node):
    def __init__(self):
        super().__init__('sim_control')
        sw = os.environ.get('SWARM_JSON')
        world = json.load(open(sw)).get('world') if sw and os.path.exists(sw) else None
        self.world = self.declare_parameter('world', world or 'langnau').value
        self.paused = False
        self.pub = self.create_publisher(String, '/swarm/sim_state', LATCHED)
        self.create_subscription(String, '/swarm/sim_control', self.on_cmd, 10)
        self.create_timer(1.0, self.publish)          # wall-time timer would stop with the sim: see main()
        self.publish()

    def on_cmd(self, m):
        try:
            c = json.loads(m.data)
        except ValueError:
            return
        want = (not self.paused) if c.get('cmd') == 'toggle' else bool(c.get('pause'))
        r = subprocess.run(['gz', 'service', '-s', f'/world/{self.world}/control', '--reqtype', 'gz.msgs.WorldControl',
                            '--reptype', 'gz.msgs.Boolean', '--timeout', '3000', '--req', f'pause: {str(want).lower()}'],
                           capture_output=True, text=True)
        if 'true' in r.stdout:
            self.paused = want
            self.get_logger().info('simulation paused' if want else 'simulation resumed')
        else:
            self.get_logger().warn(f'world control failed: {r.stdout.strip()} {r.stderr.strip()}')
        self.publish()

    def publish(self):
        self.pub.publish(String(data=json.dumps({'paused': self.paused, 'world': self.world})))


def main():
    rclpy.init(args=sys.argv)
    n = SimControl()     # use_sim_time stays false here: its 1 Hz state must keep coming while paused
    try:
        rclpy.spin(n)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        n.destroy_node()
        rclpy.try_shutdown()
