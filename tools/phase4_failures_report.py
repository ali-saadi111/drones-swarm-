#!/usr/bin/env python3
"""docs/FAILURES.md table from the failure-matrix runs: stock PX4 next to patched PX4.
  phase4_failures_report.py --stock DIR [DIR..] --patched DIR [DIR..] > table.md
Each DIR is a logs/phase4/failures_<label>_<ts> folder (matrix.jsonl inside)."""
import argparse
import glob
import json
import os


def load(dirs):
    out = {}
    for d in dirs:
        for f in glob.glob(os.path.join(d, '*', 'matrix_*.json')) + glob.glob(os.path.join(d, 'matrix_*.json')):
            for r in json.load(open(f)):
                out[r['case']] = r
    return out


def seen(r):
    """short description of what was observed"""
    if r is None:
        return 'not run'
    e, c = r['evidence'], r['case']
    if r['effect'] is None:
        return 'not judged here (battery model: see FAILURES.md "Battery")'
    bits = []
    if c.startswith('gps'):
        bits.append(f"GPS {e['gps_hz'][0]:.0f}->{e['gps_hz'][1]:.0f} Hz")
        if e.get('gps_offset_m_max', 0) > 1:
            bits.append(f"jump {e['gps_offset_m_max']:.0f} m")
        if e.get('gps_repeat_frac', [0, 0])[1] > 0.5:
            bits.append('fix frozen')
    if c.startswith(('gyro', 'accel')):
        bits.append(f"IMU {e['imu_hz'][0]:.0f}->{e['imu_hz'][1]:.0f} Hz")
    if c.startswith(('camera',)):
        bits.append(f"camera {e['cam_hz'][0]:.0f}->{e['cam_hz'][1]:.0f} Hz")
    if c.startswith(('lidar',)):
        bits.append(f"LiDAR {e['lidar_hz'][0]:.0f}->{e['lidar_hz'][1]:.0f} Hz")
    if c.startswith(('thrust', 'motor')):
        bits.append(f"tilt max {e['tilt_deg'][1]:.0f} deg, height {e['truth_alt_change_m']:+.1f} m")
    if c.startswith('battery_off'):
        bits.append(f"PX4 battery {e['px4_batt'][0]:.0%}->{e['px4_batt'][1]:.0%}")
    est = [x.split(':')[0] for x in e.get('est_changed', [])]
    fs = [x.split(':')[0] for x in e.get('fs_changed', [])]
    if est:
        bits.append('EKF ' + ', '.join(est))
    if fs:
        bits.append('flags ' + ', '.join(fs))
    con = [x for x in e.get('px4_console', []) if 'ERROR' in x]
    if con:
        bits.append('PX4: "' + con[0].split('] ', 1)[-1].strip() + '"')
    nav = e.get('nav_state', [None, []])[1]
    if nav and nav != [14]:
        bits.append('mode ' + '/'.join({4: 'Hold', 5: 'Return', 12: 'Descend', 13: 'Termination', 14: 'Offboard', 18: 'Land'}.get(n, str(n)) for n in nav))
    return ('**effect**: ' if r['effect'] else 'no effect: ') + ('; '.join(bits) or 'no rate, flag, mode, pose or PX4 error change')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stock', nargs='+', required=True)
    ap.add_argument('--patched', nargs='+', required=True)
    a = ap.parse_args()
    s, p = load(a.stock), load(a.patched)
    print('| Case | Injected with | Stock v1.18.0 | Patched (D-029) |')
    print('|---|---|---|---|')
    for c in list(dict.fromkeys(list(s) + list(p))):
        if c.startswith('set_'):
            continue
        r = s.get(c) or p.get(c)
        print(f"| {c} | `{r['action']}` | {seen(s.get(c))} | {seen(p.get(c))} |")


if __name__ == '__main__':
    main()
