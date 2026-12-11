#!/usr/bin/env python3
"""Sample CPU (% of one core, averaged over each 10 s), memory and real-time factor while Phase 5
runs; one JSON line per sample to $RUN_DIR/load.jsonl. RTF = sim seconds advanced / wall seconds,
from the flight log's last timestamp."""
import json
import os
import sys
import time

RUN = sys.argv[1]
HZ = os.sysconf('SC_CLK_TCK')
GROUPS = {'octomap': 'octomap_server_node', 'gcs': 'swarmsim_gcs/ground_station', 'mappers': 'swarmsim_autonomy/mapper',
          'agents': 'swarmsim_autonomy/agent', 'gz': 'gz sim', 'px4': 'bin/px4'}


def procs():
    out = {}
    for pid in os.listdir('/proc'):
        if not pid.isdigit():
            continue
        try:
            cmd = open(f'/proc/{pid}/cmdline', 'rb').read().replace(b'\0', b' ').decode(errors='ignore')
            st = open(f'/proc/{pid}/stat').read().rsplit(')', 1)[1].split()
            rss = int(open(f'/proc/{pid}/statm').read().split()[1]) * os.sysconf('SC_PAGE_SIZE') / 1e6
        except OSError:
            continue
        for g, pat in GROUPS.items():
            if pat in cmd:
                out[pid] = (g, int(st[11]) + int(st[12]), rss)
    return out


def sim_t():
    f = os.path.join(RUN, 'flight_drone_1.csv')
    try:
        with open(f, 'rb') as fh:
            fh.seek(max(0, os.path.getsize(f) - 2000))
            return float(fh.read().decode(errors='ignore').strip().splitlines()[-1].split(',')[0])
    except (OSError, ValueError, IndexError):
        return None


prev, pw, ps = procs(), time.time(), sim_t()
with open(os.path.join(RUN, 'load.jsonl'), 'a') as log:
    while True:
        time.sleep(10)
        cur, w, s = procs(), time.time(), sim_t()
        rec = {'wall': round(w, 1)}
        for g in GROUPS:
            ticks = sum(c[1] - prev[p][1] for p, c in cur.items() if c[0] == g and p in prev)
            rec[f'{g}_cpu'] = round(100 * ticks / HZ / (w - pw), 1)
        rec['octomap_rss_mb'] = round(sum(c[2] for c in cur.values() if c[0] == 'octomap'), 1)
        rec['rtf'] = round((s - ps) / (w - pw), 3) if s is not None and ps is not None else None
        log.write(json.dumps(rec) + '\n')
        log.flush()
        prev, pw, ps = cur, w, s
