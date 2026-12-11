"""On-board mapping payload, one per mapper drone, in its namespace (/drone_k). Own topics only.

- TF on /drone_k/tf (and tf_static): map -> drone_k/base_link from PX4 (position via the EKF
  origin, attitude FRD/NED converted to FLU/ENU), and the camera / LiDAR mounts. "map" is the
  shared mission ENU frame (autonomy/missions/*.yaml reference), so every drone's data lines up.
- LiDAR: the drone's cloud, voxel-thinned to the map resolution and stripped of returns from the
  drone itself (< min_range_m), republished on /drone_k/map/scan for the downlink.
- Photos: while its agent says "survey", one JPEG every photo spacing (overlap from the mission)
  to $RUN_DIR/images/drone_k/, each with a JSON sidecar: WGS84 lat/lon, AMSL and above-take-off
  height, attitude, camera mount and intrinsics, sim time. Ready for photogrammetry tools that read
  per-image position/orientation from a sidecar or CSV (images_drone_k.csv is written too).
  /drone_k/map/photo (std_msgs/String JSON) announces each photo with its ground footprint.
- Position gate (D-043): scans and photos are kept only while PX4 vouches for its own position:
  vehicle_local_position fresh (< 0.5 s), xy_valid and z_valid, not dead_reckoning, eph and epv
  within the mission's mapping.max_eph_m / max_epv_m. mapping.require_valid_position: false
  turns it off. Dropped scans are counted in the MAPPER health line.
"""
import csv
import json
import math
import os
import sys

import numpy as np
import rclpy
from rclpy.executors import ExternalShutdownException
import yaml
from geometry_msgs.msg import TransformStamped
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image, PointCloud2, PointField
from std_msgs.msg import String
from tf2_msgs.msg import TFMessage
from px4_msgs.msg import VehicleAttitude, VehicleGlobalPosition, VehicleLocalPosition
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy

from .geo import Enu, quat_ned_frd_to_enu_flu, quat_ned_frd_to_euler
from .plan import Survey

PX4_QOS = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                     history=HistoryPolicy.KEEP_LAST, depth=1)
STATIC = QoSProfile(reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                    history=HistoryPolicy.KEEP_LAST, depth=10)


def rot(q):
    """rotation matrix of quaternion (x, y, z, w)"""
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def rpy_quat(r, p, y):
    cr, sr, cp, sp, cy, sy = math.cos(r / 2), math.sin(r / 2), math.cos(p / 2), math.sin(p / 2), math.cos(y / 2), math.sin(y / 2)
    return (sr * cp * cy - cr * sp * sy, cr * sp * cy + sr * cp * sy, cr * cp * sy - sr * sp * cy, cr * cp * cy + sr * sp * sy)


