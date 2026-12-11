"""Ground station (namespace /gcs): what an operator's laptop would run.

Downlink in (from every drone k, topics the drones publish for the ground; NOT modelled as a
radio link with loss/bandwidth, see docs/SIM_VS_REALITY.md):
  /drone_k/map/scan (PointCloud2, voxel-thinned LiDAR in drone_k/lidar_link), /drone_k/tf,
  /drone_k/tf_static, /drone_k/map/photo (JSON), /drone_k/autonomy/status (JSON).
Out:
  /gcs/tf, /gcs/tf_static   all drones' transforms (frame names are unique per drone)
  /gcs/cloud_in             every scan, unchanged, for octomap_server (raycasts from the LiDAR)
  /gcs/map_preview          std_msgs/String JSON, every 2 s: occupied voxels of the merged OctoMap
                            thinned server-side to a coarse grid (preview_cell_m, capped at
                            preview_max points), photo footprints, coverage, drone states
  /gcs/coverage             std_msgs/String JSON: covered fraction of the survey area
Coverage = area of the survey rectangle inside at least one photo footprint / rectangle area,
rasterised on a coverage_cell_m grid (docs/INTERFACE.md "Coverage").
Writes $RUN_DIR/gcs_coverage.jsonl and, at exit, gcs_coverage.png and the final numbers.
"""
import json
import math
import os
import sys
import time

import numpy as np
import rclpy
from rclpy.executors import ExternalShutdownException
import yaml
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import PointCloud2
from std_msgs.msg import String
from tf2_msgs.msg import TFMessage

from swarmsim_autonomy.plan import Survey

STATIC = QoSProfile(reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                    history=HistoryPolicy.KEEP_LAST, depth=10)


def in_poly(xs, ys, poly):
    """vectorised point-in-convex/simple polygon (even-odd)"""
    inside = np.zeros(xs.shape, bool)
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        c = ((y1 > ys) != (y2 > ys)) & (xs < (x2 - x1) * (ys - y1) / ((y2 - y1) or 1e-12) + x1)
        inside ^= c
    return inside


