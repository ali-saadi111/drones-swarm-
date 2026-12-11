#!/usr/bin/env python3
"""Comparison report of a batch (Phase 7): one row per run, then per scenario the spread.

    tools/batch_report.py BATCH_DIR [--doc docs/phase7_batch.md]

Reads BATCH_DIR/batch.jsonl (one metrics line per run, tools/batch.sh) and each run's inputs/.
Writes BATCH_DIR/report.md and report.json (with --doc also a repo copy with relative paths).
For a scenario run more than once with the same seed and index it also checks that every input
file is byte-identical across the repeats (the "same seed, same inputs" rule) and shows how far
the outcomes spread. Prints BATCH_REPORT {json}.
"""
import filecmp
import json
import os
import statistics
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHORT = {'motor_off': 'motor', 'battery_low': 'battery low', 'battery_critical': 'battery crit',
         'gps_loss': 'GPS loss', 'comms_down': 'radio'}
INPUTS = ('mission.yaml', 'scenario.yaml', 'variation.json', 'launch.json', 'run.json')


def vals(runs, f):
    out = []
    for r in runs:
        try:
            v = f(r)
        except (KeyError, TypeError, IndexError, statistics.StatisticsError):
            v = None
        if v is not None:
            out.append(v)
    return out


def spread(v, nd=3):
    if not v:
        return '-'
    if len(v) == 1:
        return f'{v[0]:.{nd}g}'
    return f'{statistics.mean(v):.{nd}g} ({min(v):.{nd}g}–{max(v):.{nd}g})'


METRICS = [   # label, getter
    ('mission completed (share)', lambda r: 1.0 if r['pass']['finished'] else 0.0),
    ('coverage %', lambda r: r['coverage'] * 100),
    ('map quality Q', lambda r: r['map']['quality']),
    ('map completeness %', lambda r: r['map']['completeness'] * 100),
    ('map accuracy % (±1 m)', lambda r: r['map']['accuracy'] * 100),
    ('map median error (m)', lambda r: r['map']['err_median_m']),
    ('mission time (s)', lambda r: r['mission_time_s']),
    ('flight time, all drones (s)', lambda r: r['flight_time_s']),
    ('energy, all drones (Wh)', lambda r: r['energy_wh']),
    ('closest pair (m)', lambda r: r['separation']['min_m']),
    ('near-misses (< separation_m)', lambda r: float(r['near_misses'])),
    ('collisions (< 1 m)', lambda r: float(r['collisions'])),
    ('failure → drone reacts (s)', lambda r: statistics.mean(x['drone_reacted_after_s'] for x in r['injected'] if x['drone_reacted_after_s'] is not None)),
    ('failure → lanes re-allocated (s)', lambda r: statistics.mean(x['noticed_after_s'] for x in r['injected'] if x['noticed_after_s'] is not None)),
    ('sim real-time factor', lambda r: r['rtf_mean']),
]


def row(r):
    rj = r.get('run') or {}
    a = rj.get('area') or {}
    sz = a.get('size') or [0, 0]
    area = f"{sz[0]:g}×{sz[1]:g} · {a.get('heading_deg', 0):g}° · {rj.get('altitude_m', '?')} m"
    wind = ' → '.join(f"{w['speed']:g}" + (f" {w['turb']}" if w.get('turb') not in (None, 'none') else '')
                      + (f" g{w['gust_amp']:g}" if w.get('gust_rate') else '') for w in rj.get('wind', []))
    inj = ', '.join(f"{SHORT.get(f['kind'], f['kind'])} d{f['drone']} @{f['at']:g}s" for f in rj.get('failures', [])) or 'none'
    var = rj.get('variation') or {}
    pay = [v.get('payload_kg', 0) for v in var.values()]
    extra = (f"payload ≤{max(pay):.2f} kg, " if pay else '') + \
        (f"GNSS {rj['gnss']['hstd']:g} m, " if rj.get('gnss') else '') + \
        (f"radio {rj['comms'].get('latency_ms', 0):g} ms {rj['comms'].get('loss', 0) * 100:.0f}%" if rj.get('comms') else '')
    cov = '-' if r.get('coverage') is None else f"{r['coverage'] * 100:.1f}"
    q = (r.get('map') or {}).get('quality')
    states = ''.join({'landed': 'L', 'failed': 'F'}.get(v, '?') for _, v in sorted(r['final_states'].items()))
    rec = ', '.join(f"{x['recover_s']:g}" for x in r['injected'] if x.get('recover_s') is not None) or '-'
    res = 'pass' if r['ok'] else 'FAIL ' + ','.join(k for k, v in r['pass'].items() if not v)
    return (f"| {r['name']} | {area} | {wind} | {inj} | {extra} | {cov} | {q if q is not None else '-'} | "
            f"{r['separation']['min_m']} / {r['near_misses']} | {r['mission_time_s']} | {r['energy_wh']} | "
            f"{rec} | {states} | {res} |")


