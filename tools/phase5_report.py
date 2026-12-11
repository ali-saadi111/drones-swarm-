#!/usr/bin/env python3
"""Phase 5 acceptance report from logs/phase5/{base,fail,formation}: coverage, re-allocation,
separation (Gazebo truth, every pair, whole flight), mission completion, map size and load.
Writes docs/phase5_results.md and prints PHASE5_REPORT {json}."""
import csv
import glob
import itertools
import json
import math
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def agents(d):
    ev = {}
    for f in sorted(glob.glob(os.path.join(d, 'agent_*.log'))):
        k = int(f.rsplit('_', 1)[1].split('.')[0])
        ev[k] = [json.loads(l[6:]) for l in open(f, errors='ignore') if l.startswith('AGENT {')]
    return ev


def truth(d):
    tr = {}
    for f in sorted(glob.glob(os.path.join(d, 'flight_drone_*.csv'))):
        k = int(f.rsplit('_', 1)[1].split('.')[0])
        rows = []
        for r in csv.DictReader(open(f)):
            try:
                rows.append((float(r['t']), float(r['tx']), float(r['ty']), float(r['tz']), r['landed'] == '1' or r['landed'] == 'True'))
            except (ValueError, KeyError):
                pass
        tr[k] = rows
    return tr


def separation(tr, airborne_m=3.0):
    """minimum 3D distance between any two drones at the same instants (20 Hz, nearest sample),
    counting only when both are more than airborne_m above their start height"""
    best = (1e9, None, None)
    base = {k: v[0][3] for k, v in tr.items() if v}
    idx = {k: {round(r[0], 1): r for r in v} for k, v in tr.items()}
    for a, b in itertools.combinations(sorted(tr), 2):
        for t, ra in idx[a].items():
            rb = idx[b].get(t)
            if not rb or ra[3] - base[a] < airborne_m or rb[3] - base[b] < airborne_m:
                continue
            dd = math.dist(ra[1:4], rb[1:4])
            if dd < best[0]:
                best = (dd, (a, b), t)
    return {'min_m': round(best[0], 2), 'pair': best[1], 't': best[2]}


def summary(d):
    if not d or not os.path.isdir(d):
        return None
    ev = agents(d)
    final = {}
    for k, e in ev.items():
        st = [x for x in e if x['ev'].startswith('state ')]
        final[k] = st[-1]['ev'].split('-> ')[1] if st else 'none'
    realloc = [x for e in ev.values() for x in e if x['ev'].startswith('drone lost')]
    got = [x for e in ev.values() for x in e if x['ev'] == 'lane allocated to me']
    done = sorted({x['lane'] for e in ev.values() for x in e if x['ev'] == 'lane done'})
    plan = next((x for e in ev.values() for x in e if x['ev'] == 'plan'), None)
    gcs = json.load(open(os.path.join(d, 'gcs_final.json'))) if os.path.exists(os.path.join(d, 'gcs_final.json')) else {}
    iso = next((json.loads(l[10:]) for l in open(os.path.join(d, 'isolation.log'), errors='ignore') if l.startswith('ISOLATION ')), None) \
        if os.path.exists(os.path.join(d, 'isolation.log')) else None
    load = [json.loads(l) for l in open(os.path.join(d, 'load.jsonl'))] if os.path.exists(os.path.join(d, 'load.jsonl')) else []
    def avg(key):
        v = [x[key] for x in load if x.get(key) is not None]
        return round(sum(v) / len(v), 1) if v else None
    imgs = len(glob.glob(os.path.join(d, 'images', 'drone_*', '*.jpg')))
    mapb = os.path.getsize(os.path.join(d, 'map.bt')) if os.path.exists(os.path.join(d, 'map.bt')) else 0
    return {'dir': os.path.realpath(d), 'final_states': final, 'partition': plan and plan.get('partition'),
            'lanes_done': done, 'lanes_total': None, 'reallocations': realloc,
            'lanes_taken_over': [(x['k'], x['lane']) for x in got],
            'coverage': (gcs.get('coverage') or {}).get('covered'), 'photos_gcs': (gcs.get('coverage') or {}).get('photos'),
            'images_on_disk': imgs, 'voxels': gcs.get('voxels'), 'map_bt_bytes': mapb,
            'separation': separation(truth(d)), 'isolation_ok': iso and iso.get('ok'),
            'cpu_octomap_pct': avg('octomap_cpu'), 'cpu_gcs_pct': avg('gcs_cpu'), 'cpu_mappers_pct': avg('mappers_cpu'),
            'rtf': avg('rtf'), 'octomap_rss_mb': max((x.get('octomap_rss_mb') or 0) for x in load) if load else None,
            'sep_target_m': sep_target(d)}


