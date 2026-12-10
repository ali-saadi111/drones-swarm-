#!/usr/bin/env python3
"""GPS fix minus Gazebo truth for a gps_noise hover run: per-axis stddev, horizontal 50/95 %,
lag-1 s and lag-30 s autocorrelation, vs the configured model (hstd, vstd, tau). Prints
GNSS_REPORT {json}."""
import csv
import json
import math
import os
import sys

d = sys.argv[1]
rows = list(csv.DictReader(open(os.path.join(d, 'flight_drone_1.csv'))))
ev = [json.loads(l) for l in open(os.path.join(d, 'events.jsonl'))] if os.path.exists(os.path.join(d, 'events.jsonl')) else []
lat0 = lon0 = None
A = 6378137.0
pts = []
for r in rows:
    try:
        t, tx, ty, tz = float(r['t']), float(r['tx']), float(r['ty']), float(r['tz'])
        la, lo, al = float(r['gps_lat']), float(r['gps_lon']), float(r['gps_alt'])
    except (ValueError, KeyError):
        continue
    if not la:
        continue
    pts.append((t, tx, ty, tz, la, lo, al))
# GPS -> local ENU around the first fix, then remove the constant offset to truth (frame origins
# differ by a fixed amount: anchor vs spawn); what remains is the GNSS error.
la0, lo0 = pts[0][4], pts[0][5]
kn = math.pi / 180 * A
ke = kn * math.cos(math.radians(la0))
t_on = 25.0 + pts[0][0]                         # gps_noise injected ~5 s after take-off; skip settle
err = [(p[0], (p[5] - lo0) * ke - p[1], (p[4] - la0) * kn - p[2], p[6] - p[3]) for p in pts]
err = [e for e in err if e[0] > t_on]
m = [sum(e[i] for e in err) / len(err) for i in (1, 2, 3)]
dev = [[e[i + 1] - m[i] for i in range(3)] for e in err]
sd = [math.sqrt(sum(v[i] ** 2 for v in dev) / len(dev)) for i in range(3)]
h = sorted(math.hypot(v[0], v[1]) for v in dev)
dt = (err[-1][0] - err[0][0]) / len(err)


def ac(i, lag_s):
    L = max(1, int(lag_s / dt))
    x = [v[i] for v in dev]
    num = sum(x[j] * x[j + L] for j in range(len(x) - L))
    return round(num / sum(v * v for v in x), 2)


out = {'samples': len(err), 'window_s': round(err[-1][0] - err[0][0], 1),
       'std_e_m': round(sd[0], 2), 'std_n_m': round(sd[1], 2), 'std_u_m': round(sd[2], 2),
       'h50_m': round(h[len(h) // 2], 2), 'h95_m': round(h[int(len(h) * 0.95)], 2),
       'autocorr_e_1s': ac(0, 1), 'autocorr_e_30s': ac(0, 30),
       'configured': {'hstd': 1.0, 'vstd': 1.8, 'tau_s': 60.0},
       'expected_autocorr_30s': round(math.exp(-30 / 60), 2),
       'note': 'mean removed (fixed origin offset); a 280 s window holds ~5 correlation times, so the measured std of a 60 s Gauss-Markov process reads low by ~10-20 %'}
print('GNSS_REPORT ' + json.dumps(out))
