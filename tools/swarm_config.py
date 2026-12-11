#!/usr/bin/env python3
"""Turn config/swarm.yaml + config/sensors.yaml into per-drone Gazebo models and launch settings.

Writes:
  worlds/generated/models/drone_<k>/model.{sdf,config}  one model per drone, with its own topics
  worlds/generated/swarm.env                           shell variables for tools/swarm.sh
  worlds/generated/swarm.json                          the same, for tools and the dashboard

Every drone is PX4's stock x500 included unchanged (physics untouched) plus the sensors its role
and the sensor mode give it.

  tools/swarm_config.py [--drones N] [--mode lite|full] [--mappers all|N] [--world W]
                        [--spawn launch|survey] [--variation FILE.json] [--pad-spacing M]

World: a name with worlds/<name>.yaml is our own world (built by tools/build_world.py, detail
level = sensor mode); anything else is a PX4 world under Tools/simulation/gz/worlds (flat grid).
--spawn survey puts drone k on survey point k of the world (GPS/terrain checks).
--variation (Phase 7 domain randomization, written by tools/scenario_gen.py):
  {"drones": {"1": {"payload_kg": 0.25, "camera_noise_x": 1.3, "lidar_noise_x": 0.8}, ...}}
  payload_kg adds a payload link (point mass at the centre, fixed joint) to the stock x500, whose
  own physics stays untouched; *_noise_x scale the sensor noise of config/sensors.yaml.
"""
import argparse
import json
import math
import os
import shlex
import sys

import yaml

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN = os.path.join(REPO, 'worlds', 'generated')


def camera_sdf_stddev(pixel_stddev):
    """SDF <stddev> that gives the wanted per-pixel stddev (0..1) with Gazebo Harmonic's ogre2.

    gz-rendering 8's gaussian_noise_fs.glsl adds n = sign(z) * |z|^2.1 with z ~ N(0, s), not z.
    For that, stddev(n) = s^2.1 * sqrt(E|Z|^4.2), Z standard normal,
    E|Z|^p = 2^(p/2) * Gamma((p+1)/2) / sqrt(pi)  ->  stddev(n) = 1.860 * s^2.1.
    Measured on this machine: s = 0.05 gave 0.0035 (0.89 of 255), predicted 0.0035.
    """
    p = 4.2
    k = math.sqrt(2 ** (p / 2) * math.gamma((p + 1) / 2) / math.sqrt(math.pi))
    return round((pixel_stddev / k) ** (1 / 2.1), 5)


def pose_str(m):
    r, p, y = [round(math.radians(v), 6) for v in m['rpy_deg']]
    return ' '.join(str(v) for v in (*m['xyz'], r, p, y))


def camera_sdf(k, c, mount):
    return f"""
    <link name="camera_link">
      <pose relative_to="base_link">{pose_str(mount)}</pose>
      <inertial><mass>0.001</mass><inertia><ixx>1e-6</ixx><iyy>1e-6</iyy><izz>1e-6</izz><ixy>0</ixy><ixz>0</ixz><iyz>0</iyz></inertia></inertial>
      <sensor name="rgb_camera" type="camera">
        <gz_frame_id>drone_{k}/camera_link</gz_frame_id>
        <topic>/drone_{k}/camera/image</topic>
        <update_rate>{c['rate_hz']}</update_rate>
        <always_on>1</always_on>
        <visualize>false</visualize>
        <camera>
          <horizontal_fov>{c['hfov_rad']}</horizontal_fov>
          <image><width>{c['width']}</width><height>{c['height']}</height><format>R8G8B8</format></image>
          <clip><near>0.1</near><far>500</far></clip>
          <!-- pixel stddev {c['noise_stddev']} of full scale; see camera_sdf_stddev() -->
          <noise><type>gaussian</type><mean>0.0</mean><stddev>{camera_sdf_stddev(c['noise_stddev'])}</stddev></noise>
        </camera>
      </sensor>
    </link>
    <joint name="camera_joint" type="fixed"><parent>base_link</parent><child>camera_link</child></joint>"""


def lidar_sdf(k, l, mount):
    vmin, vmax = [round(v * 3.141592653589793 / 180.0, 6) for v in l['vfov_deg']]
    return f"""
    <link name="lidar_link">
      <pose relative_to="base_link">{pose_str(mount)}</pose>
      <inertial><mass>0.001</mass><inertia><ixx>1e-6</ixx><iyy>1e-6</iyy><izz>1e-6</izz><ixy>0</ixy><ixz>0</ixz><iyz>0</iyz></inertia></inertial>
      <sensor name="lidar_3d" type="gpu_lidar">
        <gz_frame_id>drone_{k}/lidar_link</gz_frame_id>
        <topic>/drone_{k}/lidar</topic>
        <update_rate>{l['rate_hz']}</update_rate>
        <always_on>1</always_on>
        <visualize>false</visualize>
        <lidar>
          <scan>
            <horizontal><samples>{l['horizontal_samples']}</samples><resolution>1</resolution><min_angle>-3.14159</min_angle><max_angle>3.14159</max_angle></horizontal>
            <vertical><samples>{l['channels']}</samples><resolution>1</resolution><min_angle>{vmin}</min_angle><max_angle>{vmax}</max_angle></vertical>
          </scan>
          <range><min>{l['range_m'][0]}</min><max>{l['range_m'][1]}</max><resolution>0.01</resolution></range>
          <noise><type>gaussian</type><mean>0.0</mean><stddev>{l['noise_stddev_m']}</stddev></noise>
        </lidar>
      </sensor>
    </link>
    <joint name="lidar_joint" type="fixed"><parent>base_link</parent><child>lidar_link</child></joint>"""


