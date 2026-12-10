"""Record what each drone and PX4 did, for the Phase 4 checks (one CSV per drone, 20 Hz).

Columns: t (sim s), truth x/y/z (Gazebo, ENU m), PX4 local x/y/z (NED m), PX4 roll/pitch/yaw (deg),
rate p/q/r (deg/s), GPS fix/sats/eph/lat/lon/alt + its age, PX4 nav_state/arming/failsafe, land flags,
failsafe flags of interest, PX4 battery %, model battery V/A/%, wind e/n/u and drag e/n/u (SwarmEffects).
Run: ros2 run swarmsim_env flight_log --ros-args -p out_dir:=<dir> -p duration_s:=120
"""
import csv
import math
import os
import threading
import time

import rclpy
from rclpy.node import Node
from px4_msgs.msg import (FailsafeFlags, SensorCombined, SensorGps, VehicleAttitude,
                          VehicleLandDetected, VehicleLocalPosition, VehicleStatus, BatteryStatus)
from sensor_msgs.msg import BatteryState

from .common import PX4_QOS, load_swarm

COLS = ['t', 'tx', 'ty', 'tz', 'x', 'y', 'z', 'vx', 'vy', 'vz', 'xy_valid', 'z_valid', 'roll', 'pitch', 'yaw',
        'p', 'q', 'r', 'gps_fix', 'gps_sats', 'gps_eph', 'gps_lat', 'gps_lon', 'gps_alt', 'gps_age',
        'nav_state', 'armed', 'failsafe', 'landed', 'ground_contact', 'fs_gnss_lost', 'fs_gpos_invalid',
        'fs_lpos_invalid', 'fs_motor', 'fs_battery_warning', 'px4_batt', 'bat_v', 'bat_a', 'bat_soc',
        'wind_e', 'wind_n', 'wind_u', 'drag_e', 'drag_n', 'drag_u']


def euler(q):
    w, x, y, z = q
    roll = math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
    pitch = math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x))))
    yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    return [math.degrees(roll), math.degrees(pitch), math.degrees(yaw)]


