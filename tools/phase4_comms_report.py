#!/usr/bin/env python3
"""Compare what the radio delivered (comms_probe) with what the relay was configured to do.
  phase4_comms_report.py OUT_DIR       (reads probe_*.json, prints a table, writes report.json)
Pass: loss within 10 % of the expected loss (relative; absolute 1 point when expected < 10 %),
delay (latency + serialisation time) and jitter within 10 % of configured, links that are down deliver nothing, throughput
under a bandwidth cap stays at or below the cap.
"""
import json
import os
import sys


def main():
    out = sys.argv[1]
    rep, ok_all = {}, True
    print(f'{"test":10} {"measure":26} {"configured":>11} {"achieved":>10}  ok')
    def row(test, what, want, got, ok):
        nonlocal ok_all
        ok_all &= bool(ok)
        rep.setdefault(test, []).append({'measure': what, 'configured': want, 'achieved': got, 'ok': bool(ok)})
        print(f'{test:10} {what:26} {want:>11} {got:>10}  {"yes" if ok else "NO"}')
    for name in ('base', 'range', 'bandwidth', 'link_down'):
        p = os.path.join(out, f'probe_{name}.json')
        if not os.path.exists(p) or not os.path.getsize(p):
            row(name, 'probe output', 'present', 'missing', False)
            continue
        d = json.load(open(p))
        cfg, links, relay = d['config'], d['links'], (d.get('relay') or {}).get('links', {})
        live = {k: v for k, v in links.items() if not (name == 'link_down' and 'drone_2' in k)}
        sent = sum(v['sent'] for v in live.values())
        recv = sum(v['received'] for v in live.values())
        loss = 1 - recv / max(1, sent)
        lats = [v['latency_ms'] for v in live.values() if v['latency_ms'] is not None]
        jits = [v['jitter_ms'] for v in live.values() if v['jitter_ms'] is not None]
        lat, jit = sum(lats) / len(lats), sum(jits) / len(jits)
        if name in ('base', 'range'):
            # expected loss = the relay's own model value per packet (base loss combined with the
            # range term at the true distances), averaged over this configuration's packets
            exp = sum(relay[k]['loss_expected'] * relay[k]['sent'] for k in relay) / max(1, sum(relay[k]['sent'] for k in relay))
            tol = max(0.1 * exp, 0.01)
            row(name, 'loss (all links)', f'{exp:.3f}', f'{loss:.3f}', abs(loss - exp) <= tol)
            # configured one-way delay = latency_ms + serialisation of (payload + 32 B header) at bw
            want = cfg['latency_ms'] + (d['payload_bytes'] + 32) * 8 / cfg['bw_kbps']
            row(name, 'delay mean ms (lat+tx)', f'{want:.1f}', f'{lat:.1f}', abs(lat - want) <= 0.1 * want)
            row(name, 'jitter (std) ms', f'{cfg["jitter_ms"]:.1f}', f'{jit:.1f}', abs(jit - cfg['jitter_ms']) <= 0.1 * cfg['jitter_ms'])
            if name == 'range':
                for k, v in sorted(relay.items()):
                    if v.get('dist_m') is not None:
                        print(f'           {k:22} {v["dist_m"]:6.1f} m expected {v["loss_expected"]:.3f}')
        elif name == 'bandwidth':
            offered = d['rate_hz'] * d['payload_bytes'] * 8 / 1000
            senders = {}
            for k, v in links.items():
                s = k.split('>')[0]
                senders[s] = max(senders.get(s, 0), v['kbps'])
            worst = max(senders.values())
            row(name, f'kbps per sender (offer {offered:.0f})', f'<={cfg["bw_kbps"]:.0f}', f'{worst:.1f}', worst <= cfg['bw_kbps'] * 1.05)
        else:
            down = [v for k, v in links.items() if 'drone_2' in k]
            got = sum(v['received'] for v in down)
            row(name, 'packets via drone_2 (down)', '0', str(got), got == 0)
            rl = {k: v for k, v in relay.items() if 'drone_2' not in k}
            exp = sum(v['loss_expected'] * v['sent'] for v in rl.values()) / max(1, sum(v['sent'] for v in rl.values()))
            row(name, 'loss other links', f'{exp:.3f}', f'{loss:.3f}', abs(loss - exp) <= max(0.1 * exp, 0.01))
    json.dump({'ok': ok_all, 'tests': rep}, open(os.path.join(out, 'report.json'), 'w'), indent=1)
    print('COMMS_REPORT ' + json.dumps({'ok': ok_all}))
    sys.exit(0 if ok_all else 1)


if __name__ == '__main__':
    main()