def same_inputs(runs):
    """byte-compare every input file of repeats of the same scenario/seed/index"""
    out = {}
    groups = {}
    for r in runs:
        groups.setdefault((r['scenario'], r['index']), []).append(r)
    for (sc, i), g in groups.items():
        if len(g) < 2:
            continue
        base = os.path.join(g[0]['run_dir'], 'inputs')
        diffs = []
        for r in g[1:]:
            other = os.path.join(r['run_dir'], 'inputs')
            _, mism, err = filecmp.cmpfiles(base, other, INPUTS, shallow=False)
            diffs += mism + err
        out[f'{sc} i{i:02d}'] = {'repeats': len(g), 'files_compared': list(INPUTS), 'differing': sorted(set(diffs))}
    return out


def main():
    d = sys.argv[1]
    doc = sys.argv[sys.argv.index('--doc') + 1] if '--doc' in sys.argv else None
    runs = [json.loads(l) for l in open(os.path.join(d, 'batch.jsonl')) if l.strip()]
    log = open(os.path.join(d, 'batch.log')).read().splitlines() if os.path.exists(os.path.join(d, 'batch.log')) else []
    head = log[0].split('] ', 1)[1] if log else ''
    planned = len({l.split('] ', 1)[1].split(':')[0] for l in log if l.endswith(': start')})
    scen = list(dict.fromkeys(r['scenario'] for r in runs))
    md = [f'# Batch report: {os.path.basename(os.path.normpath(d))}', '',
          f'Generated by `tools/batch_report.py` from `batch.jsonl`. {head}', '',
          f'{len(runs)} of {planned or len(runs)} started runs produced results; '
          f"{sum(r['ok'] for r in runs)} passed every check.", '',
          'Columns: area = along × across lanes · heading · height. Wind = mean m/s (turbulence, g = gust',
          'amplitude), → a change during the run. Injected = failure, drone, seconds after every drone is',
          'airborne. Cov = photo coverage %. Q = map quality (tools/map_quality.py: completeness × accuracy',
          '× (1 − ghosts) against the world meshes). Closest / near = closest pair in m (Gazebo truth) / number',
          'of times a pair came closer than the mission separation (8 m). Time = first climb to last drone',
          'landed or failed (sim s). Wh = energy drawn, all drones. Recover = per failure, seconds until both',
          'the failed drone reacted and the others re-allocated its lanes (the later of those that happened).',
          'States per drone: L landed, F failed.', '']
    summary = {'runs': len(runs), 'passed': sum(r['ok'] for r in runs), 'scenarios': {}}
    for sc in scen:
        g = [r for r in runs if r['scenario'] == sc]
        md += [f'## {sc} ({len(g)} runs, {sum(r["ok"] for r in g)} passed)', '',
               '| run | area | wind | injected | variation | cov % | Q | closest / near | time s | Wh | recover s | states | result |',
               '|---|---|---|---|---|---|---|---|---|---|---|---|---|', *[row(r) for r in g], '',
               '| over these runs | mean (min–max) |', '|---|---|']
        s = {}
        for label, f in METRICS:
            v = vals(g, f)
            s[label] = {'mean': statistics.mean(v) if v else None, 'min': min(v) if v else None,
                        'max': max(v) if v else None, 'n': len(v)}
            md.append(f'| {label} | {spread(v)} |')
        crit = {k: sum(r['pass'][k] for r in g) for k in g[0]['pass']}
        md += ['', 'Checks passed: ' + ', '.join(f'{k} {v}/{len(g)}' for k, v in crit.items()) + '.', '']
        summary['scenarios'][sc] = {'runs': len(g), 'passed': sum(r['ok'] for r in g), 'checks': crit, 'spread': s}
    si = same_inputs(runs)
    if si:
        md += ['## Same seed, same inputs', '',
               'Repeats of one scenario with the same seed and index, every input file compared byte for byte',
               '(mission, timed events, per-drone variation, launch settings incl. simulator seeds, drawn values):', '',
               '| scenario | repeats | differing input files |', '|---|---|---|']
        md += [f"| {k} | {v['repeats']} | {', '.join(v['differing']) or 'none: identical'} |" for k, v in si.items()]
        md += ['', 'The outcomes still differ a little (see the spread above): PX4, Gazebo and ROS 2 run as many',
               "processes whose timing is not deterministic, and PX4 SITL's own GNSS noise is not seedable.", '']
    summary['same_inputs'] = si
    open(os.path.join(d, 'report.md'), 'w').write('\n'.join(md))
    json.dump({'summary': summary, 'runs': runs}, open(os.path.join(d, 'report.json'), 'w'), indent=1, default=str)
    if doc:
        open(os.path.join(REPO, doc), 'w').write('\n'.join(md).replace(REPO + '/', ''))
    print('BATCH_REPORT ' + json.dumps(summary, default=str))


if __name__ == '__main__':
    main()
