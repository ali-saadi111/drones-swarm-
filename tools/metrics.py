#!/usr/bin/env python3
"""Metrics of one mission run (Phase 7), from the files the run left in its log directory.

    tools/metrics.py RUN_DIR [--spec scenarios/NAME.yaml]   -> RUN_DIR/metrics.json, prints METRICS {json}

Inputs read: inputs/run.json + inputs/mission.yaml (or the mission named in run.log), agent_k.log
(AGENT events), flight_drone_k.csv (Gazebo truth + PX4 state + battery), gcs_final.json (coverage),
scenario_events.jsonl (what was injected and when), isolation.log, load.jsonl (RTF, CPU), run.log.

Times are simulation seconds. 'airborne t0' is when the scenario started (every drone up).
Per run (the brief's list, section 9):
  mission completion   final agent states, lanes done / total, timed out or not
  coverage             share of the area inside a photo footprint (ground station, 1 m cells)
  map quality          tools/map_quality.py: map.bt against the world's meshes (formula there)
  flight time          per drone, seconds armed and not landed (PX4), and the mission time
  energy used          per drone, Wh from the battery model's voltage x current, and SoC used
  separation           closest pair (truth); near-misses = episodes of a pair closer than the
                       mission's separation_m (both airborne); collisions = closer than 1 m
  time to recover      per injected failure: the failed drone's own reaction (first change into
                       return, landing, failed or hold within 30 s), the swarm's re-allocation of its lanes, and
                       recover_s = the later of the two that happened
Pass rules (from the scenario's pass: block, or the spec's): the mission ended by itself (no timeout), coverage at
least coverage_min, no pair of drones closer than separation_min_m (truth), every drone without
an injected failure landed, the isolation check passed.
"""
import csv
import glob
import itertools
import json
import math
import os
import re
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from phase5_report import agents, separation, truth  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TERMINAL = ('landed', 'failed')
REACT_S = 30.0      # a state change later than this after a failure is the drone's normal plan, not a reaction


def jl(path, prefix=''):
    if not os.path.exists(path):
        return []
    out = []
    for line in open(path, errors='ignore'):
        if prefix and not line.startswith(prefix):
            continue
        try:
            out.append(json.loads(line[len(prefix):]))
        except ValueError:
            pass
    return out


def battery(d):
    """state of charge at the first and last row of each drone's flight log (battery model)"""
    out = {}
    for f in sorted(glob.glob(os.path.join(d, 'flight_drone_*.csv'))):
        k = int(f.rsplit('_', 1)[1].split('.')[0])
        soc = []
        for r in csv.DictReader(open(f)):
            try:
                soc.append(float(r['bat_soc']))
            except (ValueError, KeyError, TypeError):
                pass
        if soc:
            out[k] = {'start': round(soc[0], 3), 'end': round(soc[-1], 3), 'used': round(soc[0] - soc[-1], 3)}
    return out


def flight_energy(d):
    """per drone: seconds armed and airborne (PX4 landed flag), Wh drawn (battery model V x A)"""
    out = {}
    for f in sorted(glob.glob(os.path.join(d, 'flight_drone_*.csv'))):
        k = int(f.rsplit('_', 1)[1].split('.')[0])
        air = wh = 0.0
        last = None
        for r in csv.DictReader(open(f)):
            try:
                t = float(r['t'])
            except (ValueError, KeyError):
                continue
            if last is not None:
                dt = t - last[0]
                if 0 < dt < 2:
                    if last[1]:
                        air += dt
                    if last[2] is not None:
                        wh += last[2] * dt / 3600.0
            try:
                p = float(r['bat_v']) * float(r['bat_a'])
            except (ValueError, KeyError, TypeError):
                p = None
            # PX4's land detector; 'armed' is empty in some flight logs (vehicle_status not yet
            # received by flight_log), so it only counts when present
            air_now = r.get('landed') not in ('1', 'True') and r.get('armed') not in ('0', 'False')
            last = (t, air_now, p)
        out[k] = {'airborne_s': round(air, 1), 'energy_wh': round(wh, 2)}
    return out


