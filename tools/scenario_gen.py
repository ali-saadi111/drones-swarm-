#!/usr/bin/env python3
"""Resolve a scenario file into the exact inputs of one run (Phase 7).

    tools/scenario_gen.py SCENARIO.yaml OUT_DIR [--seed S] [--index I]

A scenario file (scenarios/*.yaml, documented in scenarios/README.md) names the world, drone
count, start positions, mission, weather, scripted failures, radio, GNSS model, timeout and a
random seed; an optional `randomize:` block gives ranges for domain randomization (area, height,
wind, failures, payload mass, sensor noise, battery capacity, GNSS noise, radio latency and loss).

Everything random is drawn from one generator, random.Random(seed * 1000 + index), and written
with sorted keys and fixed rounding, so the same scenario, seed and index give byte-identical
inputs on any machine. --seed overrides the file's seed; --index (default 0) picks the run of a
batch. Written to OUT_DIR:
  launch.json     world, drones, spawn, mount, Gazebo seed, timeout (read by tools/launch.sh)
  mission.yaml    the mission with the drawn / overridden area and height
  scenario.yaml   timed /swarm/inject calls for the scenario node (radio, GNSS, wind, failures)
  variation.json  per-drone payload mass, sensor noise scale, battery capacity (tools/swarm.sh)
  run.json        every drawn value, for reports
"""
import argparse
import json
import os
import random

import yaml

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# failure kinds -> the /swarm/inject action (docs/FAILURES.md); restore action where it has one
FAILURES = {
    'motor_off': ('motor_off via=gz motor=1', None),        # rotor stops, PX4 not told: the drone falls
    'battery_low': ('battery soc=0.2', None),               # below the mission's rtl_soc: flies home
    'battery_critical': ('battery soc=0.1', None),          # below critical: PX4's own failsafe lands it
    'gps_loss': ('gps_loss', 'gps_restore'),
    'comms_down': ('comms_down', 'comms_up'),
}


def r(x, n=1):
    return round(float(x), n)


def uni(rnd, span, n=1):
    return r(rnd.uniform(*span), n) if isinstance(span, (list, tuple)) else span


def resolve(sc, seed, index):
    rnd = random.Random(seed * 1000 + index)
    R = sc.get('randomize') or {}
    n = int(sc.get('drones', 6))
    with open(os.path.join(REPO, sc['mission'])) as f:
        mission = yaml.safe_load(f)
    mission.update({k: v for k, v in (sc.get('mission_overrides') or {}).items() if k != 'area'})
    mission['area'] = dict(mission['area'], **(sc.get('mission_overrides') or {}).get('area', {}))

    # ---- area and height
    if 'area' in R:
        a = R['area']
        c0 = mission['area']['center']
        j = float(a.get('center_jitter_m', 0))
        mission['area'].update(size=[uni(rnd, a['size_m'][0]), uni(rnd, a['size_m'][1])],
                               heading_deg=float(rnd.choice(a['heading_deg'])),
                               center=[r(c0[0] + rnd.uniform(-j, j)), r(c0[1] + rnd.uniform(-j, j))])
    if 'altitude_m' in R:
        mission['altitude_m'] = uni(rnd, R['altitude_m'])

    # ---- wind: fixed list from the file, or drawn
    winds = [dict({'at': 0.0, 'dir': 270.0, 'turb': 'none', 'gust_rate': 0.0, 'gust_amp': 0.0}, **w)
             for w in sc.get('wind', [])]
    if 'wind' in R:
        W = R['wind']

        def draw():
            w = {'speed': uni(rnd, W['speed_ms']), 'dir': uni(rnd, W['dir_deg']), 'turb': rnd.choice(W['turb']),
                 'gust_rate': 0.0, 'gust_amp': 0.0}
            if rnd.random() < W.get('gust_prob', 0):
                w['gust_rate'], w['gust_amp'] = uni(rnd, W['gust_rate_per_min']), uni(rnd, W['gust_amp_ms'])
            return w
        winds = [dict(at=0.0, **draw())]
        if rnd.random() < W.get('change_prob', 0):
            winds.append(dict(at=uni(rnd, W.get('change_at_s', [60, 240])), **draw()))

    # ---- failures: fixed list from the file, or drawn (each on a different drone)
    failures = [dict(f) for f in sc.get('failures', [])]
    if 'failures' in R:
        F = R['failures']
        kinds = sorted(F['kinds'])
        for k in rnd.sample(range(1, n + 1), rnd.randint(*F['count'])):
            f = {'drone': k, 'kind': rnd.choice(kinds), 'at': uni(rnd, F['window_s'])}
            failures.append(f)
    for f in failures:
        if FAILURES[f['kind']][1] and 'restore_at' not in f:
            f['restore_at'] = r(f['at'] + (uni(rnd, R['failures']['restore_s']) if 'failures' in R else 30.0))
    failures.sort(key=lambda f: (f['at'], f['drone']))

    # ---- per-drone variation: payload mass, sensor noise, battery capacity, GNSS noise
    V = R.get('vehicle', {})
    var = {}
    for k in range(1, n + 1):
        v = {}
        if 'payload_kg' in V:
            v['payload_kg'] = uni(rnd, V['payload_kg'], 3)
        if 'camera_noise_x' in V:
            v['camera_noise_x'] = uni(rnd, V['camera_noise_x'], 2)
        if 'lidar_noise_x' in V:
            v['lidar_noise_x'] = uni(rnd, V['lidar_noise_x'], 2)
        if 'battery_capacity_x' in V:
            v['capacity_x'] = uni(rnd, V['battery_capacity_x'], 3)
        if v:
            var[str(k)] = v
    gnss = dict(sc.get('gnss') or {})
    if 'gnss_hstd_m' in R:
        gnss = {'hstd': uni(rnd, R['gnss_hstd_m'], 2)}
        gnss['vstd'] = r(gnss['hstd'] * 1.8, 2)
        gnss['tau'] = 60.0

    # ---- radio
    comms = dict(sc.get('comms') or {})
    if 'comms' in R:
        C = R['comms']
        comms.update({'latency_ms': uni(rnd, C['latency_ms']), 'loss': uni(rnd, C['loss'], 3)})

    seeds = {'gazebo': rnd.randrange(1, 2**31), 'wind': rnd.randrange(1, 2**31),
             'comms': rnd.randrange(1, 2**31)}
    run = {'scenario': sc['name'], 'seed': seed, 'index': index, 'drones': n, 'world': sc.get('world', 'langnau'),
           'area': {k: mission['area'][k] for k in ('center', 'size', 'heading_deg')}, 'altitude_m': mission['altitude_m'],
           'wind': winds, 'failures': failures, 'variation': var, 'gnss': gnss, 'comms': comms, 'seeds': seeds}
    return run, mission


