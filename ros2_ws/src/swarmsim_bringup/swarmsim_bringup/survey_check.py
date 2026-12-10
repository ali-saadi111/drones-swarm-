"""Phase 3 survey check: is the world geo-referenced the same way everywhere?

Run with drones spawned on the world's survey points (tools/swarm.sh --spawn survey), resting on
the ground. For each drone, averaged over SAMPLE_S seconds once PX4 has a global position:

  truth    the drone's base_link (where its GPS antenna is) from Gazebo's pose stream
           (/world/<w>/dynamic_pose/info, model pose + PX4's 0.24 m base_link offset), converted
           to lat/lon/alt two ways: gz-math SphericalCoordinates (what Gazebo itself uses) and our
           own WGS84 ECEF conversion (tools/worldlib.py). They must agree to < 1 cm.
  navsat   what Gazebo's NavSat sensor outputs (PX4's GPS input before PX4's own noise model)
  px4      /drone_k/fmu/out/vehicle_global_position (EKF2 output) and vehicle_gps_position
  ground   Gazebo terrain height under the drone = model z at rest - REST_OFFSET (model origin
           above the contact surface, measured on PX4's flat world by the same tool, CALIBRATE=1)
  dem      swissALTI3D at the drone's true position (LV95), as local z

Env: SWARM_JSON, WORLD_JSON, SAMPLE_S (10), TIMEOUT_S (180), REST_OFFSET (m), CALIBRATE (0/1).
Prints 'SURVEY_CHECK {json}'.
"""
import json
import math
import os
import sys
import threading
import time

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from px4_msgs.msg import SensorGps, VehicleGlobalPosition

REPO = os.path.expanduser('~/dev/swarmsim')
sys.path.insert(0, os.path.join(REPO, 'tools'))
PX4_QOS = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                     history=HistoryPolicy.KEEP_LAST, depth=1)
BASE_LINK_Z = 0.24      # PX4 v1.18.0 x500_base/model.sdf: model <pose>0 0 .24</pose> (navsat on base_link)


def rotate(q, v):
    w, x, y, z = q
    u = np.array([x, y, z])
    return v + 2 * np.cross(u, np.cross(u, v) + w * v)


class Survey(Node):
    def __init__(self, sw, world):
        super().__init__('survey_check')
        self.sw, self.world = sw, world
        self.n = len(sw['drones'])
        self.px4 = {k: [] for k in range(1, self.n + 1)}
        self.gps = {k: [] for k in range(1, self.n + 1)}
        self.pose = {k: [] for k in range(1, self.n + 1)}
        self.nav = {k: [] for k in range(1, self.n + 1)}
        self.sampling = False
        self.ready = {k: False for k in range(1, self.n + 1)}
        self.lock = threading.Lock()
        for k in range(1, self.n + 1):
            self.create_subscription(VehicleGlobalPosition, f'/drone_{k}/fmu/out/vehicle_global_position',
                                     lambda m, k=k: self.on_gpos(k, m), PX4_QOS)
            self.create_subscription(SensorGps, f'/drone_{k}/fmu/out/vehicle_gps_position',
                                     lambda m, k=k: self.on_gps(k, m), PX4_QOS)
        from gz.transport13 import Node as GzNode
        from gz.msgs10.pose_v_pb2 import Pose_V
        from gz.msgs10.navsat_pb2 import NavSat
        self.gz = GzNode()
        self.gz.subscribe(Pose_V, f"/world/{sw['world_name']}/dynamic_pose/info", self.on_pose)
        for k in range(1, self.n + 1):
            self.gz.subscribe(NavSat, f"/world/{sw['world_name']}/model/drone_{k}/link/base_link/sensor/navsat_sensor/navsat",
                              lambda m, k=k: self.on_nav(k, m))

    def on_gpos(self, k, m):
        if m.lat_lon_valid and m.alt_valid:
            self.ready[k] = True
            if self.sampling:
                with self.lock:
                    self.px4[k].append((m.lat, m.lon, m.alt, m.eph, m.epv))

    def on_gps(self, k, m):
        if self.sampling:
            with self.lock:
                self.gps[k].append((m.latitude_deg, m.longitude_deg, m.altitude_msl_m))

    def on_pose(self, msg):
        if not self.sampling:
            return
        with self.lock:
            for p in msg.pose:
                if p.name.startswith('drone_'):
                    k = int(p.name[6:])
                    if k in self.pose:
                        self.pose[k].append((p.position.x, p.position.y, p.position.z,
                                             p.orientation.w, p.orientation.x, p.orientation.y, p.orientation.z))

    def on_nav(self, k, m):
        if self.sampling:
            with self.lock:
                self.nav[k].append((m.latitude_deg, m.longitude_deg, m.altitude))


