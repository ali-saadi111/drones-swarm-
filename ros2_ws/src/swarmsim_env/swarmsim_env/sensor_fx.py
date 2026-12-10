"""Sensor-side weather and dropout stage (Phase 4), between the raw sensors and what autonomy reads.

  raw (Gazebo, via ros_gz)            processed (what autonomy must use)
  /drone_k/camera/image          ->   /drone_k/perception/camera/image
  /drone_k/lidar/points          ->   /drone_k/perception/lidar/points

Effects (state from /swarm/env_state, set through /swarm/inject):
  camera  rain: streaks + contrast loss + drops on the lens; fog: Koschmieder attenuation toward a
          grey airlight, by an assumed scene depth; light: exposure scaled down, shot + read noise
          up (gain); camera_drop rate r: each frame dropped with probability r.
  lidar   rain: random point dropout and spurious near returns (drops in the beam);
          fog: returns beyond the fog's range lost, extra noise; lidar_drop as for camera.
These are image/point-cloud processing only. Gazebo's physics, the airframe and its electronics
do not see rain, fog or darkness at all (SIM_VS_REALITY #20).
"""
import json
import math

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image, PointCloud2
from std_msgs.msg import String

from .common import LATCHED, load_swarm

ASSUMED_DEPTH_M = 60.0    # camera: one depth for the whole frame (no depth image); stated in SIM_VS_REALITY


