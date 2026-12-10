"""Server-side feed for the dashboard: small, throttled topics the browser can afford.

Publishes (all through the WebSocket bridge, see DECISIONS D-006):
  /swarm/telemetry          std_msgs/String, JSON, 4 Hz: every drone's state in one message
  /dash/drone_k/image       sensor_msgs/CompressedImage, JPEG 320 px wide (320x180), 2 Hz
  /dash/drone_k/cloud       sensor_msgs/PointCloud2, xyz float32, <= 2048 points, 2 Hz (mappers)

Camera and LiDAR are received serialized (raw=True) and only the frames that are forwarded get
deserialized, so the full-rate streams cost a copy, not a decode. Swarm layout comes from
worlds/generated/swarm.json (tools/swarm_config.py).
"""
import json
import math
import os
import time

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import (DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy,
                       qos_profile_sensor_data)
from rclpy.serialization import deserialize_message
from px4_msgs.msg import (FailsafeFlags, BatteryStatus, SensorGps, VehicleAttitude, VehicleGlobalPosition,
                          VehicleLocalPosition, VehicleStatus)
from sensor_msgs.msg import BatteryState, CompressedImage, Image, PointCloud2, PointField
from std_msgs.msg import String

PX4_QOS = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                     history=HistoryPolicy.KEEP_LAST, depth=1)
# PX4 v1.18.0 topic names (versioned messages carry a _v<N> suffix)
T_STATUS, T_GLOBAL, T_LOCAL = 'vehicle_status_v4', 'vehicle_global_position', 'vehicle_local_position_v1'
T_ATT, T_BATT, T_GPS = 'vehicle_attitude', 'battery_status_v1', 'vehicle_gps_position'
NAV = {0: 'Manual', 1: 'Altitude', 2: 'Position', 3: 'Mission', 4: 'Hold', 5: 'Return', 10: 'Acro',
       12: 'Descend', 13: 'Terminated', 14: 'Offboard', 15: 'Stabilized', 17: 'Takeoff', 18: 'Land',
       19: 'Follow', 20: 'Precision land', 21: 'Orbit'}


def euler(q):
    w, x, y, z = q
    roll = math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
    pitch = math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x))))
    yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    return [round(math.degrees(a), 1) for a in (roll, pitch, yaw)]


def finite(v, nd=2):
    return round(float(v), nd) if v is not None and math.isfinite(v) else None


