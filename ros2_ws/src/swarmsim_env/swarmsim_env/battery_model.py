"""swarmsim battery model (custom, labelled; Phase 4). Replaces PX4 SITL's linear drain for the swarm.

What PX4 v1.18 SITL does (battery_simulator): state of charge falls linearly with time
(SIM_BAT_DRAIN seconds for a full pack), whatever the drone does, and stops at SIM_BAT_MIN_PCT
(50 % default); voltage follows from charge with no load sag. That is not realistic and we do not
present it as such (SIM_VS_REALITY #11).

This model, per drone:
  load     each rotor's commanded speed w (Gazebo /drone_k/command/motor_speed, rad/s) ->
           thrust T = kf w^2 -> ideal induced power T^1.5 / sqrt(2 rho A) -> electrical power
           / (figure of merit * motor+ESC efficiency), plus a constant avionics load.
  pack     4S LiPo, Thevenin model: V = OCV(SoC) - I R0 - V1,  dV1/dt = -V1/(R1 C1) + I/C1,
           dSoC/dt = -I / Q. OCV(SoC) from a typical LiPo cell curve. Solved for I at the
           requested power each step, so the current rises as the voltage sags.
  not modelled: temperature, ageing, Peukert / rate capacity loss, cell imbalance.
Outputs /drone_k/sim/battery (sensor_msgs/BatteryState). With px4_link (default on) it tells PX4
when the pack is critical by injecting PX4's own "battery empty" failure, so PX4's battery
failsafe acts on this model; PX4's internal SITL battery is held at 100 % (config/px4_sitl_params.txt).
"""
import json
import math
import threading
import time

import numpy as np
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import BatteryState
from std_msgs.msg import String
from px4_msgs.msg import VehicleCommand

from .common import EVENTS_QOS, LATCHED, PX4_QOS, load_swarm

SOC = [0.0, 0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 1.00]
OCV_CELL = [3.27, 3.61, 3.69, 3.73, 3.77, 3.79, 3.82, 3.87, 3.92, 3.97, 4.06, 4.20]


class Pack:
    def __init__(self, cells=4, capacity_ah=5.0, r0=0.024, r1=0.012, c1=1700.0, soc=1.0):
        self.cells, self.q, self.r0, self.r1, self.c1 = cells, capacity_ah * 3600.0, r0, r1, c1
        self.soc, self.v1, self.i = soc, 0.0, 0.0
        self.v = self.ocv()

    def ocv(self):
        return self.cells * float(np.interp(self.soc, SOC, OCV_CELL))

    def step(self, power_w, dt):
        e = self.ocv() - self.v1
        disc = e * e - 4 * self.r0 * power_w
        # beyond the pack's maximum power: deliver what it can (voltage collapses to e/2)
        self.i = (e - math.sqrt(disc)) / (2 * self.r0) if disc > 0 else e / (2 * self.r0)
        self.v1 += (-self.v1 / (self.r1 * self.c1) + self.i / self.c1) * dt
        self.soc = max(0.0, self.soc - self.i * dt / self.q)
        self.v = self.ocv() - self.i * self.r0 - self.v1
        return self.v, self.i