def write(path, seed=None, index=0, out='.'):
    sc = yaml.safe_load(open(path))
    seed = int(sc.get('seed', 1) if seed is None else seed)
    run, mission = resolve(sc, seed, index)
    os.makedirs(out, exist_ok=True)
    mission['name'] = f"{sc['name']}_s{seed}_r{index:02d}"
    ev = [f"0s -> world: comms seed={run['seeds']['comms']}" +
          ''.join(f' {k}={v:g}' for k, v in sorted(run['comms'].items()))]
    if run['gnss']:
        ev.append('0s -> all: gps_noise ' + ' '.join(f'{k}={v:g}' for k, v in sorted(run['gnss'].items())))
    for w in run['wind']:
        ev.append(f"{w['at']:g}s -> world: wind speed={w['speed']:g} dir={w['dir']:g} turb={w['turb']} "
                  f"gust_rate={w['gust_rate']:g} gust_amp={w['gust_amp']:g} seed={run['seeds']['wind']}")
    for f in run['failures']:
        act, restore = FAILURES[f['kind']]
        ev.append(f"{f['at']:g}s -> drone_{f['drone']}: {act}")
        if restore:
            ev.append(f"{f['restore_at']:g}s -> drone_{f['drone']}: {restore}")
    ev += list(sc.get('events', []))
    ev.sort(key=lambda e: float(e.split('->', 1)[0].strip().rstrip('s')))
    scen = {'name': mission['name'], 'start': sc.get('start', 'airborne'), 'flight': {'altitude_m': 5}, 'events': ev}
    launch = {'scenario': os.path.relpath(os.path.abspath(path), REPO), 'seed': seed, 'index': index,
              'world': run['world'], 'drones': run['drones'], 'spawn': sc.get('spawn', 'launch'),
              'mount': sc.get('mount', 'survey'), 'gazebo_seed': run['seeds']['gazebo'],
              'pad_spacing_m': float(sc.get('pad_spacing_m', mission.get('separation_m', 8.0))),
              'timeout_s': int(sc.get('timeout_s', 1500)), 'pass': sc.get('pass', {'coverage_min': 0.9, 'separation_min_m': 1.0})}
    hdr = f"# generated by tools/scenario_gen.py {launch['scenario']} seed {seed} index {index}; do not edit\n"
    files = {'mission.yaml': hdr + yaml.safe_dump(mission, sort_keys=True, default_flow_style=None, width=120),
             'scenario.yaml': hdr + yaml.safe_dump(scen, sort_keys=True, default_flow_style=False, width=200),
             'variation.json': json.dumps({'drones': run['variation']}, indent=1, sort_keys=True) + '\n',
             'launch.json': json.dumps(launch, indent=1, sort_keys=True) + '\n',
             'run.json': json.dumps(run, indent=1, sort_keys=True) + '\n'}
    for name, text in files.items():
        with open(os.path.join(out, name), 'w') as f:
            f.write(text)
    return run


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('scenario')
    ap.add_argument('out')
    ap.add_argument('--seed', type=int)
    ap.add_argument('--index', type=int, default=0)
    a = ap.parse_args()
    print('RUN ' + json.dumps(write(a.scenario, a.seed, a.index, a.out), sort_keys=True))