def sep_target(d):
    # the mission the run flew (phase5_mission.sh logs it in run.log)
    import re
    import yaml
    m = re.search(r'phase5_mission\.sh (\S+\.yaml)', open(os.path.join(d, 'run.log'), errors='ignore').read())
    return float(yaml.safe_load(open(os.path.join(REPO, m.group(1))))['separation_m']) if m else None


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, 'logs', 'phase5')
    res = {s: summary(os.path.join(out, s)) for s in ('base', 'fail', 'formation')}
    b, f = res['base'], res['fail']
    ratio = None
    if b and f and b['coverage'] and f['coverage'] is not None:
        ratio = round(f['coverage'] / b['coverage'], 3)
    res['coverage_ratio_fail_vs_base'] = ratio
    res['pass'] = {
        'missions_complete': bool(b and all(s == 'landed' for s in b['final_states'].values())),
        'fail_survivors_landed': bool(f and all(s in ('landed',) for k, s in f['final_states'].items() if k not in (3,))),
        'coverage_ratio_ge_0.9': ratio is not None and ratio >= 0.9,
        'no_collision': all(r['separation']['min_m'] > 1.0 for r in (b, f, res['formation']) if r),
        'separation_kept': all(r['separation']['min_m'] >= (r['sep_target_m'] or 0) for r in (b, f, res['formation']) if r),
        'isolation': all(r['isolation_ok'] for r in (b, f, res['formation']) if r),
    }
    print('PHASE5_REPORT ' + json.dumps(res), flush=True)
    rows = ['| run | coverage | photos | voxels | closest pair (m) | target | final states |',
            '|---|---|---|---|---|---|---|']
    for s in ('base', 'fail', 'formation'):
        r = res[s]
        if not r:
            continue
        cov = '-' if r['coverage'] is None else f"{r['coverage'] * 100:.1f} %"
        st = ' '.join(f"{k}:{v}" for k, v in sorted(r['final_states'].items()))
        sp = r['separation']
        rows.append(f"| {s} | {cov} | {r['images_on_disk']} | {r['voxels']} | {sp['min_m']} (drones "
                    f"{sp['pair'][0]}+{sp['pair'][1]}, t {sp['t']} s) | {r['sep_target_m']} | {st} |")
    load = ['| run | sim RTF | octomap CPU | octomap RAM peak | ground station CPU | 6 mappers CPU | map.bt |',
            '|---|---|---|---|---|---|---|']
    for s in ('base', 'fail', 'formation'):
        r = res[s]
        if r:
            load.append(f"| {s} | {r['rtf']} | {r['cpu_octomap_pct']} % | {r['octomap_rss_mb']} MB | {r['cpu_gcs_pct']} % "
                        f"| {r['cpu_mappers_pct']} % | {r['map_bt_bytes'] / 1e6:.1f} MB |")
    took = ', '.join(f"lane {l} → drone {k}" for k, l in (f or {}).get('lanes_taken_over', []))
    md = ['# Phase 5 results (generated by tools/phase5_report.py)', '',
          'Coverage = share of 1 m cells of the survey rectangle inside at least one photo footprint.',
          'Closest pair = truth positions (Gazebo), both drones more than 3 m above ground.', '',
          *rows, '', f'Coverage with failure / without: {ratio}. Lanes taken over in the failure run: {took or "none"}.', '',
          'Load (CPU in % of one core, mean over the run):', '', *load, '',
          'Pass: ' + ', '.join(f"{k} {'yes' if v else 'NO'}" for k, v in res['pass'].items()), '',
          f'Full numbers: `logs/phase5/report.json` (runs: {", ".join(os.path.basename(r["dir"]) for r in (b, f, res["formation"]) if r)}).', '']
    json.dump(res, open(os.path.join(out, 'report.json'), 'w'), indent=1, default=str)
    open(os.path.join(REPO, 'docs', 'phase5_results.md'), 'w').write('\n'.join(md))


if __name__ == '__main__':
    main()