class DashboardFeed(Node):
    def __init__(self, swarm):
        super().__init__('dashboard_feed')
        self.declare_parameter('telemetry_hz', 4.0)
        self.declare_parameter('media_hz', 2.0)
        self.declare_parameter('image_width', 320)
        self.declare_parameter('cloud_points', 2048)
        self.media_period = 1.0 / float(self.get_parameter('media_hz').value)
        self.image_width = int(self.get_parameter('image_width').value)
        self.cloud_points = int(self.get_parameter('cloud_points').value)
        self.swarm = swarm
        self.state = {}
        self.pub_tel = self.create_publisher(String, '/swarm/telemetry', 10)
        self.pub_img, self.pub_cloud, self.last_media = {}, {}, {}
        for d in swarm['drones']:
            k, ns = d['id'], f"/drone_{d['id']}"
            s = self.state[k] = {'id': k, 'role': d['role'], 'rx': {}}
            for topic, typ, fn in ((T_STATUS, VehicleStatus, self.on_status), (T_GLOBAL, VehicleGlobalPosition, self.on_global),
                                   (T_LOCAL, VehicleLocalPosition, self.on_local), (T_ATT, VehicleAttitude, self.on_att),
                                   (T_BATT, BatteryStatus, self.on_batt), (T_GPS, SensorGps, self.on_gps)):
                self.create_subscription(typ, f'{ns}/fmu/out/{topic}', lambda m, s=s, fn=fn: fn(s, m), PX4_QOS)
            self.create_subscription(FailsafeFlags, f'{ns}/fmu/out/failsafe_flags', lambda m, s=s: self.on_fs(s, m), PX4_QOS)
            # Phase 4: the swarmsim battery model (when tools/swarm.sh runs with --env) replaces PX4's SITL battery
            self.create_subscription(BatteryState, f'{ns}/sim/battery', lambda m, s=s: self.on_model_batt(s, m), 10)
            self.pub_img[k] = self.create_publisher(CompressedImage, f'/dash/drone_{k}/image', qos_profile_sensor_data)
            self.create_subscription(Image, d['topics']['camera'], lambda b, k=k: self.on_image(k, b),
                                     qos_profile_sensor_data, raw=True)
            if 'lidar' in d['topics']:
                self.pub_cloud[k] = self.create_publisher(PointCloud2, f'/dash/drone_{k}/cloud', qos_profile_sensor_data)
                self.create_subscription(PointCloud2, d['topics']['lidar'], lambda b, k=k: self.on_cloud(k, b),
                                         qos_profile_sensor_data, raw=True)
        self.create_timer(1.0 / float(self.get_parameter('telemetry_hz').value), self.publish_telemetry)

    # --- telemetry ------------------------------------------------------------------------------
    def seen(self, s, key):
        s['rx'][key] = time.monotonic()

    def on_status(self, s, m):
        self.seen(s, 'status')
        s['armed'] = m.arming_state == 2
        s['mode'] = NAV.get(m.nav_state, f'Mode {m.nav_state}')
        s['failsafe'] = bool(m.failsafe)

    def on_global(self, s, m):
        self.seen(s, 'global')
        s['lat'], s['lon'], s['amsl_m'] = round(m.lat, 7), round(m.lon, 7), finite(m.alt)

    def on_local(self, s, m):
        self.seen(s, 'local')
        s['alt_m'] = finite(-m.z)                                   # above the take-off point
        s['speed_ms'] = finite(math.hypot(m.vx, m.vy))
        s['vspeed_ms'] = finite(-m.vz)
        s['heading_deg'] = finite(math.degrees(m.heading), 1)

    def on_att(self, s, m):
        self.seen(s, 'att')
        s['roll_deg'], s['pitch_deg'], s['yaw_deg'] = euler(m.q)

    def on_fs(self, s, m):
        self.seen(s, 'fs')
        s['gnss_lost'] = bool(getattr(m, 'gnss_lost', False))
        s['motor_failure'] = bool(m.fd_motor_failure)
        s['pos_invalid'] = bool(m.global_position_invalid or m.local_position_invalid)

    def on_model_batt(self, s, m):
        self.seen(s, 'model_batt')
        s['battery_pct'] = round(m.percentage * 100, 1)
        s['voltage_v'] = finite(m.voltage)
        s['current_a'] = finite(-m.current, 1)
        s['battery_src'] = 'model'

    def on_batt(self, s, m):
        self.seen(s, 'batt')
        if s.get('battery_src') == 'model' and time.monotonic() - s['rx'].get('model_batt', 0) < 2:
            return                                                  # the model is the battery
        s['battery_pct'] = round(m.remaining * 100, 1) if m.remaining >= 0 else None
        s['voltage_v'] = finite(m.voltage_v)

    def on_gps(self, s, m):
        self.seen(s, 'gps')
        s['gps_fix'], s['gps_sats'], s['gps_eph_m'] = int(m.fix_type), int(m.satellites_used), finite(m.eph)

    def publish_telemetry(self):
        now = time.monotonic()
        drones = []
        for k in sorted(self.state):
            s = dict(self.state[k])
            rx = s.pop('rx')
            # age of the oldest essential stream: what the dashboard dims by
            ess = [rx.get(x) for x in ('status', 'global', 'local')]
            s['age_s'] = None if None in ess else round(now - min(ess), 2)
            s['gps_age_s'] = round(now - rx['gps'], 2) if 'gps' in rx else None
            drones.append(s)
        t = self.get_clock().now().nanoseconds * 1e-9
        self.pub_tel.publish(String(data=json.dumps({'t': round(t, 2), 'mode': self.swarm['mode'],
                                                     'drones': drones}, separators=(',', ':'))))

    # --- media (throttled, downsampled) -----------------------------------------------------------
    def due(self, key):
        now = time.monotonic()
        if now - self.last_media.get(key, 0.0) < self.media_period:
            return False
        self.last_media[key] = now
        return True

    def on_image(self, k, raw):
        if not self.due(('img', k)):
            return
        m = deserialize_message(raw, Image)
        a = np.frombuffer(m.data, np.uint8).reshape(m.height, m.step)[:, :m.width * 3].reshape(m.height, m.width, 3)
        w = min(m.width, self.image_width)
        small = cv2.resize(a, (w, round(m.height * w / m.width)), interpolation=cv2.INTER_AREA)
        ok, jpg = cv2.imencode('.jpg', cv2.cvtColor(small, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 70])
        if ok:
            out = CompressedImage(header=m.header, format='jpeg')
            out.data = jpg.tobytes()
            self.pub_img[k].publish(out)

    def on_cloud(self, k, raw):
        if not self.due(('cloud', k)):
            return
        m = deserialize_message(raw, PointCloud2)
        off = {f.name: f.offset for f in m.fields}
        pts = np.frombuffer(m.data, np.uint8).reshape(-1, m.point_step)
        xyz = np.stack([pts[:, off[c]:off[c] + 4].copy().view(np.float32)[:, 0] for c in 'xyz'], axis=1)
        xyz = xyz[np.all(np.isfinite(xyz), axis=1)]
        if len(xyz) > self.cloud_points:
            xyz = xyz[np.linspace(0, len(xyz) - 1, self.cloud_points).astype(int)]
        out = PointCloud2(header=m.header, height=1, width=len(xyz), is_bigendian=False, point_step=12,
                          row_step=12 * len(xyz), is_dense=True,
                          fields=[PointField(name=c, offset=4 * i, datatype=PointField.FLOAT32, count=1)
                                  for i, c in enumerate('xyz')])
        out.data = xyz.astype(np.float32).tobytes()
        self.pub_cloud[k].publish(out)


def main():
    rclpy.init()
    path = os.environ.get('SWARM_JSON', os.path.expanduser('~/dev/swarmsim/worlds/generated/swarm.json'))
    node = DashboardFeed(json.load(open(path)))
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    node.destroy_node()
    rclpy.try_shutdown()


if __name__ == '__main__':
    main()