class BatteryModel(Node):
    def __init__(self):
        super().__init__('battery_model')
        p = lambda n, v: self.declare_parameter(n, v).value  # noqa: E731
        self.sw = load_swarm(p('swarm_json', '') or None)
        self.cfg = {k: p(k, v) for k, v in {
            'cells': 4, 'capacity_ah': 5.0, 'r0_ohm': 0.024, 'r1_ohm': 0.012, 'c1_f': 1700.0,
            'motor_constant': 8.54858e-06, 'rotor_radius_m': 0.127, 'air_density': 1.15,
            'figure_of_merit': 0.65, 'drive_efficiency': 0.80, 'avionics_w': 12.0,
            'warn_soc': 0.25, 'critical_soc': 0.12, 'px4_link': True, 'start_soc': 1.0}.items()}
        # Phase 7 domain randomization: swarm.json drone 'variation' {'capacity_x': 0.9} scales the pack
        self.cap_x = {d['name']: float(d.get('variation', {}).get('capacity_x', 1.0)) for d in self.sw['drones']}
        self.packs, self.w, self.drain, self.flags, self.pub, self.cmd = {}, {}, {}, {}, {}, {}
        self.nonce = {}
        self.lock = threading.Lock()
        from gz.transport13 import Node as GzNode
        from gz.msgs10.actuators_pb2 import Actuators
        self.gz = GzNode()
        for d in self.sw['drones']:
            n, k = d['name'], d['id']
            self.packs[n] = self.new_pack(n)
            self.w[n], self.drain[n], self.flags[n] = [0.0] * 4, 1.0, set()
            self.pub[n] = self.create_publisher(BatteryState, f'/{n}/sim/battery', 10)
            self.cmd[n] = (k, self.create_publisher(VehicleCommand, f'/{n}/fmu/in/vehicle_command', PX4_QOS))
            self.gz.subscribe(Actuators, f'/{n}/command/motor_speed', lambda m, n=n: self.on_motors(n, m))
        self.pub_event = self.create_publisher(String, '/swarm/events', EVENTS_QOS)
        self.create_subscription(String, '/swarm/env_state', self.on_state, LATCHED)
        self.last = None
        self.create_timer(0.05, self.tick)
        self.get_logger().info('battery model up (custom: Thevenin LiPo + rotor power)')

    def new_pack(self, n=None):
        c = self.cfg
        cap = c['capacity_ah'] * self.cap_x.get(n, 1.0)
        return Pack(c['cells'], cap, c['r0_ohm'], c['r1_ohm'], c['c1_f'], c['start_soc'])

    def on_motors(self, n, m):
        with self.lock:
            self.w[n] = list(m.velocity)[:4] + [0.0] * max(0, 4 - len(m.velocity))

    def on_state(self, msg):
        st = json.loads(msg.data)
        with self.lock:
            for n, d in st.get('drones', {}).items():
                b = d.get('battery', {})
                if n not in self.packs:
                    continue
                key = (b.get('nonce'), b.get('reset'))
                if key != self.nonce.get(n):
                    self.nonce[n] = key
                    if 'reset' in b:
                        self.packs[n], self.flags[n] = self.new_pack(), set()
                    if 'set_soc' in b:
                        self.packs[n].soc = float(b['set_soc'])
                        self.flags[n] = set()
                self.drain[n] = float(b.get('drain_x', 1.0))

    def power(self, ws):
        c = self.cfg
        area = math.pi * c['rotor_radius_m'] ** 2
        p = 0.0
        for w in ws:
            t = c['motor_constant'] * w * w
            p += t ** 1.5 / math.sqrt(2 * c['air_density'] * area)
        return p / (c['figure_of_merit'] * c['drive_efficiency']) + c['avionics_w']

    def event(self, n, action, msg):
        self.pub_event.publish(String(data=json.dumps({
            't_sim': self.get_clock().now().nanoseconds * 1e-9, 't_wall': time.time(), 'target': n,
            'action': action, 'args': '', 'ok': True, 'message': msg, 'source': 'battery_model'})))
        self.get_logger().warn(f'{n}: {msg}')

    def tick(self):
        now = self.get_clock().now().nanoseconds * 1e-9
        if self.last is None or now <= self.last:
            self.last = now
            return
        dt = min(0.5, now - self.last)
        self.last = now
        c = self.cfg
        with self.lock:
            for n, pack in self.packs.items():
                pw = self.power(self.w[n]) * self.drain[n]
                v, i = pack.step(pw, dt)
                m = BatteryState()
                m.header.stamp = self.get_clock().now().to_msg()
                m.voltage, m.current, m.percentage = float(v), float(-i), float(pack.soc)
                m.charge = float(pack.soc * c['capacity_ah'])
                m.capacity = m.design_capacity = float(c['capacity_ah'])
                m.power_supply_technology = BatteryState.POWER_SUPPLY_TECHNOLOGY_LIPO
                m.present = True
                m.cell_voltage = [float(v / c['cells'])] * int(c['cells'])
                m.location = 'swarmsim battery_model (custom)'
                self.pub[n].publish(m)
                f = self.flags[n]
                if pack.soc <= c['warn_soc'] and 'warn' not in f:
                    f.add('warn')
                    self.event(n, 'battery_low', f'battery low: {pack.soc:.0%}, {v:.1f} V at {i:.0f} A')
                if pack.soc <= c['critical_soc'] and 'crit' not in f:
                    f.add('crit')
                    self.event(n, 'battery_critical', f'battery critical: {pack.soc:.0%}, {v:.1f} V'
                               + (' -> PX4 told the battery is empty' if c['px4_link'] else ''))
                    if c['px4_link']:
                        self.tell_px4_empty(n)

    def tell_px4_empty(self, n):
        k, pub = self.cmd[n]
        m = VehicleCommand()
        m.timestamp = int(self.get_clock().now().nanoseconds / 1000)
        m.command = VehicleCommand.VEHICLE_CMD_INJECT_FAILURE
        m.param1, m.param2, m.param3 = 100.0, 1.0, 0.0         # unit battery, type off
        m.target_system, m.target_component, m.source_system, m.source_component = k, 1, 1, 1
        m.from_external = True
        for _ in range(3):
            pub.publish(m)


def main():
    rclpy.init()
    node = BatteryModel()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