class Mapper(Node):
    def __init__(self):
        super().__init__('mapper')
        self.me = int(self.get_namespace().strip('/').split('_')[-1])
        m = yaml.safe_load(open(self.declare_parameter('mission', '').value))
        self.m = m
        ref = m['reference']
        self.enu = Enu(ref['lat'], ref['lon'], ref['alt'])
        mp = m.get('mapping', {})
        self.res = float(mp.get('resolution_m', 0.5))
        self.min_r = float(mp.get('min_range_m', 1.5))
        self.max_r = float(mp.get('max_range_m', 60.0))
        self.gate = bool(mp.get('require_valid_position', True))
        self.max_eph = float(mp.get('max_eph_m', 3.0))
        self.max_epv = float(mp.get('max_epv_m', 5.0))
        self.n_gated = 0
        self.lp_t = None
        cam = m.get('camera', {})
        self.hfov = float(cam.get('hfov_rad', 1.5708))
        # mounts as "x y z roll pitch yaw" (m, deg, relative to base_link FLU); tools/phase5_mission.sh
        # passes the drone's mount from swarm.json (config/sensors.yaml mounts)
        def mount(name, default):
            v = [float(x) for x in self.declare_parameter(name, default).value.split()]
            return {'xyz': v[:3], 'rpy_deg': v[3:6]}
        self.cam_mount = mount('camera_mount', '0.05 0 -0.08 0 90 0')
        self.lid_mount = mount('lidar_mount', '0 0 -0.12 90 0 0')
        self.spacing = 1e9
        if m.get('type', 'survey') == 'survey':
            a = m['area']
            s = Survey(tuple(a['center']), tuple(a['size']), a.get('heading_deg', 0.0), float(m['altitude_m']),
                       self.hfov, cam.get('width_px', 640), cam.get('height_px', 360), a.get('overlap', 0.75),
                       a.get('sidelap', 0.6))
            self.spacing = s.photo_spacing
        self.out = os.path.join(os.environ.get('RUN_DIR', '.'), 'images', f'drone_{self.me}')
        os.makedirs(self.out, exist_ok=True)
        self.csv = open(os.path.join(os.environ.get('RUN_DIR', '.'), 'images', f'images_drone_{self.me}.csv'), 'w', newline='')
        self.csvw = csv.writer(self.csv)
        self.csvw.writerow(['file', 'lat', 'lon', 'alt_amsl_m', 'roll_deg', 'pitch_deg', 'yaw_deg', 't_sim'])
        self.lp = self.gp = self.att = None
        self.off = None
        self.state = None
        self.last_photo = None
        self.n_photo = self.n_scan = 0
        self.img = None
        frame = f'drone_{self.me}'
        self.f_base, self.f_lidar, self.f_cam = f'{frame}/base_link', f'{frame}/lidar_link', f'{frame}/camera_link'
        q = PX4_QOS
        self.create_subscription(VehicleLocalPosition, 'fmu/out/vehicle_local_position_v1', self.on_lp, q)
        self.create_subscription(VehicleGlobalPosition, 'fmu/out/vehicle_global_position', self.on_gp, q)
        self.create_subscription(VehicleAttitude, 'fmu/out/vehicle_attitude', self.on_att, q)
        self.create_subscription(String, 'autonomy/status', self.on_status, 10)
        self.create_subscription(Image, self.declare_parameter('camera_topic', 'camera/image').value,
                                 self.on_img, qos_profile_sensor_data)
        self.create_subscription(PointCloud2, self.declare_parameter('lidar_topic', 'lidar/points').value,
                                 self.on_cloud, qos_profile_sensor_data)
        self.pub_tf = self.create_publisher(TFMessage, 'tf', 50)
        self.pub_static = self.create_publisher(TFMessage, 'tf_static', STATIC)
        self.pub_scan = self.create_publisher(PointCloud2, 'map/scan', 10)
        self.pub_photo = self.create_publisher(String, 'map/photo', 10)
        self.last_tf = 0.0
        self.create_timer(1.0, self.static_tf)
        self.n_img = self.n_gp = self.n_status = 0
        self.create_timer(20.0, self.health)
        self.static_sent = 0
        self.get_logger().info(f'mapper up: {self.res} m voxels, photo every {self.spacing:.1f} m -> {self.out}')

    def now(self):
        return self.get_clock().now().nanoseconds * 1e-9

    def on_lp(self, m):
        self.lp = m
        self.lp_t = self.now()
        if self.off is None and m.xy_global and m.ref_timestamp > 0:
            self.off = self.enu.from_geodetic(m.ref_lat, m.ref_lon, m.ref_alt)

    def on_status(self, m):
        self.n_status += 1
        self.state = json.loads(m.data).get('st')

    def on_img(self, m):
        self.n_img += 1
        self.img = m

    def on_gp(self, m):
        self.n_gp += 1
        self.gp = m

    def health(self):
        # what this mapper has received in the last 20 s; a photo needs all three
        self.get_logger().info(f'MAPPER state={self.state} images={self.n_img} gpos={self.n_gp} '
                               f'status={self.n_status} scans={self.n_scan} photos={self.n_photo} '
                               f'gated={self.n_gated}')
        self.n_img = self.n_gp = self.n_status = 0

    def pose(self):
        """map (mission ENU) position and FLU->ENU quaternion (x, y, z, w) of base_link"""
        p = (self.off[0] + self.lp.y, self.off[1] + self.lp.x, self.off[2] - self.lp.z)
        return p, quat_ned_frd_to_enu_flu(self.att.q)

    def on_att(self, m):
        self.att = m
        t = self.now()
        if self.lp is None or self.off is None or t - self.last_tf < 0.05:
            return
        self.last_tf = t
        p, q = self.pose()
        tf = TransformStamped()
        tf.header.stamp = self.get_clock().now().to_msg()
        tf.header.frame_id, tf.child_frame_id = 'map', self.f_base
        tf.transform.translation.x, tf.transform.translation.y, tf.transform.translation.z = (float(v) for v in p)
        tf.transform.rotation.x, tf.transform.rotation.y, tf.transform.rotation.z, tf.transform.rotation.w = (float(v) for v in q)
        self.pub_tf.publish(TFMessage(transforms=[tf]))
        self.maybe_photo(p, q)

    def static_tf(self):
        if self.static_sent > 3:
            return
        self.static_sent += 1
        out = []
        for child, mnt in ((self.f_lidar, self.lid_mount), (self.f_cam, self.cam_mount)):
            tf = TransformStamped()
            tf.header.stamp = self.get_clock().now().to_msg()
            tf.header.frame_id, tf.child_frame_id = self.f_base, child
            tf.transform.translation.x, tf.transform.translation.y, tf.transform.translation.z = [float(v) for v in mnt['xyz']]
            r = rpy_quat(*[math.radians(v) for v in mnt['rpy_deg']])
            tf.transform.rotation.x, tf.transform.rotation.y, tf.transform.rotation.z, tf.transform.rotation.w = (float(v) for v in r)
            out.append(tf)
        self.pub_static.publish(TFMessage(transforms=out))

    def position_ok(self):
        """PX4's own word that the position is good enough to map with (D-043)"""
        if not self.gate:
            return True
        lp = self.lp
        if lp is None or self.lp_t is None or self.now() - self.lp_t > 0.5:
            return False
        return bool(lp.xy_valid and lp.z_valid and not lp.dead_reckoning
                    and lp.eph <= self.max_eph and lp.epv <= self.max_epv)

    # ------------------------------------------------------------------ LiDAR
    def on_cloud(self, msg):
        if self.state not in ('survey', 'transit', 'return', 'formation'):
            return
        if not self.position_ok():
            self.n_gated += 1
            return
        n = msg.width * msg.height
        if n == 0:
            return
        off = {f.name: f.offset for f in msg.fields}
        raw = np.frombuffer(msg.data, dtype=np.uint8).reshape(n, msg.point_step)
        xyz = np.stack([raw[:, off[c]:off[c] + 4].copy().view(np.float32)[:, 0] for c in 'xyz'], axis=1)
        r = np.linalg.norm(xyz, axis=1)
        keep = np.isfinite(r) & (r > self.min_r) & (r < self.max_r)
        xyz = xyz[keep]
        if not len(xyz):
            return
        vox = np.unique(np.floor(xyz / self.res).astype(np.int32), axis=0)
        pts = ((vox + 0.5) * self.res).astype(np.float32)
        out = PointCloud2()
        out.header.stamp = msg.header.stamp
        out.header.frame_id = self.f_lidar
        out.height, out.width = 1, len(pts)
        out.fields = [PointField(name=c, offset=4 * i, datatype=PointField.FLOAT32, count=1) for i, c in enumerate('xyz')]
        out.is_bigendian, out.point_step, out.row_step, out.is_dense = False, 12, 12 * len(pts), True
        out.data = pts.tobytes()
        self.pub_scan.publish(out)
        self.n_scan += 1

    # ------------------------------------------------------------------ photos
    def maybe_photo(self, p, q):
        if self.state != 'survey' or self.img is None or self.gp is None or not self.position_ok():
            return
        if self.last_photo is not None and math.dist(p[:2], self.last_photo[:2]) < self.spacing:
            return
        self.last_photo = p
        im = self.img
        arr = np.frombuffer(im.data, dtype=np.uint8).reshape(im.height, im.width, -1)
        import cv2
        bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR) if im.encoding == 'rgb8' else arr
        self.n_photo += 1
        name = f'drone{self.me}_{self.n_photo:05d}.jpg'
        cv2.imwrite(os.path.join(self.out, name), bgr, [cv2.IMWRITE_JPEG_QUALITY, 90])
        roll, pitch, yaw = [math.degrees(v) for v in quat_ned_frd_to_euler(self.att.q)]
        fx = (im.width / 2) / math.tan(self.hfov / 2)
        ground_u = self.home_u()
        foot = self.footprint(p, q, im.width, im.height, fx, ground_u)
        side = {'file': name, 'drone': self.me, 't_sim': round(self.now(), 3),
                'lat': self.gp.lat, 'lon': self.gp.lon, 'alt_amsl_m': round(self.gp.alt, 3),
                'height_above_takeoff_m': round(-self.lp.z, 3), 'map_enu_m': [round(v, 3) for v in p],
                'attitude_deg': {'roll': round(roll, 3), 'pitch': round(pitch, 3), 'yaw': round(yaw, 3),
                                 'convention': 'PX4 NED/FRD, yaw from north clockwise'},
                'camera': {'mount': self.cam_mount, 'width_px': im.width, 'height_px': im.height,
                           'hfov_rad': self.hfov, 'fx_px': round(fx, 3), 'fy_px': round(fx, 3),
                           'cx_px': im.width / 2, 'cy_px': im.height / 2, 'distortion': 'none (ideal pinhole)'},
                'footprint_map_enu': foot,
                'note': 'position and attitude are what PX4 estimated (EKF), not ground truth'}
        with open(os.path.join(self.out, name.replace('.jpg', '.json')), 'w') as f:
            json.dump(side, f, indent=1)
        self.csvw.writerow([name, self.gp.lat, self.gp.lon, round(self.gp.alt, 3), round(roll, 3), round(pitch, 3),
                            round(yaw, 3), round(self.now(), 3)])
        self.csv.flush()
        self.pub_photo.publish(String(data=json.dumps({'k': self.me, 'file': name, 'p': side['map_enu_m'],
                                                       'footprint': foot, 't': side['t_sim']})))

    def home_u(self):
        """ground level for footprints: the take-off height (EKF origin) in the map frame"""
        return self.off[2]

    def footprint(self, p, q, w, h, f, ground_u):
        """corners of the image on flat ground at ground_u (map ENU)"""
        rm = rot(rpy_quat(*[math.radians(v) for v in self.cam_mount['rpy_deg']]))
        rb = rot(q)
        out = []
        for u, v in ((0, 0), (w, 0), (w, h), (0, h)):
            d_cam = np.array([1.0, -(u - w / 2) / f, -(v - h / 2) / f])      # camera link: x optical, y left, z up
            d = rb @ (rm @ d_cam)
            if d[2] >= -1e-3:
                return None
            s = (ground_u - p[2]) / d[2]
            out.append([round(p[0] + s * d[0], 2), round(p[1] + s * d[1], 2)])
        return out


def main():
    rclpy.init(args=sys.argv)
    n = Mapper()
    try:
        rclpy.spin(n)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        n.csv.close()
        n.destroy_node()
        rclpy.try_shutdown()
