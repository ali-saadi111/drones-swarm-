#!/usr/bin/env python3
"""What PX4 did after a full motor loss, from one run (flight_drone_1.csv + matrix_*.json):
detection (PX4 failsafe flag fd_motor_failure, nav_state change), descent rate, attitude and
vertical speed at touchdown (first ground contact / truth height back at take-off level).
  phase4_motor_report.py RUN_DIR [RUN_DIR ...]      prints MOTOR {json} per run
"""
import csv
import glob
import json
import math
import os
import sys

NAV = {14: 'Offboard', 4: 'Hold', 5: 'Return', 12: 'Descend', 13: 'Terminated', 18: 'Land'}


def f(v):
    try:
        return float(v)
    except ValueError:
        return math.nan


def one(run):
    m = next(c for c in json.load(open(glob.glob(os.path.join(run, 'matrix_*.json'))[0])) if c['case'].startswith('motor'))
    t0 = m['t_inject']
    rows = list(csv.DictReader(open(os.path.join(run, 'flight_drone_1.csv'))))
    R = [{k: f(v) for k, v in r.items()} for r in rows]
    z0 = min(r['tz'] for r in R if not math.isnan(r['tz']))          # take-off level (truth, ENU)
    pre = [r for r in R if t0 - 3 <= r['t'] < t0]
    post = [r for r in R if r['t'] >= t0]
    out = {'case': m['case'], 'run': os.path.realpath(run), 'height_at_loss_m': round(pre[-1]['tz'] - z0, 2)}
    det = next((r['t'] for r in post if r['fs_motor'] == 1), None)
    out['px4_motor_failure_flag_after_s'] = None if det is None else round(det - t0, 2)
    navs = []
    for r in post:
        n = int(r['nav_state']) if not math.isnan(r['nav_state']) else None
        if n is not None and (not navs or navs[-1][1] != NAV.get(n, n)):
            navs.append((round(r['t'] - t0, 2), NAV.get(n, n)))
    out['nav_state_sequence'] = navs
    fsf = next((r['t'] for r in post if r['failsafe'] == 1), None)
    out['px4_failsafe_after_s'] = None if fsf is None else round(fsf - t0, 2)
    # touchdown: truth height within 0.3 m of take-off level
    td = next((r for r in post if r['tz'] - z0 < 0.3), None)
    out['touchdown_after_s'] = None if td is None else round(td['t'] - t0, 2)
    seg = [r for r in post if td is None or r['t'] <= td['t']]
    vz = [(b['tz'] - a['tz']) / (b['t'] - a['t']) for a, b in zip(seg, seg[1:]) if b['t'] > a['t']]
    out['descent_rate_max_ms'] = round(-min(vz), 2) if vz else None
    out['descent_rate_mean_ms'] = round((seg[0]['tz'] - seg[-1]['tz']) / max(1e-3, seg[-1]['t'] - seg[0]['t']), 2) if seg else None
    tilt = [math.degrees(math.acos(max(-1, min(1, math.cos(math.radians(r['roll'])) * math.cos(math.radians(r['pitch']))))))
            for r in seg if not math.isnan(r['roll'])]
    out['tilt_max_before_touchdown_deg'] = round(max(tilt), 1) if tilt else None
    if td is not None:
        near = [r for r in R if td['t'] - 0.15 <= r['t'] <= td['t']]
        out['tilt_at_touchdown_deg'] = round(tilt[-1], 1) if tilt else None
        out['vz_at_touchdown_ms'] = round(-(near[-1]['tz'] - near[0]['tz']) / max(1e-3, near[-1]['t'] - near[0]['t']), 2) if len(near) > 1 else None
        yaw = [r['r'] for r in seg if not math.isnan(r['r'])]
        out['yaw_rate_max_degs'] = round(max(abs(y) for y in yaw), 0) if yaw else None
    out['disarmed_by_end'] = int(R[-1]['armed']) == 0 if not math.isnan(R[-1]['armed']) else None
    return out


for run in sys.argv[1:]:
    print('MOTOR ' + json.dumps(one(run)))
