"""Phase 4 failure support matrix: inject each failure into a hovering drone and judge it by what
can be OBSERVED, never by the command ack.

Run during a hover (tools/phase4_failures.sh starts it through swarm.sh --with):
  ros2 run swarmsim_env failure_matrix <set> <label>    set: safe | motor_gz | motor_px4 | gyro | accel
Each case: 6 s baseline, inject, observe, restore, settle. One line per case:
  MATRIX {"case": ..., "ack": ..., "effect": true/false, "evidence": {...}}
and everything in $RUN_DIR/matrix_<label>.json. The verdicts are only about effects seen here;
docs/FAILURES.md combines the stock-PX4 run with the patched one.
"""
import json
import math
import os
import sys
import time
from collections import deque

import rclpy
from rclpy.node import Node
from px4_msgs.msg import (BatteryStatus, EstimatorStatusFlags, FailsafeFlags, SensorCombined, SensorGps,
                          VehicleAttitude, VehicleLocalPosition, VehicleStatus)
from sensor_msgs.msg import Image, PointCloud2
from rclpy.qos import qos_profile_sensor_data

from swarmsim_interfaces.srv import Inject
from .common import PX4_QOS, load_swarm

K = 1
NS = f'/drone_{K}'
R_EARTH = 6371000.0

# case: (name, inject (action, args), restore list, observe_s, settle_s)
SAFE = [
    ('gps_off_px4', ('px4_failure', 'unit=gps type=off'), [('px4_failure', 'unit=gps type=ok')], 10, 20),
    ('gps_stuck_px4', ('px4_failure', 'unit=gps type=stuck'), [('px4_failure', 'unit=gps type=ok')], 10, 15),
    ('gps_wrong_px4', ('px4_failure', 'unit=gps type=wrong'), [('px4_failure', 'unit=gps type=ok')], 10, 30),
    ('gps_few_sats_param', ('param', 'name=SIM_GPS_USED value=3'), [('param', 'name=SIM_GPS_USED value=10')], 10, 20),
    ('baro_off_px4', ('px4_failure', 'unit=baro type=off'), [('px4_failure', 'unit=baro type=ok')], 10, 15),
    ('baro_stuck_px4', ('px4_failure', 'unit=baro type=stuck'), [('px4_failure', 'unit=baro type=ok')], 10, 15),
    ('mag_off_px4', ('px4_failure', 'unit=mag type=off'), [('px4_failure', 'unit=mag type=ok')], 10, 15),
    ('mag_stuck_px4', ('px4_failure', 'unit=mag type=stuck'), [('px4_failure', 'unit=mag type=ok')], 10, 15),
    ('camera_drop', ('camera_drop', ''), [('camera_restore', '')], 6, 4),
    ('lidar_drop', ('lidar_drop', ''), [('lidar_restore', '')], 6, 4),
    ('thrust_m1_60pct', ('thrust', 'motor=1 scale=0.6'), [('thrust_restore', '')], 10, 15),
    ('battery_model_low', ('battery', 'soc=0.2'), [], 6, 2),
    ('battery_off_px4', ('px4_failure', 'unit=battery type=off'), [], 25, 0),   # last: PX4 lands
]
SETS = {
    'safe': SAFE,
    'motor_gz': [('motor1_off_gz', ('motor_off', 'motor=1 via=gz'), [], 20, 0)],
    'motor_px4': [('motor1_off_px4', ('motor_off', 'motor=1 via=px4'), [], 20, 0)],
    # PX4 only acts on an injected motor failure when CA_FAILURE_MODE > 0 (ControlAllocator::check_for_motor_failures);
    # the default 0 ignores it. With 1 the allocator also removes the motor from its mixing.
    'motor_px4_ca': [('set_CA_FAILURE_MODE_1', ('param', 'name=CA_FAILURE_MODE value=1'), [], 1, 2),
                     ('motor1_off_px4_ca1', ('motor_off', 'motor=1 via=px4'), [], 20, 0)],
    'baro_mag': [c for c in SAFE if c[0].startswith(('baro', 'mag'))],
    'gyro': [('gyro_off_px4', ('px4_failure', 'unit=gyro type=off'), [('px4_failure', 'unit=gyro type=ok')], 15, 15)],
    'accel': [('accel_off_px4', ('px4_failure', 'unit=accel type=off'), [('px4_failure', 'unit=accel type=ok')], 15, 15)],
}