class FlightLog(Node):
    def __init__(self):
        super().__init__('flight_log')
        self.out_dir = self.declare_parameter('out_dir', os.environ.get('RUN_DIR', '.')).value
        self.duration = float(self.declare_parameter('duration_s', 0.0).value)
        self.sw = load_swarm()
        self.lock = threading.Lock()
        self.row = {}
        self.t_start = None
        self.wait_topics()
        from gz.transport13 import Node as GzNode
        from gz.msgs10.pose_v_pb2 import Pose_V
        from gz.msgs10.float_v_pb2 import Float_V
        self.gz = GzNode()
        self.gz.subscribe(Pose_V, f"/world/{self.sw['world_name']}/dynamic_pose/info", self.on_pose)
        self.files, self.writers = {}, {}
        for d in self.sw['drones']:
            n = d['name']
            self.row[n] = {c: '' for c in COLS}
            f = open(os.path.join(self.out_dir, f'flight_{n}.csv'), 'w', newline='')
            self.files[n], self.writers[n] = f, csv.writer(f)
            self.writers[n].writerow(COLS)
            self.sub(n, 'vehicle_local_position', VehicleLocalPosition, self.on_lpos)
            self.sub(n, 'vehicle_attitude', VehicleAttitude, self.on_att)
            self.sub(n, 'sensor_combined', SensorCombined, self.on_rate)   # vehicle_angular_velocity is not exported by v1.18 DDS
            self.sub(n, 'vehicle_gps_position', SensorGps, self.on_gps)
            self.sub(n, 'vehicle_status', VehicleStatus, self.on_status)
            self.sub(n, 'vehicle_land_detected', VehicleLandDetected, self.on_land)
            self.sub(n, 'failsafe_flags', FailsafeFlags, self.on_fs)
            self.sub(n, 'battery_status', BatteryStatus, self.on_px4bat)
            self.create_subscription(BatteryState, f'/{n}/sim/battery', lambda m, n=n: self.on_bat(n, m), 10)
            self.gz.subscribe(Float_V, f'/model/{n}/swarm/air', lambda m, n=n: self.on_air(n, m))
        self.create_timer(0.05, self.tick)

    def wait_topics(self):
        end = time.time() + 10
        while time.time() < end:
            self.topics = [t for t, _ in self.get_topic_names_and_types()]
            if any('/fmu/out/vehicle_status' in t for t in self.topics):
                return
            time.sleep(0.5)

    def sub(self, n, base, cls, cb):
        pre = f'/{n}/fmu/out/{base}'
        cands = [t for t in self.topics if t == pre or (t.startswith(pre + '_v') and t[len(pre) + 2:].isdigit())]
        topic = sorted(cands)[-1] if cands else pre
        self.create_subscription(cls, topic, lambda m, n=n: cb(n, m), PX4_QOS)

    def set(self, n, **kw):
        with self.lock:
            self.row[n].update(kw)

    def on_pose(self, msg):
        with self.lock:
            for p in msg.pose:
                if p.name in self.row:
                    self.row[p.name].update(tx=p.position.x, ty=p.position.y, tz=p.position.z)

    def on_lpos(self, n, m):
        self.set(n, x=m.x, y=m.y, z=m.z, vx=m.vx, vy=m.vy, vz=m.vz, xy_valid=int(m.xy_valid), z_valid=int(m.z_valid))

    def on_att(self, n, m):
        r, p, y = euler(m.q)
        self.set(n, roll=r, pitch=p, yaw=y)

    def on_rate(self, n, m):
        self.set(n, p=math.degrees(m.gyro_rad[0]), q=math.degrees(m.gyro_rad[1]), r=math.degrees(m.gyro_rad[2]))

    def on_gps(self, n, m):
        self.set(n, gps_fix=m.fix_type, gps_sats=m.satellites_used, gps_eph=m.eph, gps_lat=m.latitude_deg,
                 gps_lon=m.longitude_deg, gps_alt=m.altitude_msl_m, gps_age=self.now())

    def on_status(self, n, m):
        self.set(n, nav_state=m.nav_state, armed=int(m.arming_state == 2), failsafe=int(m.failsafe))

    def on_land(self, n, m):
        self.set(n, landed=int(m.landed), ground_contact=int(m.ground_contact))

    def on_fs(self, n, m):
        self.set(n, fs_gnss_lost=int(getattr(m, 'gnss_lost', 0)), fs_gpos_invalid=int(m.global_position_invalid),
                 fs_lpos_invalid=int(m.local_position_invalid), fs_motor=int(m.fd_motor_failure),
                 fs_battery_warning=m.battery_warning)

    def on_px4bat(self, n, m):
        self.set(n, px4_batt=m.remaining)

    def on_bat(self, n, m):
        self.set(n, bat_v=m.voltage, bat_a=-m.current, bat_soc=m.percentage)

    def on_air(self, n, m):
        d = list(m.data)
        if len(d) >= 7:
            self.set(n, wind_e=d[1], wind_n=d[2], wind_u=d[3], drag_e=d[4], drag_n=d[5], drag_u=d[6])

    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def tick(self):
        t = self.now()
        if t <= 0:
            return
        if self.t_start is None:
            self.t_start = t
        with self.lock:
            for n, w in self.writers.items():
                r = dict(self.row[n], t=round(t, 3))
                if r['gps_age'] != '':
                    r['gps_age'] = round(t - float(self.row[n]['gps_age']), 3)
                w.writerow([round(r[c], 5) if isinstance(r[c], float) else r[c] for c in COLS])
        if self.duration and t - self.t_start >= self.duration:
            raise SystemExit

    def close(self):
        for f in self.files.values():
            f.close()


def main():
    rclpy.init()
    node = FlightLog()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        node.close()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