def near_misses(tr, thr, airborne_m=3.0):
    """episodes of a pair closer than thr (truth, both more than airborne_m above their start)"""
    base = {k: v[0][3] for k, v in tr.items() if v}
    idx = {k: {round(r[0], 1): r for r in v} for k, v in tr.items()}
    eps = []
    for a, b in itertools.combinations(sorted(tr), 2):
        inside, start, low = False, None, 1e9
        for t in sorted(set(idx[a]) & set(idx[b])):
            ra, rb = idx[a][t], idx[b][t]
            close = ra[3] - base[a] >= airborne_m and rb[3] - base[b] >= airborne_m and math.dist(ra[1:4], rb[1:4]) < thr
            if close:
                low = min(low, math.dist(ra[1:4], rb[1:4]))
                if not inside:
                    inside, start = True, t
            elif inside and t - start > 0:
                eps.append({'pair': [a, b], 't': start, 'dur_s': round(t - start, 1), 'min_m': round(low, 2)})
                inside, low = False, 1e9
        if inside:
            eps.append({'pair': [a, b], 't': start, 'dur_s': None, 'min_m': round(low, 2)})
    return eps


def mission_of(d):
    p = os.path.join(d, 'inputs', 'mission.yaml')
    if not os.path.exists(p):
        m = re.search(r'phase5_mission\.sh (\S+\.yaml)', open(os.path.join(d, 'run.log'), errors='ignore').read())
        p = m and (m.group(1) if os.path.isabs(m.group(1)) else os.path.join(REPO, m.group(1)))
    return yaml.safe_load(open(p)) if p and os.path.exists(p) else {}