def main():
    sw = json.load(open(os.environ.get('SWARM_JSON', os.path.join(REPO, 'worlds/generated/swarm.json'))))
    calibrate = os.environ.get('CALIBRATE', '0') == '1'
    sample_s = float(os.environ.get('SAMPLE_S', '10'))
    timeout = float(os.environ.get('TIMEOUT_S', '180'))
    rest = float(os.environ.get('REST_OFFSET', 'nan'))
    if calibrate:
        sw['world_name'] = sw['world']
        world = None
    else:
        world = json.load(open(os.environ.get('WORLD_JSON', sw['world_sdf'].replace('world.sdf', 'world.json'))))
        sw['world_name'] = world['world_name']
    rclpy.init()
    node = Survey(sw, world)
    ex = threading.Thread(target=rclpy.spin, args=(node,), daemon=True)
    ex.start()
    t0 = time.monotonic()
    while not all(node.ready.values()):
        if time.monotonic() - t0 > timeout:
            print('SURVEY_CHECK ' + json.dumps({'error': 'no global position', 'ready': node.ready}))
            return 1
        time.sleep(0.5)
    time.sleep(5.0)                         # let the drones settle on the ground
    node.sampling = True
    time.sleep(sample_s)
    node.sampling = False
    with node.lock:
        data = {k: (np.array(node.pose[k]), np.array(node.px4[k]), np.array(node.gps[k]), np.array(node.nav[k]))
                for k in node.pose}

    if calibrate:
        z = float(np.median(data[1][0][:, 2]))
        print('SURVEY_CHECK ' + json.dumps({'calibrate': True, 'rest_offset_m': round(z, 4),
                                            'samples': len(data[1][0])}))
        return 0

    import worldlib as wl
    from gz.math7 import SphericalCoordinates, Vector3d, Angle
    a = world['anchor']
    sc = SphericalCoordinates(SphericalCoordinates.EARTH_WGS84, Angle(math.radians(a['lat'])),
                              Angle(math.radians(a['lon'])), a['alt'], Angle(0.0))
    frame = wl.Frame(a['lat'], a['lon'], a['alt'])
    dem = wl.Raster(os.path.join(REPO, 'data', world['name'], 'raw', 'dem'))
    tz = np.load(os.path.join(os.path.dirname(world['sdf']), 'terrain_z.npy'))
    cell, half = world['terrain_grid']['cell_m'], world['size_m'] / 2
    out = []
    for k, pt in enumerate(sw['survey_points'], 1):
        P, G, S, N = data[k]
        r = {'drone': k, 'point': pt['name'], 'what': pt['what'], 'samples': [len(P), len(G), len(S), len(N)]}
        pm = P.mean(axis=0)
        q = pm[3:] / np.linalg.norm(pm[3:])
        tilt = math.degrees(math.acos(min(1.0, abs(rotate(q, np.array([0, 0, 1.0]))[2]))))
        base = pm[:3] + rotate(q, np.array([0, 0, BASE_LINK_Z]))
        # Gazebo's own conversion (gz-math 7, LOCAL2 = the ENU world frame; SPHERICAL comes back in
        # radians). The older spherical_from_local_position() uses the deprecated LOCAL frame, which
        # is rotated 180 deg in gz-math 7: it is reported only to show why it must not be used.
        v2 = sc.position_transform(Vector3d(*base), SphericalCoordinates.LOCAL2, SphericalCoordinates.SPHERICAL)
        v_old = sc.spherical_from_local_position(Vector3d(*base))
        lat_e, lon_e, alt_e = frame.to_geodetic(*base)
        truth = (math.degrees(v2.x()), math.degrees(v2.y()), v2.z())
        r['truth'] = {'x': round(base[0], 3), 'y': round(base[1], 3), 'z': round(base[2], 3),
                      'lat': truth[0], 'lon': truth[1], 'alt': round(truth[2], 3), 'tilt_deg': round(tilt, 2)}

        def enu_err(lat, lon, alt):
            x, y, z = frame.to_local(lat, lon, alt)
            return float(math.hypot(x - base[0], y - base[1])), float(z - base[2])

        r['check_conversions_m'] = {
            'gzmath_local2_vs_ecef_h': round(enu_err(*truth)[0], 4),
            'gzmath_local2_vs_ecef_v': round(float(alt_e) - truth[2], 4),
            'deprecated_local_api_error_h': round(enu_err(v_old.x(), v_old.y(), v_old.z())[0], 1)}
        nav = N.mean(axis=0)
        r['navsat'] = {'lat': nav[0], 'lon': nav[1], 'alt': round(nav[2], 3)}
        r['navsat_err_m'] = [round(e, 3) for e in enu_err(*nav)]
        g = G.mean(axis=0)
        r['px4'] = {'lat': g[0], 'lon': g[1], 'alt': round(g[2], 3), 'eph': round(g[3], 2), 'epv': round(g[4], 2)}
        r['px4_err_m'] = [round(e, 3) for e in enu_err(g[0], g[1], g[2])]
        h, vv = zip(*[enu_err(*row[:3]) for row in G])
        r['px4_err_max_m'] = [round(max(h), 3), round(max(abs(x) for x in vv), 3)]
        s = S.mean(axis=0)
        r['gps'] = {'lat': s[0], 'lon': s[1], 'alt': round(s[2], 3)}
        r['gps_err_m'] = [round(e, 3) for e in enu_err(*s)]
        # terrain: Gazebo contact height vs DEM at the same place
        ground = pm[2] - rest
        e, n = frame.local_to_lv95(np.array(base[0]), np.array(base[1]))
        H = float(dem.sample(np.asarray(e), np.asarray(n)))
        lon_d, lat_d = wl.lv95_to_wgs(float(e), float(n))
        dem_z = float(frame.to_local(lat_d, lon_d, H)[2])
        fx, fy = (base[0] + half) / cell, (base[1] + half) / cell
        i, j = int(fx), int(fy); u, w = fx - i, fy - j
        z00, z10, z01, z11 = tz[j, i], tz[j, i + 1], tz[j + 1, i], tz[j + 1, i + 1]
        mesh = (z00 + u * (z10 - z00) + w * (z11 - z10)) if u >= w else (z00 + w * (z01 - z00) + u * (z11 - z01))
        r['terrain'] = {'lv95': [round(float(e), 2), round(float(n), 2)], 'dem_m_asl': round(H, 3),
                        'dem_z': round(dem_z, 3), 'mesh_z': round(float(mesh), 3), 'gz_ground_z': round(float(ground), 3),
                        'err_gz_vs_dem_m': round(float(ground) - dem_z, 3),
                        'err_mesh_vs_dem_m': round(float(mesh) - dem_z, 3)}
        out.append(r)
    print('SURVEY_CHECK ' + json.dumps({'world': world['name'], 'detail': world['detail'],
                                        'rest_offset_m': rest, 'points': out}))
    node.destroy_node()
    rclpy.shutdown()
    return 0


if __name__ == '__main__':
    sys.exit(main())
