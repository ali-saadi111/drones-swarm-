#!/usr/bin/env python3
"""Wind on vs off, from two flight logs (flight_drone_1.csv): hover position error against the
hover setpoint (the mean PX4 position in the window would hide a steady offset, so the error is
measured from the truth position at the start of the window), attitude and rate response, and the
wind and drag the SwarmEffects plugin applied. Writes a Markdown table and a plot.
  phase4_wind_report.py OFF_RUN_DIR ON_RUN_DIR --md docs/phase4_wind.md --png docs/phase4_wind.png
"""
import argparse
import csv
import json
import math
import os

import numpy as np


def load(run):
    with open(os.path.join(run, 'flight_drone_1.csv')) as f:
        rows = list(csv.DictReader(f))
    def col(c):
        return np.array([float(r[c]) if r[c] not in ('', 'nan') else np.nan for r in rows])
    d = {c: col(c) for c in rows[0].keys()}
    ev = os.path.join(run, 'scenario_events.jsonl')
    t0 = None
    if os.path.exists(ev):
        for line in open(ev):
            e = json.loads(line)
            if e.get('kind') == 'start' or e.get('event') == 'start':
                t0 = e.get('t_sim')
    return d, t0


def window(d, t0, settle=10.0, length=70.0):
    """hover window: from t0+settle (scenario t=0 is 'airborne') for `length` s"""
    if t0 is None:                                   # fall back: first time above 4 m + settle
        up = np.where(d['tz'] - np.nanmin(d['tz']) > 4.0)[0]
        t0 = d['t'][up[0]] if len(up) else d['t'][0]
    m = (d['t'] >= t0 + settle) & (d['t'] <= t0 + settle + length)
    return m


def stats(d, m):
    tx, ty, tz = d['tx'][m], d['ty'][m], d['tz'][m]
    sp = (tx[0], ty[0], tz[0])                       # position held at the start of the window
    eh = np.hypot(tx - sp[0], ty - sp[1])
    ev = np.abs(tz - sp[2])
    tilt = np.degrees(np.arccos(np.clip(np.cos(np.radians(d['roll'][m])) * np.cos(np.radians(d['pitch'][m])), -1, 1)))
    rate = np.hypot(d['p'][m], d['q'][m])
    ws = np.hypot(d['wind_e'][m], d['wind_n'][m])
    drag = np.hypot(d['drag_e'][m], d['drag_n'][m])
    p95 = lambda a: float(np.nanpercentile(a, 95))
    return {
        'n': int(m.sum()), 'dur': float(d['t'][m][-1] - d['t'][m][0]),
        'h_rms': float(np.sqrt(np.nanmean(eh ** 2))), 'h_p95': p95(eh), 'h_max': float(np.nanmax(eh)),
        'v_rms': float(np.sqrt(np.nanmean(ev ** 2))), 'v_max': float(np.nanmax(ev)),
        'tilt_mean': float(np.nanmean(tilt)), 'tilt_p95': p95(tilt), 'tilt_max': float(np.nanmax(tilt)),
        'rate_rms': float(np.sqrt(np.nanmean(rate ** 2))),
        'wind_mean': float(np.nanmean(ws)), 'wind_max': float(np.nanmax(ws)),
        'drag_mean': float(np.nanmean(drag)), 'drag_max': float(np.nanmax(drag)),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('off'); ap.add_argument('on')
    ap.add_argument('--md', required=True); ap.add_argument('--png', required=True)
    a = ap.parse_args()
    (doff, t_off), (don, t_on) = load(a.off), load(a.on)
    moff, mon = window(doff, t_off), window(don, t_on)
    s0, s1 = stats(doff, moff), stats(don, mon)
    rows = [('Wind at drone, mean / max (m/s)', 'wind_mean', 'wind_max', 1),
            ('Drag force, mean / max (N)', 'drag_mean', 'drag_max', 2),
            ('Horizontal error RMS (m)', 'h_rms', None, 2), ('Horizontal error p95 / max (m)', 'h_p95', 'h_max', 2),
            ('Vertical error RMS / max (m)', 'v_rms', 'v_max', 2),
            ('Tilt mean (deg)', 'tilt_mean', None, 1), ('Tilt p95 / max (deg)', 'tilt_p95', 'tilt_max', 1),
            ('Roll+pitch rate RMS (deg/s)', 'rate_rms', None, 1)]
    def fmt(s, k1, k2, nd):
        return f'{s[k1]:.{nd}f}' + (f' / {s[k2]:.{nd}f}' if k2 else '')
    out = ['# Phase 4: hover with and without wind', '',
           'One x500 hovering at 5 m, same flight twice (tools/phase4_wind.sh). Wind on: 8 m/s at 6.1 m',
           'from 250 deg, log profile, MIL-F-8785C moderate Dryden turbulence, random 1-cosine gusts',
           '(2/min, 4 m/s) plus one commanded 5 m/s gust. Error is the truth position against the',
           f'position at the start of a {s0["dur"]:.0f} s window that begins 10 s after reaching hover.', '',
           '| Measure | Wind off | Wind on |', '|---|---|---|']
    for label, k1, k2, nd in rows:
        out.append(f'| {label} | {fmt(s0, k1, k2, nd)} | {fmt(s1, k1, k2, nd)} |')
    out += ['', f'Samples: {s0["n"]} off, {s1["n"]} on (20 Hz). Plot: phase4_wind.png.', '',
            'Runs: `' + os.path.realpath(a.off) + '`, `' + os.path.realpath(a.on) + '`']
    open(a.md, 'w').write('\n'.join(out) + '\n')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(3, 1, figsize=(10, 8), sharex=True)
    for d, m, lab, c in ((doff, moff, 'wind off', '#5b6b80'), (don, mon, 'wind on', '#c2410c')):
        t = d['t'][m] - d['t'][m][0]
        tx, ty = d['tx'][m], d['ty'][m]
        ax[0].plot(t, np.hypot(d['wind_e'][m], d['wind_n'][m]), color=c, lw=1.2, label=lab)
        ax[1].plot(t, np.hypot(tx - tx[0], ty - ty[0]), color=c, lw=1.2, label=lab)
        tilt = np.degrees(np.arccos(np.clip(np.cos(np.radians(d['roll'][m])) * np.cos(np.radians(d['pitch'][m])), -1, 1)))
        ax[2].plot(t, tilt, color=c, lw=1.2, label=lab)
    ax[0].set_ylabel('wind at drone (m/s)'); ax[1].set_ylabel('horizontal error (m)'); ax[2].set_ylabel('tilt (deg)')
    ax[2].set_xlabel('time in hover window (s)')
    for x in ax:
        x.grid(alpha=0.3); x.spines[['top', 'right']].set_visible(False)
    ax[0].legend(frameon=False, loc='upper left')
    fig.suptitle('x500 hover at 5 m: wind off vs 8 m/s with moderate turbulence and gusts')
    fig.tight_layout(); fig.savefig(a.png, dpi=130)
    print('WIND_REPORT ' + json.dumps({'off': s0, 'on': s1}))


if __name__ == '__main__':
    main()
