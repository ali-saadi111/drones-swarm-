"""Phase 1 acceptance: arm, take off to 5 m, hover 30 s, land, disarm.

Uses only ROS 2 topics (uXRCE-DDS, px4_msgs v1.18.0). Topic names were read from the pinned
PX4 v1.18.0 source: src/modules/uxrce_dds_client/dds_topics.yaml, with the "_v<N>" suffix the
client adds when a message's MESSAGE_VERSION is not 0 (utilities.hpp generate_topic_name):
VehicleStatus is v4, VehicleLocalPosition is v1, the others are v0 (no suffix).

Run with use_sim_time:=true; every duration below is simulation time, plus one wall-clock
limit so a stalled simulator can never hang the test.

Prints one line 'HOVER_RESULT {json}' and exits 0 only if every criterion passed.
"""
import json
import math
import sys
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy

from px4_msgs.msg import (OffboardControlMode, TrajectorySetpoint, VehicleCommand,
                          VehicleLandDetected, VehicleLocalPosition, VehicleStatus)

# The QoS PX4's ROS 2 guide uses for its offboard example (best effort, transient local, depth 1).
PX4_QOS = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT,
                     durability=DurabilityPolicy.TRANSIENT_LOCAL,
                     history=HistoryPolicy.KEEP_LAST, depth=1)

TOPIC_STATUS = '/fmu/out/vehicle_status_v4'
TOPIC_LOCAL_POS = '/fmu/out/vehicle_local_position_v1'
TOPIC_LAND = '/fmu/out/vehicle_land_detected'

NAN = float('nan')


