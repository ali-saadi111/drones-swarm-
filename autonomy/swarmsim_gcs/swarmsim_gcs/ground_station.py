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
  /gcs/events               std_msgs/String JSON, one per event: drone state changes, lanes done,
                            re-allocations, mission commands (sim time `t`, `severity`)
Uplink (Phase 6, dashboard mission panel): /gcs/mission_cmd (std_msgs/String JSON)
  {"cmd": "start", "mission": {...partial...}, "drones": [ids]} merged over the template for its
  type; {"cmd": "start"} without a mission flies the loaded mission file (one with standby: true
  and a full mission, e.g. ./demo.sh; tools/launch.sh --wait-start);
  type (`mission_dir`/survey_langnau.yaml or formation_langnau.yaml) and sent to each
  /drone_k/autonomy/command; {"cmd": "pause"|"resume"|"abort", "drones": [ids]} relayed as is.
Coverage = area of the survey rectangle inside at least one photo footprint / rectangle area,
rasterised on a coverage_cell_m grid (docs/INTERFACE.md "Coverage").
Writes $RUN_DIR/gcs_coverage.jsonl and, at exit, gcs_coverage.png and the final numbers.
"""
import copy
import json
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
        mpath = self.declare_parameter('mission', '').value
        self.m = yaml.safe_load(open(mpath))
        self.mission_dir = self.declare_parameter('mission_dir', os.path.dirname(mpath)).value
        self.n = int(self.declare_parameter('drones', 1).value)
        self.cell = float(self.declare_parameter('preview_cell_m', 2.0).value)
        self.max_pts = int(self.declare_parameter('preview_max', 6000).value)
        self.cc = float(self.declare_parameter('coverage_cell_m', 1.0).value)
        self.run = os.environ.get('RUN_DIR', '.')
        self.mission_state = 'standby' if self.m.get('standby') else 'running'
        self.setup_mission()
        self.photos = []
        self.status = {}
        self.voxels = None
        self.t0 = time.time()
        self.owner = {}
        self.seen = {}                                          # drone -> (state, done, gen) last seen
        self.why_seen = {}                                      # drone -> reason of its last state change
        self.cov_log = open(os.path.join(self.run, 'gcs_coverage.jsonl'), 'a')
        self.pub_tf = self.create_publisher(TFMessage, 'tf', 100)
        self.pub_static = self.create_publisher(TFMessage, 'tf_static', STATIC)
        self.pub_cloud = self.create_publisher(PointCloud2, 'cloud_in', 20)
        self.pub_prev = self.create_publisher(String, 'map_preview', 2)
        self.pub_cov = self.create_publisher(String, 'coverage', 10)
        self.pub_ev = self.create_publisher(String, 'events', 50)
        self.pub_cmd = {}
        self.scans = 0
        for k in range(1, self.n + 1):
            base = f'/drone_{k}'
            self.create_subscription(TFMessage, base + '/tf', self.pub_tf.publish, 50)
            self.create_subscription(TFMessage, base + '/tf_static', self.pub_static.publish, STATIC)
            self.create_subscription(PointCloud2, base + '/map/scan', self.on_scan, 10)
            self.create_subscription(String, base + '/map/photo', self.on_photo, 50)
            self.create_subscription(String, base + '/autonomy/status', self.on_status, 10)
            self.pub_cmd[k] = self.create_publisher(String, base + '/autonomy/command', 10)
        self.create_subscription(PointCloud2, 'octomap_point_cloud_centers', self.on_octo, 2)
        self.create_subscription(String, 'mission_cmd', self.on_mission_cmd, 10)
        self.create_timer(2.0, self.preview)
        self.get_logger().info(f'ground station up for {self.n} drones ({self.mission_state})')

    def event(self, text, severity='info', **kw):
        rec = dict(t=round(self.get_clock().now().nanoseconds * 1e-9, 2), severity=severity, ev=text, **kw)
        self.pub_ev.publish(String(data=json.dumps(rec)))

    def setup_mission(self):
        cc = self.cc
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

    def on_mission_cmd(self, m):
        try:
            c = json.loads(m.data)
        except ValueError:
            return self.event('mission command not understood', 'warning')
        cmd = c.get('cmd')
        drones = [int(k) for k in c.get('drones') or range(1, self.n + 1)]
        if cmd == 'start':
            if self.mission_state != 'standby':
                return self.event('start refused: a mission already ran (restart the sim)', 'warning')
            want = c.get('mission')
            if want is None and self.m.get('area'):
                # no mission in the command: fly the one loaded from the mission file, which waited
                # for this start (./demo.sh: start once the pre-flight checklist passed)
                mission, want = dict(self.m), {}
                kind = mission.get('type', 'survey')
                mission.pop('standby', None)
            else:
                want = want or {}
                kind = want.get('type', 'survey')
                base = yaml.safe_load(open(os.path.join(self.mission_dir, f'{kind}_langnau.yaml')))
                mission = merge(base, want)
                mission['reference'] = self.m['reference']
                mission.pop('standby', None)
                mission['name'] = want.get('name', f'dashboard {kind}')
            self.m = mission
            self.setup_mission()
            self.photos, self.cov_by, self.owner = [], {}, {}
            self.mission_state = 'running'
            for k in drones:
                self.pub_cmd[k].publish(String(data=json.dumps({'cmd': 'start', 'mission': mission, 'drones': drones})))
            self.event(f'mission started: {kind}', 'info', drones=drones, mission=want)
        elif cmd in ('pause', 'resume', 'abort'):
            for k in drones:
                self.pub_cmd[k].publish(String(data=json.dumps({'cmd': cmd})))
            if cmd == 'pause':
                self.mission_state = 'paused'
            elif cmd == 'resume':
                self.mission_state = 'running'
            else:
                self.mission_state = 'aborted'
            self.event(f'mission {cmd}', 'warning' if cmd == 'abort' else 'info', drones=drones)

    def on_scan(self, m):
        self.scans += 1
        self.pub_cloud.publish(m)

    def on_status(self, m):
        s = json.loads(m.data)
        k = s['k']
        self.status[k] = s
        st, done, gen = s.get('st'), set(s.get('done') or []), s.get('gen', 0)
        prev = self.seen.get(k)
        self.seen[k] = (st, done, gen)
        for lid in s.get('q') or []:
            self.owner[lid] = k                          # lane -> drone that holds it (last seen)
        if prev is None:
            return
        if st != prev[0]:
            sev = {'failed': 'critical', 'rtl': 'warning', 'paused': 'info'}.get(st, 'info')
            self.event(f'drone {k}: {self.words(k, prev[0], st, s.get("why"), s.get("bat"))}', sev, k=k, st=st, prev=prev[0], why=s.get('why'))
            self.why_seen[k] = s.get('why')
        if gen > prev[2] and k == s.get('leader'):
            # the dashboard's debrief counts events that start with "Lanes re-allocated"
            self.event('lanes re-allocated among the remaining drones', 'warning', k=k, gen=gen, alloc=s.get('alloc'))
        for lane in sorted(done - prev[1]):
            if not any(lane in v[1] for j, v in self.seen.items() if j != k):
                self.event(f'lane {lane + 1} done', 'info', k=k, lane=lane)

    # plain words for the dashboard (the agents' logs keep "state A -> B" for the tools)
    PHRASE = {'boot': 'starting', 'arming': 'arming', 'climb': 'taking off', 'transit': 'flying to its lane',
              'survey': 'surveying its lane', 'formation': 'flying in formation', 'return': 'flying home',
              'landing': 'landing', 'landed': 'landed', 'paused': 'holding (mission paused)',
              'standby': 'waiting on the ground', 'hold': 'holding'}

    def words(self, k, before, st, why, bat=None):
        if st == 'rtl':
            return 'battery low, flying home' if why == 'battery' else 'flying home (PX4 return)'
        if st == 'failed':
            if why and why.startswith('attitude'):
                return 'lost control, autonomy stopped'
            # the battery sent it home first, or is critical now (rtl and failed can fall in one status period)
            if (before == 'rtl' and self.why_seen.get(k) == 'battery') or (bat is not None and bat < 0.15):
                return 'PX4 is landing it (battery critical)'
            return 'PX4 failsafe took over'
        return self.PHRASE.get(st, st)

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
        cell = self.cell
        if self.voxels is not None:
            nvox = len(self.voxels)
            # the whole map within preview_max points: keep the highest cell of each column, and
            # if there are still too many columns, coarsen the grid (1.25x steps) until they fit
            while True:
                g = np.unique(np.floor(self.voxels / cell).astype(np.int32), axis=0)
                if len(g) <= self.max_pts:
                    break
                g = g[np.lexsort((-g[:, 2], g[:, 1], g[:, 0]))]
                _, first = np.unique(g[:, :2], axis=0, return_index=True)
                g = g[first]
                if len(g) <= self.max_pts:
                    break
                cell *= 1.25
            pts = ((g + 0.5) * cell).round(1).tolist()
        if self.mission_state in ('running', 'aborted') and self.status and \
                all(s.get('st') in ('landed', 'failed', 'standby') for s in self.status.values()) and \
                any(s.get('st') in ('landed', 'failed') for s in self.status.values()):
            self.mission_state = 'done'
            self.event('mission done: every drone landed or failed', 'info')
        msg = {'t': round(t, 1), 'frame': 'map', 'reference': self.m['reference'], 'cell_m': round(cell, 2),
               'voxels_full': nvox, 'points': pts, 'coverage': cov, 'scans': self.scans,
               'area': self.survey.corners() if self.survey else None,
               'footprints': [[p['k'], p['footprint']] for p in self.photos[-400:] if p.get('footprint')],
               'drones': {k: {'st': s.get('st'), 'p': s.get('p'), 'q': s.get('q'), 'done': s.get('done'),
                              'cur': s.get('cur'), 'home': s.get('home')}
                          for k, s in self.status.items()},
               'mission': {'state': self.mission_state, 'type': self.m.get('type', 'survey'), 'name': self.m.get('name'),
                           'standby': bool(self.m.get('standby')), 'altitude_m': self.m.get('altitude_m'),
                           'separation_m': self.m.get('separation_m')},
               'plan': self.plan_json()}
        self.pub_prev.publish(String(data=json.dumps(msg, separators=(',', ':'))))
        if cov:
            rec = dict(cov, t=round(t, 1), voxels=nvox)
            self.cov_log.write(json.dumps(rec) + '\n')
            self.cov_log.flush()
            self.pub_cov.publish(String(data=json.dumps(rec)))

    def plan_json(self):
        """lanes (id, start, end) with their strip width, and formation waypoints, mission ENU"""
        out = {'lanes': [], 'width_m': None, 'waypoints': None, 'owner': {str(k): v for k, v in self.owner.items()}}
        if self.survey is not None:
            out['lanes'] = [[l.id, [round(v, 1) for v in l.a], [round(v, 1) for v in l.b]] for l in self.survey.lanes]
            out['width_m'] = round(self.survey.lane_spacing, 1)
        if self.m.get('type') == 'formation':
            out['waypoints'] = self.m['formation']['waypoints']
        return out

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


def merge(a, b):
    """deep merge b over a (dicts); lists and scalars of b replace a's"""
    out = copy.deepcopy(a)
    for k, v in b.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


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