def payload_sdf(kg):
    # small box at the centre of the frame, so the mass changes and the balance does not
    i = round(kg * (0.1 ** 2 + 0.1 ** 2) / 12, 8)
    return f"""
    <link name="payload_link">
      <pose relative_to="base_link">0 0 -0.05 0 0 0</pose>
      <inertial><mass>{kg}</mass><inertia><ixx>{i}</ixx><iyy>{i}</iyy><izz>{i}</izz><ixy>0</ixy><ixz>0</ixz><iyz>0</iyz></inertia></inertial>
    </link>
    <joint name="payload_joint" type="fixed"><parent>base_link</parent><child>payload_link</child></joint>"""


def launch_grid(world_info, spacing, cols, n):
    """the world's launch grid re-spaced around the same centre, 0.3 m above the terrain mesh
    (same rule as tools/build_world.py); D-045"""
    import numpy as np
    w0 = float(yaml.safe_load(open(os.path.join(REPO, "worlds", world_info["name"] + ".yaml")))["launch_site"]["spacing_m"])
    l0 = world_info['launch'][0]
    cx, cy = l0[0] + w0, l0[1] + w0                    # build_world: x = cx + r*s - s, y = cy + c*s - s
    tz = np.load(os.path.join(os.path.dirname(world_info['sdf']), 'terrain_z.npy'))
    cell, m = world_info['terrain_grid']['cell_m'], world_info['terrain_grid']['n']
    half = (m - 1) * cell / 2

    def height(x, y):                                 # the mesh's two triangles per cell
        fx = min(max((x + half) / cell, 0), m - 1 - 1e-9); fy = min(max((y + half) / cell, 0), m - 1 - 1e-9)
        i, j = int(fx), int(fy); u, v = fx - i, fy - j
        z00, z10, z01, z11 = tz[j, i], tz[j, i + 1], tz[j + 1, i], tz[j + 1, i + 1]
        return float(z00 + u * (z10 - z00) + v * (z11 - z10) if u >= v else z00 + v * (z01 - z00) + u * (z11 - z01))
    out = []
    for k in range(n):
        r, c = divmod(k, cols)
        x, y = cx + r * spacing - spacing, cy + c * spacing - spacing
        out.append([round(x, 3), round(y, 3), round(height(x, y) + 0.3, 3)])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--drones', type=int)
    ap.add_argument('--mode', choices=['lite', 'full'])
    ap.add_argument('--mappers')
    ap.add_argument('--world')
    ap.add_argument('--spawn', choices=['launch', 'survey'], default='launch')
    ap.add_argument('--mount', help='payload mount set from config/sensors.yaml mounts (default: default)')
    ap.add_argument('--variation', help='per-drone payload mass and sensor noise scale (JSON)')
    ap.add_argument('--pad-spacing', type=float, help="launch grid spacing in m on our worlds "
                    "(default: the world's launch_site spacing_m; D-045)")
    a = ap.parse_args()

    swarm = yaml.safe_load(open(os.path.join(REPO, 'config', 'swarm.yaml')))
    sensors = yaml.safe_load(open(os.path.join(REPO, 'config', 'sensors.yaml')))
    n = a.drones if a.drones is not None else int(swarm['drones'])
    mode = a.mode or swarm['sensor_mode']
    mappers = a.mappers if a.mappers is not None else swarm.get('mappers', 'all')
    mappers = n if str(mappers) == 'all' else min(int(mappers), n)
    if not 1 <= n <= 10:
        sys.exit('drones must be 1..10 (PX4 MAVLink ports are unique only up to 10 instances)')
    cfg = sensors['modes'][mode]
    mount_name = a.mount or swarm.get('mount', 'default')
    if mount_name not in sensors['mounts']:
        sys.exit(f'unknown mount {mount_name!r} (config/sensors.yaml mounts)')
    world = a.world or swarm['world']
    world_info = None
    if os.path.exists(os.path.join(REPO, 'worlds', f'{world}.yaml')):
        wj = os.path.join(GEN, world, mode, 'world.json')
        if not os.path.exists(wj):
            sys.exit(f'world {world} ({mode}) not built: run tools/build_world.py {world}')
        world_info = json.load(open(wj))
        world_sdf = world_info['sdf']
    else:
        world_sdf = ''                       # PX4 world: swarm.sh finds it in PX4_GZ_WORLDS
    if a.spawn == 'survey':
        if not world_info:
            sys.exit('--spawn survey needs one of our worlds (worlds/<name>.yaml)')
        if n > len(world_info['survey_points']):
            sys.exit(f"--spawn survey: at most {len(world_info['survey_points'])} drones")
    sp = float(swarm['layout']['spacing_m'])
    cols = int(swarm['layout']['columns'])

    var = json.load(open(a.variation))['drones'] if a.variation else {}
    pads = world_info.get('launch') if world_info else None
    if pads and a.pad_spacing and a.spawn == 'launch':
        pads = launch_grid(world_info, a.pad_spacing, cols, n)
    drones = []
    for k in range(1, n + 1):
        v = var.get(str(k), {})
        role = 'mapper' if k <= mappers else 'scout'
        r, c = divmod(k - 1, cols)
        x, y, z = round(r * sp, 2), round(c * sp, 2), 0.0
        if world_info:
            x, y, z = (world_info['survey_points'][k - 1]['spawn'] if a.spawn == 'survey'
                       else pads[k - 1])
        name = f'drone_{k}'
        d = os.path.join(GEN, 'models', name)
        os.makedirs(d, exist_ok=True)
        # Phase 4 wind / thrust plugin, only when the environment runs (swarm.sh --env sets SWARM_EFFECTS=1)
        effects = (f'    <plugin filename="SwarmEffects" name="swarmsim::SwarmEffects"><seed>{k}</seed></plugin>\n'
                   if os.environ.get('SWARM_EFFECTS') == '1' else '')
        # scouts keep the forward camera; the mount set applies to mappers
        mnt = sensors['mounts'][mount_name if role == 'mapper' else 'default']
        cam = dict(cfg['camera'], noise_stddev=round(cfg['camera']['noise_stddev'] * v.get('camera_noise_x', 1.0), 6))
        lid = dict(cfg['lidar'], noise_stddev_m=round(cfg['lidar']['noise_stddev_m'] * v.get('lidar_noise_x', 1.0), 6))
        body = ''.join(camera_sdf(k, cam, mnt['camera']) if s == 'camera' else lidar_sdf(k, lid, mnt['lidar'])
                       for s in sensors['roles'][role])
        if v.get('payload_kg'):
            body += payload_sdf(float(v['payload_kg']))
        open(os.path.join(d, 'model.sdf'), 'w').write(
            f"""<?xml version="1.0"?>
<!-- generated by tools/swarm_config.py from config/swarm.yaml + config/sensors.yaml; do not edit -->
<sdf version="1.9">
  <model name="{name}">
    <include merge="true"><uri>model://x500</uri></include>{body}
{effects}  </model>
</sdf>
""")
        open(os.path.join(d, 'model.config'), 'w').write(
            f'<?xml version="1.0"?><model><name>{name}</name><version>1.0</version>'
            f'<sdf version="1.9">model.sdf</sdf><description>generated, {role}, {mode}</description></model>\n')
        topics = {'camera': f'/drone_{k}/camera/image'}
        if role == 'mapper':
            topics['lidar'] = f'/drone_{k}/lidar/points'
        drones.append({'id': k, 'name': name, 'instance': k - 1, 'sys_id': k, 'role': role,
                       'pose': [x, y, z], 'topics': topics, 'mount': mnt, 'variation': v})

    bridge = ['/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock']
    for dr in drones:
        bridge.append(f"{dr['topics']['camera']}@sensor_msgs/msg/Image[gz.msgs.Image")
        if 'lidar' in dr['topics']:
            bridge.append(f"{dr['topics']['lidar']}@sensor_msgs/msg/PointCloud2[gz.msgs.PointCloudPacked")

    out = {'drones': drones, 'mode': mode, 'world': world, 'world_sdf': world_sdf,
           'spawn': a.spawn, 'sensors': cfg, 'mount': mount_name, 'bridge_args': bridge}
    if world_info:
        out['anchor'] = world_info['anchor']
        out['survey_points'] = world_info['survey_points'] if a.spawn == 'survey' else []
    json.dump(out, open(os.path.join(GEN, 'swarm.json'), 'w'), indent=1)
    with open(os.path.join(GEN, 'swarm.env'), 'w') as f:
        f.write(f'SWARM_N={n}\nSWARM_MODE={mode}\nSWARM_MAPPERS={mappers}\n')
        f.write(f"SWARM_WORLD={shlex.quote(world)}\nSWARM_WORLD_SDF={shlex.quote(world_sdf)}\n")
        f.write('SWARM_POSES=(' + ' '.join(shlex.quote(','.join(map(str, d['pose']))) for d in drones) + ')\n')
        f.write('SWARM_BRIDGE_ARGS=(' + ' '.join(shlex.quote(b) for b in bridge) + ')\n')
    print(f'swarm: {n} drones, mode {mode}, mappers {mappers}, scouts {n - mappers}, world {world}'
          f' ({a.spawn})')


if __name__ == '__main__':
    main()