class HoverTest(Node):
    def __init__(self):
        super().__init__('hover_test')
        self.declare_parameter('altitude_m', 5.0)
        self.declare_parameter('hover_s', 30.0)
        self.declare_parameter('tolerance_m', 0.5)
        self.declare_parameter('wall_timeout_s', 240.0)
        # Multi-vehicle: PX4's DDS namespace (PX4_UXRCE_DDS_NS, e.g. "drone_3") and its MAV_SYS_ID
        # (rcS sets instance + 1). Empty namespace = single vehicle without a namespace.
        self.declare_parameter('ns', '')
        self.declare_parameter('sys_id', 1)
        self.alt = float(self.get_parameter('altitude_m').value)
        self.hover_s = float(self.get_parameter('hover_s').value)
        self.tol = float(self.get_parameter('tolerance_m').value)
        self.wall_deadline = time.monotonic() + float(self.get_parameter('wall_timeout_s').value)
        ns = str(self.get_parameter('ns').value).strip('/')
        self.sys_id = int(self.get_parameter('sys_id').value)
        pre = f'/{ns}' if ns else ''

        self.pub_mode = self.create_publisher(OffboardControlMode, f'{pre}/fmu/in/offboard_control_mode', PX4_QOS)
        self.pub_sp = self.create_publisher(TrajectorySetpoint, f'{pre}/fmu/in/trajectory_setpoint', PX4_QOS)
        self.pub_cmd = self.create_publisher(VehicleCommand, f'{pre}/fmu/in/vehicle_command', PX4_QOS)
        self.create_subscription(VehicleStatus, pre + TOPIC_STATUS, self.on_status, PX4_QOS)
        self.create_subscription(VehicleLocalPosition, pre + TOPIC_LOCAL_POS, self.on_pos, PX4_QOS)
        self.create_subscription(VehicleLandDetected, pre + TOPIC_LAND, self.on_land, PX4_QOS)

        self.status = None
        self.pos = None
        self.landed = None
        self.state = 'wait_px4'
        self.state_t = None          # sim time (s) when the current state began
        self.last_cmd_t = -1e9
        self.setpoints_sent = 0
        self.home = None             # (x, y, z) NED at arming
        self.target = None
        self.hover_err = []          # 3D error samples during hover
        self.hover_alt_err = []
        self.hover_alt_sum = 0.0
        self.result = {'phase_reached': 'wait_px4', 'ns': ns or None, 'sys_id': self.sys_id}
        self.exit_code = None
        self.timer = self.create_timer(0.05, self.tick)   # 20 Hz (sim time)
        self.log('started; waiting for PX4 topics')

    # ---- helpers -------------------------------------------------------------------------
    def log(self, msg):
        self.get_logger().info(msg)

    def now_s(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def us(self):
        return int(self.get_clock().now().nanoseconds / 1000)

    def enter(self, state):
        self.state = state
        self.state_t = self.now_s()
        self.result['phase_reached'] = state
        self.log(f'-> {state}')

    def in_state_s(self):
        return self.now_s() - (self.state_t if self.state_t is not None else self.now_s())

    def command(self, cmd, p1=0.0, p2=0.0, p3=0.0, p4=0.0, p5=0.0, p6=0.0, p7=0.0):
        m = VehicleCommand()
        m.timestamp = self.us()
        m.command = cmd
        m.param1, m.param2, m.param3, m.param4 = float(p1), float(p2), float(p3), float(p4)
        m.param5, m.param6, m.param7 = float(p5), float(p6), float(p7)
        m.target_system = self.sys_id
        m.target_component = 1
        m.source_system = 1
        m.source_component = 1
        m.from_external = True
        self.pub_cmd.publish(m)

    def stream_setpoint(self, x, y, z):
        mode = OffboardControlMode()
        mode.timestamp = self.us()
        mode.position = True
        self.pub_mode.publish(mode)
        sp = TrajectorySetpoint()
        sp.timestamp = self.us()
        sp.position = [float(x), float(y), float(z)]
        sp.velocity = [NAN, NAN, NAN]
        sp.acceleration = [NAN, NAN, NAN]
        sp.yaw = NAN
        sp.yawspeed = NAN
        self.pub_sp.publish(sp)
        self.setpoints_sent += 1

    def armed(self):
        return self.status is not None and self.status.arming_state == VehicleStatus.ARMING_STATE_ARMED

    def finish(self, ok, reason):
        if self.exit_code is not None:
            return
        self.result['pass'] = bool(ok)
        self.result['reason'] = reason
        print('HOVER_RESULT ' + json.dumps(self.result, sort_keys=True), flush=True)
        self.exit_code = 0 if ok else 1

    def fail(self, reason):
        self.log(f'FAIL: {reason}')
        self.finish(False, reason)

    # ---- callbacks -------------------------------------------------------------------------
    def on_status(self, m):
        self.status = m

    def on_pos(self, m):
        self.pos = m

    def on_land(self, m):
        self.landed = m.landed

    # ---- state machine -----------------------------------------------------------------------
    def tick(self):
        if self.exit_code is not None:
            return
        if time.monotonic() > self.wall_deadline:
            self.fail(f'wall-clock timeout in state {self.state}')
            return
        if self.state_t is None:
            self.state_t = self.now_s()
        st = self.state
        p = self.pos

        if st == 'wait_px4':
            if self.status is not None and p is not None and p.xy_valid and p.z_valid:
                self.enter('stream')
            elif self.in_state_s() > 90.0:
                self.fail('no valid local position / status from PX4 within 90 s')

        elif st == 'stream':
            # Offboard needs setpoints flowing before the mode switch.
            if self.home is None:
                self.home = (p.x, p.y, p.z)
                self.target = (p.x, p.y, p.z - self.alt)
                self.result['home_ned'] = [round(v, 3) for v in self.home]
            self.stream_setpoint(*self.target)
            if self.setpoints_sent >= 20:
                self.enter('arm')

        elif st == 'arm':
            self.stream_setpoint(*self.target)
            if self.armed() and self.status.nav_state == VehicleStatus.NAVIGATION_STATE_OFFBOARD:
                self.result['armed_at_s'] = round(self.now_s(), 2)
                self.enter('climb')
            elif self.now_s() - self.last_cmd_t > 1.0:
                # MAV_MODE_FLAG_CUSTOM_MODE_ENABLED = 1, PX4 custom main mode OFFBOARD = 6
                self.command(VehicleCommand.VEHICLE_CMD_DO_SET_MODE, 1.0, 6.0)
                self.command(VehicleCommand.VEHICLE_CMD_COMPONENT_ARM_DISARM, 1.0)
                self.last_cmd_t = self.now_s()
            if self.in_state_s() > 30.0:
                pf = None if self.status is None else self.status.pre_flight_checks_pass
                self.fail(f'not armed in offboard within 30 s (preflight_checks_pass={pf})')

        elif st == 'climb':
            self.stream_setpoint(*self.target)
            alt = self.home[2] - p.z
            if abs(alt - self.alt) <= self.tol:
                self.result['climb_s'] = round(self.in_state_s(), 2)
                self.result['alt_reached_m'] = round(alt, 3)
                self.enter('settle')
            elif self.in_state_s() > 30.0:
                self.fail(f'did not reach {self.alt} m +/- {self.tol} within 30 s (alt {alt:.2f} m)')

        elif st == 'settle':
            # Let the climb transient die out so the 30 s hover window measures steady hover.
            self.stream_setpoint(*self.target)
            alt = self.home[2] - p.z
            if (abs(alt - self.alt) < 0.15 and abs(p.vz) < 0.15) or self.in_state_s() > 10.0:
                self.result['settle_s'] = round(self.in_state_s(), 2)
                self.enter('hover')

        elif st == 'hover':
            self.stream_setpoint(*self.target)
            ex, ey, ez = p.x - self.target[0], p.y - self.target[1], p.z - self.target[2]
            self.hover_err.append(ex * ex + ey * ey + ez * ez)
            self.hover_alt_err.append(abs(ez))
            self.hover_alt_sum += self.home[2] - p.z
            if not self.armed():
                self.fail('disarmed during hover')
            elif self.in_state_s() >= self.hover_s:
                n = len(self.hover_err)
                self.result['hover_s'] = round(self.in_state_s(), 2)
                self.result['hover_samples'] = n
                self.result['hover_rms_err_m'] = round(math.sqrt(sum(self.hover_err) / n), 3)
                self.result['hover_max_alt_err_m'] = round(max(self.hover_alt_err), 3)
                self.result['hover_mean_alt_m'] = round(self.hover_alt_sum / n, 3)
                self.enter('land')

        elif st == 'land':
            if self.now_s() - self.last_cmd_t > 2.0 and (
                    self.status is None or self.status.nav_state != VehicleStatus.NAVIGATION_STATE_AUTO_LAND):
                if self.armed():
                    self.command(VehicleCommand.VEHICLE_CMD_NAV_LAND)
                self.last_cmd_t = self.now_s()
            if self.landed and not self.armed():
                self.result['land_s'] = round(self.in_state_s(), 2)
                self.result['landed'] = True
                self.result['disarmed'] = True
                self.enter('done')
                ok = self.result['hover_max_alt_err_m'] <= self.tol
                self.finish(ok, 'ok' if ok else
                            f'altitude left the {self.tol} m band during hover')
            elif self.in_state_s() > 60.0:
                self.fail(f'not landed+disarmed within 60 s (landed={self.landed}, armed={self.armed()})')


def main():
    rclpy.init()
    node = HoverTest()
    try:
        while rclpy.ok() and node.exit_code is None:
            rclpy.spin_once(node, timeout_sec=0.1)
            if time.monotonic() > node.wall_deadline + 5:
                node.fail('wall-clock timeout (no clock?)')
    except KeyboardInterrupt:
        node.fail('interrupted')
    code = node.exit_code if node.exit_code is not None else 1
    node.destroy_node()
    rclpy.try_shutdown()
    sys.exit(code)


if __name__ == '__main__':
    main()
