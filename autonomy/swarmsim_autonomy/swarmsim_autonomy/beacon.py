"""Minimal on-board node: broadcasts this drone's position over the radio twice a second and keeps
what it hears from the others. Runs in the drone's namespace (ros2 run ... --ros-args -r __ns:=/drone_k),
so every topic name below is relative: it can only ever reach its own drone."""
import json
import struct

import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from px4_msgs.msg import VehicleLocalPosition
from swarmsim_interfaces.msg import RadioPacket

PX4_QOS = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                     history=HistoryPolicy.KEEP_LAST, depth=1)
RADIO_QOS = QoSProfile(reliability=ReliabilityPolicy.RELIABLE, history=HistoryPolicy.KEEP_LAST, depth=500)


class Beacon(Node):
    def __init__(self):
        super().__init__('beacon')
        self.me = self.get_namespace().strip('/')
        self.pos, self.seq, self.heard = None, 0, {}
        self.create_subscription(VehicleLocalPosition, 'fmu/out/vehicle_local_position_v1',
                                 lambda m: setattr(self, 'pos', (m.x, m.y, m.z)), PX4_QOS)
        self.create_subscription(RadioPacket, 'radio/rx', self.on_rx, RADIO_QOS)
        self.tx = self.create_publisher(RadioPacket, 'radio/tx', RADIO_QOS)
        self.create_timer(0.5, self.send)
        self.create_timer(10.0, lambda: self.get_logger().info(f'heard from {json.dumps(self.heard)}'))

    def send(self):
        if self.pos is None:
            return
        self.seq += 1
        m = RadioPacket(src=self.me, dst='all', seq=self.seq, payload=list(struct.pack('<3f', *self.pos)))
        m.stamp = self.get_clock().now().to_msg()
        self.tx.publish(m)

    def on_rx(self, m):
        self.heard[m.src] = self.heard.get(m.src, 0) + 1


def main():
    rclpy.init()
    n = Beacon()
    try:
        rclpy.spin(n)
    except KeyboardInterrupt:
        pass
    finally:
        n.destroy_node()
        rclpy.try_shutdown()