def metrics(d, spec=None):
    lj = os.path.join(d, 'inputs', 'launch.json')
    rules = (spec or {}).get('pass') or (json.load(open(lj)).get('pass') if os.path.exists(lj) else None) \
        or {'coverage_min': 0.9, 'separation_min_m': 1.0}
    ev = agents(d)
    mission = mission_of(d)
    runlog = open(os.path.join(d, 'run.log'), errors='ignore').read() if os.path.exists(os.path.join(d, 'run.log')) else ''
    timed_out = 'timeout after' in runlog
    final, t_first, t_last = {}, None, None
    for k, e in ev.items():
        st = [x for x in e if x['ev'].startswith('state ')]
        final[k] = st[-1]['ev'].split('-> ')[1] if st else 'none'
        for x in st:
            if x['ev'].endswith('-> climb'):
                t_first = x['t'] if t_first is None else min(t_first, x['t'])
            if x['ev'].split('-> ')[1] in TERMINAL:
                t_last = x['t'] if t_last is None else max(t_last, x['t'])
    plan = next((x for e in ev.values() for x in e if x['ev'] == 'plan'), None)
    lanes_total = len({l for v in (plan or {}).get('partition', {}).values() for l in v}) if plan else None
    done = sorted({x['lane'] for e in ev.values() for x in e if x['ev'] == 'lane done'})
    taken = [(x['k'], x['lane'], x['t']) for e in ev.values() for x in e if x['ev'] == 'lane allocated to me']
    # a drone given up on while it still had lanes: its lanes go to the others
    lost = sorted({(x['k'], x['lost'], x['t']) for e in ev.values() for x in e if x['ev'] == 'drone lost: lanes re-allocated'})

    scen = jl(os.path.join(d, 'scenario_events.jsonl'))
    start = next((x['t_sim'] for x in scen if x.get('kind') == 'start'), None)
    injected = [x for x in scen if x.get('target', '').startswith('drone_') and 'action' in x]
    failed_drones = sorted({int(x['target'].split('_')[1]) for x in injected
                            if x['action'] in ('motor_off', 'battery', 'gps_loss', 'comms_down')})
    # first re-allocation (any drone taking over a lane, or noting a lost drone) after each failure
    responses = []
    for x in injected:
        if x['action'] in ('gps_restore', 'comms_up'):
            continue
        k = int(x['target'].split('_')[1])
        t = x.get('t_abs', x.get('t_sim'))     # absolute sim time, like the agents' t
        after = [l[2] for l in lost if l[1] == k and t is not None and l[2] >= t]
        # the failed drone's own reaction: its first change after t into return / landing / failed / hold
        own = [y['t'] for y in ev.get(k, []) if y['ev'].startswith('state ') and t is not None and t <= y['t'] <= t + REACT_S
               and y['ev'].split('-> ')[1] in ('return', 'rtl', 'landing', 'landed', 'failed', 'hold')]
        took = [y['t'] for e in ev.values() for y in e if y['ev'] == 'lane allocated to me' and t is not None and y['t'] >= t]
        noticed = round(min(after) - t, 1) if after else None
        reacted = round(min(own) - t, 1) if own else None
        parts = [v for v in (noticed, reacted) if v is not None]
        responses.append({'drone': k, 'action': x['action'], 'args': x.get('args', ''), 'ok': x.get('ok'), 't': t,
                          'noticed_after_s': noticed, 'drone_reacted_after_s': reacted,
                          'lanes_taken_after_s': round(min(took) - t, 1) if took else None,
                          'recover_s': max(parts) if parts else None})

    gcs = json.load(open(os.path.join(d, 'gcs_final.json'))) if os.path.exists(os.path.join(d, 'gcs_final.json')) else {}
    cov = (gcs.get('coverage') or {}).get('covered')
    iso = next((json.loads(l[10:]) for l in open(os.path.join(d, 'isolation.log'), errors='ignore')
                if l.startswith('ISOLATION ')), None) if os.path.exists(os.path.join(d, 'isolation.log')) else None
    load = jl(os.path.join(d, 'load.jsonl'))
    rtf = [x['rtf'] for x in load if x.get('rtf')]
    tr = truth(d)
    sep = separation(tr)
    near = near_misses(tr, float(mission.get('separation_m') or 8.0))
    fe = flight_energy(d)
    try:
        from map_quality import score
        mapq = score(d) if os.path.exists(os.path.join(d, 'map.bt')) else None
    except Exception as e:  # noqa: BLE001  (a broken map must not hide the other metrics)
        mapq = {'error': repr(e)}
    survivors = {k: s for k, s in final.items() if k not in failed_drones}
    inputs = os.path.join(d, 'inputs', 'run.json')
    m = {
        'run_dir': os.path.realpath(d),
        'run': json.load(open(inputs)) if os.path.exists(inputs) else None,
        'mission': {'name': mission.get('name'), 'area': mission.get('area', {}).get('size'),
                    'heading_deg': mission.get('area', {}).get('heading_deg'), 'altitude_m': mission.get('altitude_m'),
                    'separation_m': mission.get('separation_m')},
        'timed_out': timed_out,
        'final_states': final,
        'mission_time_s': round(t_last - t_first, 1) if t_first is not None and t_last is not None else None,
        'airborne_t0': start,
        'lanes_total': lanes_total, 'lanes_done': len(done),
        'lanes_taken_over': len(taken),
        'reallocations': len(lost), 'drones_given_up': sorted({l[1] for l in lost}),
        'coverage': cov, 'photos': (gcs.get('coverage') or {}).get('photos'),
        'images_on_disk': len(glob.glob(os.path.join(d, 'images', 'drone_*', '*.jpg'))),
        'voxels': gcs.get('voxels'),
        'separation': sep,
        'near_misses': len(near), 'near_miss_list': near[:20],
        'collisions': sum(1 for e in near if e['min_m'] < rules['separation_min_m']),
        'flight': fe,
        'flight_time_s': round(sum(v['airborne_s'] for v in fe.values()), 1),
        'energy_wh': round(sum(v['energy_wh'] for v in fe.values()), 1),
        'map': mapq,
        'injected': responses, 'failed_drones': failed_drones,
        'battery': battery(d),
        'rtf_mean': round(sum(rtf) / len(rtf), 3) if rtf else None, 'rtf_min': round(min(rtf), 3) if rtf else None,
        'isolation_ok': bool(iso and iso.get('ok')),
    }
    m['pass'] = {
        'finished': not timed_out and bool(final) and all(s in TERMINAL for s in final.values()),
        'coverage': cov is not None and cov >= rules['coverage_min'],
        'no_collision': sep['min_m'] is not None and sep['min_m'] >= rules['separation_min_m'],
        'survivors_landed': bool(survivors) and all(s == 'landed' for s in survivors.values()),
        'isolation': m['isolation_ok'],
    }
    m['ok'] = all(m['pass'].values())
    return m


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    spec = None
    if '--spec' in sys.argv:
        spec = yaml.safe_load(open(sys.argv[sys.argv.index('--spec') + 1]))
    d = sys.argv[1]
    res = metrics(d, spec)
    json.dump(res, open(os.path.join(d, 'metrics.json'), 'w'), indent=1, default=str)
    print('METRICS ' + json.dumps(res, default=str), flush=True)