class SensorFx(Node):
    def __init__(self):
        super().__init__('sensor_fx')
        self.sw = load_swarm(self.declare_parameter('swarm_json', '').value or None)
        seed = int(self.declare_parameter('seed', 11).value)
        self.rng = np.random.default_rng(seed)
        self.state = None
        self.stats = {}
        self.create_subscription(String, '/swarm/env_state', self.on_state, LATCHED)
        for d in self.sw['drones']:
            name = d['name']
            topics = d.get('topics', {})
            self.stats[name] = {'cam_in': 0, 'cam_out': 0, 'lidar_in': 0, 'lidar_out': 0}
            if 'camera' in topics:
                pub = self.create_publisher(Image, f'/{name}/perception/camera/image', qos_profile_sensor_data)
                self.create_subscription(Image, topics['camera'],
                                         lambda m, n=name, p=pub: self.on_image(n, m, p), qos_profile_sensor_data)
            if 'lidar' in topics:
                pub = self.create_publisher(PointCloud2, f'/{name}/perception/lidar/points', qos_profile_sensor_data)
                self.create_subscription(PointCloud2, topics['lidar'],
                                         lambda m, n=name, p=pub: self.on_points(n, m, p), qos_profile_sensor_data)
        self.pub_stats = self.create_publisher(String, '/swarm/sensor_fx/stats', 10)
        self.create_timer(2.0, lambda: self.pub_stats.publish(String(data=json.dumps(self.stats))))
        self.get_logger().info('sensor_fx up: /drone_k/perception/... topics')

    def on_state(self, m):
        self.state = json.loads(m.data)

    def weather(self):
        return (self.state or {}).get('weather', {'rain': 0.0, 'fog_visibility_m': None, 'light': 1.0})

    def drop_rate(self, name, sensor):
        return ((self.state or {}).get('drones', {}).get(name, {}) or {}).get(sensor + '_drop_rate', 0.0)

    # ------------------------------------------------------------------ camera
    def on_image(self, name, msg, pub):
        st = self.stats[name]
        st['cam_in'] += 1
        r = self.drop_rate(name, 'camera')
        if r > 0 and self.rng.random() < r:
            return
        w = self.weather()
        rain, vis, light = w.get('rain', 0.0), w.get('fog_visibility_m'), w.get('light', 1.0)
        if rain <= 0 and not vis and light >= 0.999:
            pub.publish(msg)
            st['cam_out'] += 1
            return
        if msg.encoding not in ('rgb8', 'bgr8'):
            pub.publish(msg)
            return
        img = np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.step)[:, :msg.width * 3]
        f = img.reshape(msg.height, msg.width, 3).astype(np.float32) / 255.0
        if vis:   # Koschmieder: transmission t = exp(-3.912 d / V) at the assumed depth
            t = math.exp(-3.912 * ASSUMED_DEPTH_M / max(vis, 1.0))
            f = f * t + 0.78 * (1 - t)
        if rain > 0:
            h, wd = f.shape[:2]
            f = f * (1 - 0.25 * rain) + 0.25 * rain * 0.6          # wet, washed-out contrast
            n = int(rain * 400)                                       # streaks
            xs = self.rng.integers(0, wd, n)
            ys = self.rng.integers(0, h, n)
            ln = int(max(4, h * 0.04))
            for x, y in zip(xs, ys):
                f[y:y + ln, x] = np.minimum(1.0, f[y:y + ln, x] * 0.6 + 0.45)
            for _ in range(int(rain * 6)):                            # drops on the lens: blurred blobs
                cx, cy, rr = self.rng.integers(0, wd), self.rng.integers(0, h), int(self.rng.integers(6, 24))
                y0, y1, x0, x1 = max(0, cy - rr), min(h, cy + rr), max(0, cx - rr), min(wd, cx + rr)
                if y1 > y0 and x1 > x0:
                    f[y0:y1, x0:x1] = f[y0:y1, x0:x1].mean(axis=(0, 1)) * 0.7 + 0.3 * f[y0:y1, x0:x1]
        if light < 0.999:   # less light: same exposure time, gain raised -> darker and noisier
            f = f * light
            gain = 1.0 / max(light, 0.05)
            sigma = 0.004 * math.sqrt(gain) + 0.01 * (gain - 1) / 10
            f = f + self.rng.normal(0, sigma, f.shape).astype(np.float32)
        out = Image()
        out.header, out.height, out.width, out.encoding = msg.header, msg.height, msg.width, msg.encoding
        out.is_bigendian, out.step = msg.is_bigendian, msg.width * 3
        out.data = (np.clip(f, 0, 1) * 255).astype(np.uint8).tobytes()
        pub.publish(out)
        st['cam_out'] += 1

    # ------------------------------------------------------------------ lidar
    def on_points(self, name, msg, pub):
        st = self.stats[name]
        st['lidar_in'] += 1
        r = self.drop_rate(name, 'lidar')
        if r > 0 and self.rng.random() < r:
            return
        w = self.weather()
        rain, vis = w.get('rain', 0.0), w.get('fog_visibility_m')
        names = [f.name for f in msg.fields]
        if (rain <= 0 and not vis) or not {'x', 'y', 'z'} <= set(names) or msg.point_step == 0:
            pub.publish(msg)
            st['lidar_out'] += 1
            return
        npts = msg.width * msg.height
        raw = np.frombuffer(msg.data, np.uint8).reshape(npts, msg.point_step).copy()
        off = {f.name: f.offset for f in msg.fields}
        xyz = np.stack([raw[:, off[c]:off[c] + 4].copy().view(np.float32)[:, 0] for c in 'xyz'], axis=1)
        rng_m = np.linalg.norm(xyz, axis=1)
        lost = ~np.isfinite(rng_m)
        if vis:   # 2-way extinction; lose returns whose echo falls below ~5 % of clear-air strength
            ext = np.exp(-2 * 3.912 * np.nan_to_num(rng_m, nan=0) / max(vis, 1.0))
            lost |= ext < 0.05
            xyz += self.rng.normal(0, 0.03, xyz.shape).astype(np.float32)
        if rain > 0:
            lost |= self.rng.random(npts) < 0.15 * rain
            spurious = self.rng.random(npts) < 0.02 * rain      # beam hits a drop: return at 0.5-4 m
            if spurious.any():
                d = self.rng.uniform(0.5, 4.0, spurious.sum()).astype(np.float32)
                u = xyz[spurious] / np.maximum(rng_m[spurious, None], 1e-3)
                xyz[spurious] = np.nan_to_num(u, nan=1.0) * d[:, None]
                lost[spurious] = False
        xyz[lost] = np.nan
        for i, c in enumerate('xyz'):
            raw[:, off[c]:off[c] + 4] = xyz[:, i:i + 1].astype(np.float32).view(np.uint8)
        out = PointCloud2()
        out.header, out.height, out.width, out.fields = msg.header, msg.height, msg.width, msg.fields
        out.is_bigendian, out.point_step, out.row_step = msg.is_bigendian, msg.point_step, msg.row_step
        out.is_dense = False
        out.data = raw.tobytes()
        pub.publish(out)
        st['lidar_out'] += 1


def main():
    rclpy.init()
    node = SensorFx()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
