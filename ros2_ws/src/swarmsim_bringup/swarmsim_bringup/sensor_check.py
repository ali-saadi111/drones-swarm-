"""Phase 2 sensor check: per-drone rates and measured noise vs configured noise.

Run with the swarm up and every drone at rest on the ground (static scene), so that frame-to-frame
variation of a pixel or a LiDAR beam is the sensor noise alone.

  camera: rate (wall and sim time) and noise = median over pixels of the temporal stddev of each
          pixel channel, in [0, 1] of full scale (8-bit quantisation adds ~0.0011)
  lidar:  rate and noise = median over beams of the temporal stddev of each beam's range, in m
  FC IMU: /drone_k/fmu/out/sensor_combined rate and accelerometer / gyro stddev (PX4's path:
          Gazebo IMU sensor -> PX4 gz_bridge -> sensors module -> sensor_combined)

Configured values come from worlds/generated/swarm.json (written by tools/swarm_config.py) and
PX4's stock x500_base model (IMU noise). Prints 'SENSOR_CHECK {json}'.
"""
import json
import os
import sys
import time

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from sensor_msgs.msg import Image, Imu, PointCloud2
from px4_msgs.msg import SensorCombined

PX4_QOS = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                     history=HistoryPolicy.KEEP_LAST, depth=1)
# PX4 v1.18.0 Tools/simulation/gz/models/x500_base/model.sdf
X500_IMU = {'accel_stddev_xy': 0.00637, 'accel_stddev_z': 0.00686, 'gyro_stddev': 0.0008726646, 'rate_hz': 250}


class Rate:
    def __init__(self):
        self.n, self.w0, self.w1, self.s0, self.s1 = 0, None, None, None, None

    def add(self, stamp):
        w = time.monotonic()
        if self.n == 0:
            self.w0, self.s0 = w, stamp
        self.w1, self.s1 = w, stamp
        self.n += 1

    def out(self):
        if self.n < 2:
            return {'msgs': self.n, 'wall_hz': 0.0, 'sim_hz': 0.0}
        return {'msgs': self.n, 'wall_hz': round((self.n - 1) / (self.w1 - self.w0), 2),
                'sim_hz': round((self.n - 1) / (self.s1 - self.s0), 2) if self.s1 > self.s0 else 0.0}