class Gcs(Node):
    def __init__(self):
        super().__init__('ground_station')
        self.m = yaml.safe_load(open(self.declare_parameter('mission', '').value))
        self.n = int(self.declare_parameter('drones', 1).value)
        self.cell = float(self.declare_parameter('preview_cell_m', 2.0).value)
        self.max_pts = int(self.declare_parameter('preview_max', 6000).value)
        cc = float(self.declare_parameter('coverage_cell_m', 1.0).value)
        self.run = os.environ.get('RUN_DIR', '.')
        self.survey = None
        if self.m.get('type', 'survey') == 'survey':
            a, cam = self.m['area'], self.m.get('camera', {})
            self.survey = Survey(tuple(a['center']), tuple(a['size']), a.get('heading_deg', 0.0), float(self.m['altitude_m']),
                                 cam.get('hfov_rad', 1.5708), cam.get('width_px', 640), cam.get('height_px', 360),
                                 a.get('overlap', 0.75), a.get('sidelap', 0.6))
            poly = self.survey.corners()
            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            gx, gy = np.meshgrid(np.arange(min(xs) + cc / 2, max(xs), cc), np.arange(min(ys) + cc / 2, max(ys), cc))
            m = in_poly(gx, gy, poly)
            self.gx, self.gy = gx[m], gy[m]
            self.cov = np.zeros(self.gx.shape, np.uint16)       # photos per cell
            self.cov_by = {}                                    # drone -> covered mask
            self.cc = cc
        self.photos = []
        self.status = {}
        self.voxels = None
        self.t0 = time.time()
        self.cov_log = open(os.path.join(self.run, 'gcs_coverage.jsonl'), 'a')
        self.pub_tf = self.create_publisher(TFMessage, 'tf', 100)
        self.pub_static = self.create_publisher(TFMessage, 'tf_static', STATIC)
        self.pub_cloud = self.create_publisher(PointCloud2, 'cloud_in', 20)
        self.pub_prev = self.create_publisher(String, 'map_preview', 2)
        self.pub_cov = self.create_publisher(String, 'coverage', 10)
        self.scans = 0
        for k in range(1, self.n + 1):
            base = f'/drone_{k}'
            self.create_subscription(TFMessage, base + '/tf', self.pub_tf.publish, 50)
            self.create_subscription(TFMessage, base + '/tf_static', self.pub_static.publish, STATIC)
            self.create_subscription(PointCloud2, base + '/map/scan', self.on_scan, 10)
            self.create_subscription(String, base + '/map/photo', self.on_photo, 50)
            self.create_subscription(String, base + '/autonomy/status', self.on_status, 10)
        self.create_subscription(PointCloud2, 'octomap_point_cloud_centers', self.on_octo, 2)
        self.create_timer(2.0, self.preview)
        self.get_logger().info(f'ground station up for {self.n} drones')

    def on_scan(self, m):
        self.scans += 1
        self.pub_cloud.publish(m)

    def on_status(self, m):
        s = json.loads(m.data)
        self.status[s['k']] = s

    def on_photo(self, m):
        p = json.loads(m.data)
        self.photos.append(p)
        if self.survey is None or not p.get('footprint'):
            return
        hit = in_poly(self.gx, self.gy, p['footprint'])
        self.cov += hit
        k = p['k']
        self.cov_by[k] = self.cov_by.get(k, np.zeros(self.gx.shape, bool)) | hit

    def on_octo(self, m):
        n = m.width * m.height
        if not n:
            return
        off = {f.name: f.offset for f in m.fields}
        raw = np.frombuffer(m.data, dtype=np.uint8).reshape(n, m.point_step)
        self.voxels = np.stack([raw[:, off[c]:off[c] + 4].copy().view(np.float32)[:, 0] for c in 'xyz'], axis=1)

    def coverage(self):
        if self.survey is None:
            return None
        covered = float((self.cov > 0).mean()) if len(self.cov) else 0.0
        by = {k: round(float(v.mean()), 4) for k, v in sorted(self.cov_by.items())}
        return {'covered': round(covered, 4), 'by_drone': by, 'photos': len(self.photos),
                'cell_m': self.cc, 'area_m2': round(len(self.cov) * self.cc ** 2, 1)}

    def preview(self):
        t = self.get_clock().now().nanoseconds * 1e-9
        cov = self.coverage()
        pts, nvox = [], 0
        if self.voxels is not None:
            nvox = len(self.voxels)
            g = np.unique(np.floor(self.voxels / self.cell).astype(np.int32), axis=0)
            if len(g) > self.max_pts:                    # keep the highest cell of each column first
                g = g[np.lexsort((-g[:, 2], g[:, 1], g[:, 0]))]
                _, first = np.unique(g[:, :2], axis=0, return_index=True)
                g = g[first][:self.max_pts]
            pts = ((g + 0.5) * self.cell).round(1).tolist()
        msg = {'t': round(t, 1), 'frame': 'map', 'reference': self.m['reference'], 'cell_m': self.cell,
               'voxels_full': nvox, 'points': pts, 'coverage': cov, 'scans': self.scans,
               'area': self.survey.corners() if self.survey else None,
               'footprints': [[p['k'], p['footprint']] for p in self.photos[-400:] if p.get('footprint')],
               'drones': {k: {'st': s.get('st'), 'p': s.get('p'), 'q': s.get('q'), 'done': s.get('done')}
                          for k, s in self.status.items()}}
        self.pub_prev.publish(String(data=json.dumps(msg, separators=(',', ':'))))
        if cov:
            rec = dict(cov, t=round(t, 1), voxels=nvox)
            self.cov_log.write(json.dumps(rec) + '\n')
            self.cov_log.flush()
            self.pub_cov.publish(String(data=json.dumps(rec)))

    def finish(self):
        cov = self.coverage()
        out = {'coverage': cov, 'voxels': 0 if self.voxels is None else len(self.voxels), 'scans': self.scans}
        print('GCS ' + json.dumps(out), flush=True)
        json.dump(out, open(os.path.join(self.run, 'gcs_final.json'), 'w'), indent=1)
        if self.survey is None:
            return
        try:
            import matplotlib
            matplotlib.use('Agg')
            import matplotlib.pyplot as plt
            fig, ax = plt.subplots(figsize=(7, 7))
            ax.scatter(self.gx, self.gy, c=np.minimum(self.cov, 8), s=2, cmap='viridis', marker='s')
            poly = self.survey.corners() + [self.survey.corners()[0]]
            ax.plot([p[0] for p in poly], [p[1] for p in poly], 'k-')
            for k, s in self.status.items():
                if s.get('p'):
                    ax.annotate(f'{k}', s['p'][:2])
            ax.set_aspect('equal')
            ax.set_title(f"photo coverage {cov['covered'] * 100:.1f} % ({cov['photos']} photos); colour = photos per cell")
            ax.set_xlabel('east (m)')
            ax.set_ylabel('north (m)')
            fig.savefig(os.path.join(self.run, 'gcs_coverage.png'), dpi=110, bbox_inches='tight')
        except Exception as e:  # noqa: BLE001
            self.get_logger().warn(f'plot failed: {e}')


def main():
    rclpy.init(args=sys.argv)
    n = Gcs()
    try:
        rclpy.spin(n)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        n.finish()
        n.destroy_node()
        rclpy.try_shutdown()