class Matrix(Node):
    def __init__(self):
        super().__init__('failure_matrix')
        self.sw = load_swarm()
        self.buf = {k: deque(maxlen=20000) for k in ('gps', 'imu', 'est', 'fs', 'st', 'att', 'lpos', 'bat', 'cam', 'lidar', 'truth')}
        sub = lambda typ, topic, key, fn: self.create_subscription(
            typ, topic, lambda m: self.buf[key].append((self.now(), fn(m))), PX4_QOS)
        sub(SensorGps, f'{NS}/fmu/out/vehicle_gps_position', 'gps',
            lambda m: (m.latitude_deg, m.longitude_deg, m.altitude_msl_m, m.fix_type, m.satellites_used, m.eph))
        sub(SensorCombined, f'{NS}/fmu/out/sensor_combined', 'imu',
            lambda m: (tuple(m.gyro_rad), tuple(m.accelerometer_m_s2)))
        sub(EstimatorStatusFlags, f'{NS}/fmu/out/estimator_status_flags', 'est',
            lambda m: {f: bool(getattr(m, f)) for f in ('cs_gnss_pos', 'cs_gnss_fault', 'cs_baro_hgt', 'cs_baro_fault',
                                                       'cs_gps_hgt', 'cs_mag_hdg', 'cs_mag_3d', 'cs_mag_fault',
                                                       'cs_inertial_dead_reckoning', 'cs_yaw_align')})
        sub(FailsafeFlags, f'{NS}/fmu/out/failsafe_flags', 'fs',
            lambda m: {f: bool(getattr(m, f)) for f in ('gnss_lost', 'global_position_invalid', 'local_position_invalid',
                                                       'local_altitude_invalid', 'attitude_invalid', 'angular_velocity_invalid',
                                                       'fd_motor_failure', 'fd_critical_failure', 'fd_alt_loss',
                                                       'battery_unhealthy', 'position_accuracy_low')})
        sub(VehicleStatus, f'{NS}/fmu/out/vehicle_status_v4', 'st',
            lambda m: (int(m.nav_state), int(m.arming_state), bool(m.failsafe)))
        sub(VehicleAttitude, f'{NS}/fmu/out/vehicle_attitude', 'att', lambda m: tuple(m.q))
        sub(VehicleLocalPosition, f'{NS}/fmu/out/vehicle_local_position_v1', 'lpos',
            lambda m: (m.x, m.y, m.z, m.xy_valid, m.z_valid))
        sub(BatteryStatus, f'{NS}/fmu/out/battery_status_v1', 'bat', lambda m: (m.remaining, int(m.warning)))
        topics = self.sw['drones'][K - 1]['topics']
        self.create_subscription(Image, f'{NS}/perception/camera/image', lambda m: self.buf['cam'].append((self.now(), 1)),
                                 qos_profile_sensor_data)
        if 'lidar' in topics:
            self.create_subscription(PointCloud2, f'{NS}/perception/lidar/points',
                                     lambda m: self.buf['lidar'].append((self.now(), 1)), qos_profile_sensor_data)
        from gz.transport13 import Node as GzNode
        from gz.msgs10.pose_v_pb2 import Pose_V
        self.gz = GzNode()
        self.gz.subscribe(Pose_V, f"/world/{self.sw['world_name']}/dynamic_pose/info", self.on_pose)
        self.cli = self.create_client(Inject, '/swarm/inject')

    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def on_pose(self, msg):
        for p in msg.pose:
            if p.name == f'drone_{K}':
                self.buf['truth'].append((self.now(), (p.position.x, p.position.y, p.position.z,
                                                       p.orientation.w, p.orientation.x, p.orientation.y, p.orientation.z)))
                return

    def px4_log_path(self):
        return os.path.join(os.environ.get('RUN_DIR', '.'), f'px4_{K}.log')

    def px4_log_size(self):
        try:
            return os.path.getsize(self.px4_log_path())
        except OSError:
            return 0

    def px4_log_lines(self, start):
        """WARN / ERROR lines PX4 printed to its console since `start` (its own words, deduplicated)"""
        try:
            with open(self.px4_log_path(), errors='ignore') as f:
                f.seek(start)
                lines = [l.strip() for l in f.read().splitlines() if l.startswith(('WARN', 'ERROR'))]
        except OSError:
            return []
        return list(dict.fromkeys(lines))[:12]

    def wait(self, s):
        end = self.now() + s
        while self.now() < end:
            rclpy.spin_once(self, timeout_sec=0.05)

    def call(self, action, args):
        fut = self.cli.call_async(Inject.Request(target=f'drone_{K}', action=action, args=args))
        rclpy.spin_until_future_complete(self, fut, timeout_sec=25)
        r = fut.result()
        return {'ok': bool(r and r.ok), 'message': (r.message if r else 'timeout')[:160]}

    # ------------------------------------------------------------------ evidence
    def items(self, key):
        # gz-transport callbacks (truth) append from their own thread; copy before iterating
        for _ in range(50):
            try:
                return list(self.buf[key])
            except RuntimeError:
                continue
        return []

    def win(self, key, t0, t1):
        return [v for t, v in self.items(key) if t0 <= t < t1]

    @staticmethod
    def rate(samples, dur):
        return round(len(samples) / dur, 1) if dur > 0 else 0.0

    @staticmethod
    def tilt(q):
        w, x, y, z = q
        return math.degrees(math.acos(max(-1.0, min(1.0, 1 - 2 * (x * x + y * y)))))

    def evidence(self, b0, b1, d0, d1):
        e = {}
        g0, g1 = self.win('gps', b0, b1), self.win('gps', d0, d1)
        e['gps_hz'] = [self.rate(g0, b1 - b0), self.rate(g1, d1 - d0)]
        if g0 and g1:
            lat0 = sum(v[0] for v in g0) / len(g0)
            lon0 = sum(v[1] for v in g0) / len(g0)
            off = lambda v: math.hypot(math.radians(v[0] - lat0) * R_EARTH,
                                       math.radians(v[1] - lon0) * R_EARTH * math.cos(math.radians(lat0)))
            e['gps_offset_m_max'] = round(max(off(v) for v in g1), 2)
            same = lambda g: round(sum(1 for a, b in zip(g, g[1:]) if a[:3] == b[:3]) / max(1, len(g) - 1), 2)
            e['gps_repeat_frac'] = [same(g0), same(g1)]
            e['gps_fix_min'] = [min(v[3] for v in g0), min(v[3] for v in g1)]
            e['gps_sats_min'] = [min(v[4] for v in g0), min(v[4] for v in g1)]
        i0, i1 = self.win('imu', b0, b1), self.win('imu', d0, d1)
        e['imu_hz'] = [self.rate(i0, b1 - b0), self.rate(i1, d1 - d0)]
        if i1:
            e['imu_gyro_repeat_frac'] = round(sum(1 for a, b in zip(i1, i1[1:]) if a[0] == b[0]) / max(1, len(i1) - 1), 2)
        for key in ('est', 'fs'):
            s0, s1 = self.win(key, b0, b1), self.win(key, d0, d1)
            if s0 and s1:
                changed = {f: [s0[-1][f], any(v[f] != s0[-1][f] for v in s1)] for f in s1[0]}
                e[key + '_changed'] = sorted(f'{f}:{"T" if was else "F"}->flip' for f, (was, ch) in changed.items() if ch)
        st1 = self.win('st', d0, d1)
        st0 = self.win('st', b0, b1)
        if st0 and st1:
            e['nav_state'] = [st0[-1][0], sorted({v[0] for v in st1})]
            e['px4_failsafe'] = any(v[2] for v in st1)
            e['armed_end'] = st1[-1][1] == 2
        t0w, t1w = self.win('truth', b0, b1), self.win('truth', d0, d1)
        if t0w and t1w:
            p0 = t0w[-1]
            e['truth_disp_max_m'] = round(max(math.dist(v[:3], p0[:3]) for v in t1w), 2)
            e['truth_alt_change_m'] = round(t1w[-1][2] - p0[2], 2)
            e['tilt_deg'] = [round(max(self.tilt(v[3:]) for v in t0w), 1), round(max(self.tilt(v[3:]) for v in t1w), 1)]
            # descent rate and touchdown (motor loss)
            zs = [(t, v[2]) for t, v in self.items('truth') if d0 <= t < d1]
            if len(zs) > 10:
                vz = [(zs[i + 5][1] - zs[i][1]) / max(1e-3, zs[i + 5][0] - zs[i][0]) for i in range(len(zs) - 5)]
                e['vz_min_ms'] = round(min(vz), 2)
        b0w, b1w = self.win('bat', b0, b1), self.win('bat', d0, d1)
        if b0w and b1w:
            e['px4_batt'] = [round(b0w[-1][0], 2), round(min(v[0] for v in b1w), 2)]
            e['px4_batt_warning_max'] = max(v[1] for v in b1w)
        for key in ('cam', 'lidar'):
            if self.buf[key] or key == 'cam':
                e[key + '_hz'] = [self.rate(self.win(key, b0, b1), b1 - b0), self.rate(self.win(key, d0, d1), d1 - d0)]
        return e

    @staticmethod
    def judge(name, e):
        """Effect = the failure is visible in the data, in the way that failure should show."""
        hz = e.get('gps_hz', [0, 0])
        if name == 'gps_off_px4':
            return hz[0] > 0 and hz[1] < 0.2 * hz[0]
        if name == 'gps_stuck_px4':
            r = e.get('gps_repeat_frac', [1, 1])
            return r[1] > 0.9 and r[0] < 0.5
        if name == 'gps_wrong_px4':
            return e.get('gps_offset_m_max', 0) > 10
        if name == 'gps_few_sats_param':
            return e.get('gps_fix_min', [3, 3])[1] < 3 or hz[1] < 0.2 * hz[0]
        con = ' '.join(e.get('px4_console', [])).upper()
        if name.startswith(('baro', 'mag')):
            return bool(e.get('est_changed')) or ('BARO' if name.startswith('baro') else 'MAG') in con
        if name.startswith(('gyro', 'accel')):
            ih = e.get('imu_hz', [0, 0])
            return (ih[1] < 0.5 * ih[0] or e.get('imu_gyro_repeat_frac', 0) > 0.9 or bool(e.get('fs_changed'))
                    or ('GYRO' if name.startswith('gyro') else 'ACCEL') in con)
        if name.startswith(('camera', 'lidar')):
            h = e.get(name.split('_')[0].replace('camera', 'cam') + '_hz', [0, 0])
            return h[0] > 0 and h[1] < 0.1 * h[0]
        if name.startswith('thrust'):
            t = e.get('tilt_deg', [0, 0])
            return t[1] > t[0] + 1.0 or e.get('truth_disp_max_m', 0) > 0.3
        if name == 'battery_model_low':
            return None                                       # judged from /swarm/events + model topic offline
        if name == 'battery_off_px4':
            b = e.get('px4_batt', [1, 1])
            return b[1] < 0.05 or e.get('px4_failsafe', False)
        if name.startswith('motor'):
            return e.get('truth_alt_change_m', 0) < -1.0 or e.get('tilt_deg', [0, 0])[1] > 30
        return None

    def run(self, cases, label):
        if not self.cli.wait_for_service(timeout_sec=90):
            print('MATRIX ERROR /swarm/inject not available', flush=True)
            return 1
        # wait until hovering (PX4 local z above 4 m) and steady
        deadline = time.time() + 400
        while time.time() < deadline:
            rclpy.spin_once(self, timeout_sec=0.1)
            lp = self.buf['lpos']
            if lp and lp[-1][1][2] < -4.0:
                break
        self.wait(8)
        results = []
        for name, (act, args), restore, obs, settle in cases:
            b1 = self.now()
            b0 = b1 - 6
            log0 = self.px4_log_size()
            ack = self.call(act, args)
            d0 = self.now()
            self.wait(obs)
            d1 = self.now()
            e = self.evidence(b0, b1, d0, d1)
            e['px4_console'] = self.px4_log_lines(log0)
            rest = [self.call(a, r) for a, r in restore]
            self.wait(settle)
            r = {'t_inject': round(d0, 2), 'case': name, 'label': label, 'action': f'{act} {args}'.strip(), 'ack': ack,
                 'effect': self.judge(name, e), 'evidence': e, 'restore': rest}
            print('MATRIX ' + json.dumps(r), flush=True)
            results.append(r)
        out = os.path.join(os.environ.get('RUN_DIR', '.'), f'matrix_{label}.json')
        with open(out, 'w') as f:
            json.dump(results, f, indent=1)
        print(f'MATRIX done -> {out}', flush=True)
        return 0


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--ros-args')]
    rclpy.init()
    n = Matrix()
    try:
        rc = n.run(SETS[args[0] if args else 'safe'], args[1] if len(args) > 1 else 'run')
    except KeyboardInterrupt:
        rc = 1
    finally:
        n.destroy_node()
        rclpy.try_shutdown()
    sys.exit(rc)


if __name__ == '__main__':
    main()