class SensorCheck(Node):
    def __init__(self, swarm, duration, warmup, max_frames):
        super().__init__('sensor_check')
        self.duration, self.warmup, self.max_frames = duration, warmup, max_frames
        self.t0 = time.monotonic()
        # DRONES="3" (or "1,2") checks only those drones: run one process per drone so a single
        # Python process does not become the bottleneck and drop messages.
        only = os.environ.get('DRONES')
        if only:
            keep = {int(x) for x in only.split(',')}
            swarm = dict(swarm, drones=[d for d in swarm['drones'] if d['id'] in keep])
        self.swarm = swarm
        self.rates, self.frames, self.ranges, self.imu = {}, {}, {}, {}
        for d in swarm['drones']:
            k = d['id']
            cam = d['topics']['camera']
            self.rates[cam] = Rate(); self.frames[cam] = []
            self.create_subscription(Image, cam, lambda m, t=cam: self.on_image(t, m), qos_profile_sensor_data)
            if 'lidar' in d['topics']:
                lid = d['topics']['lidar']
                self.rates[lid] = Rate(); self.ranges[lid] = []
                self.create_subscription(PointCloud2, lid, lambda m, t=lid: self.on_cloud(t, m), qos_profile_sensor_data)
            imu = f'/drone_{k}/fmu/out/sensor_combined'
            self.rates[imu] = Rate(); self.imu[imu] = []
            self.create_subscription(SensorCombined, imu, lambda m, t=imu: self.on_imu(t, m), PX4_QOS)
            raw = f'/drone_{k}/gz/imu'     # Gazebo's IMU before PX4, if tools/measure.sh bridged it
            self.rates[raw] = Rate(); self.imu[raw] = []
            self.create_subscription(Imu, raw, lambda m, t=raw: self.on_raw_imu(t, m), qos_profile_sensor_data)

    def measuring(self):
        return time.monotonic() - self.t0 >= self.warmup

    def done(self):
        return time.monotonic() - self.t0 >= self.warmup + self.duration

    @staticmethod
    def stamp(msg):
        return msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9

    def on_image(self, t, m):
        if not self.measuring():
            return
        self.rates[t].add(self.stamp(m))
        if len(self.frames[t]) < self.max_frames:
            a = np.frombuffer(m.data, dtype=np.uint8).reshape(m.height, m.step)[:, :m.width * 3]
            self.frames[t].append(a[::4, ::4].astype(np.float32))   # every 4th pixel is plenty

    def on_cloud(self, t, m):
        if not self.measuring():
            return
        self.rates[t].add(self.stamp(m))
        if len(self.ranges[t]) < self.max_frames:
            off = {f.name: f.offset for f in m.fields}
            raw = np.frombuffer(m.data, dtype=np.uint8).reshape(-1, m.point_step)
            xyz = np.stack([raw[:, off[c]:off[c] + 4].copy().view(np.float32)[:, 0] for c in 'xyz'], axis=1)
            self.ranges[t].append(np.linalg.norm(xyz, axis=1))

    def on_imu(self, t, m):
        if not self.measuring():
            return
        self.rates[t].add(m.timestamp * 1e-6)   # PX4 timestamp (us since boot, sim-time locked)
        if len(self.imu[t]) < 20000:
            self.imu[t].append(list(m.accelerometer_m_s2) + list(m.gyro_rad))

    def on_raw_imu(self, t, m):
        if not self.measuring():
            return
        self.rates[t].add(self.stamp(m))
        if len(self.imu[t]) < 20000:
            a, g = m.linear_acceleration, m.angular_velocity
            self.imu[t].append([a.x, a.y, a.z, g.x, g.y, g.z])

    def report(self):
        cfg = self.swarm['sensors']
        out = {'mode': self.swarm['mode'], 'drones': {}}
        for d in self.swarm['drones']:
            k, r = d['id'], {}
            cam = d['topics']['camera']
            fr = self.frames[cam]
            cam_noise = None
            if len(fr) >= 10:
                # Pooled RMS of each pixel's deviation from its own mean (static scene), leaving out
                # pixels near black or white where clipping hides noise. Not a median: Gazebo's
                # ogre2 noise (|z|^2.1) is heavy-tailed, so a median of stddevs reads far too low.
                a = np.stack(fr)
                m = a.mean(axis=0)
                ok = (m > 10) & (m < 245)
                cam_noise = float(np.sqrt(a.var(axis=0)[ok].mean()) / 255.0) if ok.any() else None
            r['camera'] = dict(self.rates[cam].out(), target_hz=cfg['camera']['rate_hz'],
                               noise_measured=None if cam_noise is None else round(cam_noise, 5),
                               noise_configured=cfg['camera']['noise_stddev'], frames_used=len(fr))
            if 'lidar' in d['topics']:
                lid = d['topics']['lidar']
                rg = self.ranges[lid]
                lid_noise, beams = None, 0
                if len(rg) >= 10 and len({len(x) for x in rg}) == 1:
                    a = np.stack(rg)
                    ok = np.all(np.isfinite(a) & (a > cfg['lidar']['range_m'][0]) & (a < cfg['lidar']['range_m'][1] * 0.99), axis=0)
                    beams = int(ok.sum())
                    if beams:
                        lid_noise = float(np.median(np.std(a[:, ok], axis=0)))
                r['lidar'] = dict(self.rates[lid].out(), target_hz=cfg['lidar']['rate_hz'],
                                  noise_measured_m=None if lid_noise is None else round(lid_noise, 5),
                                  noise_configured_m=cfg['lidar']['noise_stddev_m'], beams_with_returns=beams,
                                  scans_used=len(rg))
            imu = f'/drone_{k}/fmu/out/sensor_combined'
            s = np.array(self.imu[imu]) if self.imu[imu] else np.zeros((0, 6))
            r['fc_imu'] = dict(self.rates[imu].out(), target_hz=X500_IMU['rate_hz'],
                               accel_stddev_measured=[round(float(v), 5) for v in s[:, :3].std(axis=0)] if len(s) > 10 else None,
                               gyro_stddev_measured=[round(float(v), 6) for v in s[:, 3:].std(axis=0)] if len(s) > 10 else None,
                               accel_stddev_configured=[X500_IMU['accel_stddev_xy']] * 2 + [X500_IMU['accel_stddev_z']],
                               gyro_stddev_configured=X500_IMU['gyro_stddev'])
            raw = f'/drone_{k}/gz/imu'
            s = np.array(self.imu[raw]) if self.imu[raw] else np.zeros((0, 6))
            if len(s) > 10:
                r['gz_imu'] = dict(self.rates[raw].out(), target_hz=X500_IMU['rate_hz'],
                                   accel_stddev_measured=[round(float(v), 5) for v in s[:, :3].std(axis=0)],
                                   gyro_stddev_measured=[round(float(v), 6) for v in s[:, 3:].std(axis=0)])
            out['drones'][d['name']] = r
        return out


def main():
    rclpy.init(args=sys.argv)
    swarm = json.load(open(os.environ.get('SWARM_JSON', os.path.expanduser('~/dev/swarmsim/worlds/generated/swarm.json'))))
    node = SensorCheck(swarm, float(os.environ.get('CHECK_S', '30')), 3.0, int(os.environ.get('MAX_FRAMES', '60')))
    while rclpy.ok() and not node.done():
        rclpy.spin_once(node, timeout_sec=0.02)
    print('SENSOR_CHECK ' + json.dumps(node.report(), sort_keys=True), flush=True)
    node.destroy_node()
    rclpy.try_shutdown()


if __name__ == '__main__':
    main()
