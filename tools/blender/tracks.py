"""Recorded drone motion (tracks.json) as smooth functions of simulation time, in the scene frame.

Clean-up, all of it for display: samples are placed at the time the position was measured
(t - gps age), lightly smoothed (about half a second), and the simulated GPS height drift is
removed on the ground so parked drones stand on the surface."""
import json, os
import numpy as np
SKID = 0.139                                  # model origin above the bottom of the skids
HERE = os.path.dirname(os.path.abspath(__file__))
PALETTE = {1: '#54B9FF', 2: '#FFFFFF', 3: '#FF4B3E', 4: '#FFC53D', 5: '#4BE3A4', 6: '#B79CFF'}


def smooth(t, v, sigma):
    """Gaussian smoothing on the 20 Hz grid."""
    k = int(4 * sigma / 0.05); w = np.exp(-0.5 * (np.arange(-k, k + 1) * 0.05 / sigma) ** 2); w /= w.sum()
    return np.convolve(np.pad(v, k, mode='edge'), w, 'valid')


class Tracks:
    def __init__(self, path, surface):
        """surface(x, y): height of whatever a drone would stand on."""
        d = json.load(open(path)); c = {n: i for i, n in enumerate(d['columns'])}
        self.t = np.arange(18.5, 335.0, 0.05); self.d = {}
        for k, rows in d['drones'].items():
            r = np.array([[float(v) if not isinstance(v, str) else 0.0 for v in q] for q in rows])
            r = r[np.argsort(r[:, 0], kind='stable')]        # some messages were recorded late
            tp = r[:, 0] - r[:, c['gps_age_s']]; ta = r[:, 0]
            o = np.argsort(tp); tp = np.maximum.accumulate(tp[o]) + np.arange(len(o)) * 1e-9
            pos = [smooth(self.t, np.interp(self.t, tp, r[o, c[n]]), 0.45) for n in ('east_m', 'north_m', 'up_m')]
            yaw = np.degrees(np.unwrap(np.radians(r[:, c['yaw_deg']])))
            rpy = [smooth(self.t, np.interp(self.t, ta, v), 0.22) for v in (r[:, c['roll_deg']], r[:, c['pitch_deg']], yaw)]
            armed = r[:, c['armed']] > 0.5; on = ta[armed]; t_on, t_off = on.min(), on.max()
            x, y, z = pos; i0 = np.searchsorted(self.t, t_on + 1.5)
            # touchdown: first time after the climb that the height stays within 0.35 m of its value at disarm
            i1 = np.searchsorted(self.t, t_off); vz = np.gradient(z, self.t)
            j = i1
            while j > 0 and not (vz[j] < -0.45): j -= 1
            iland = min(j + 6, len(self.t) - 1)
            for a in (x, y, *rpy):                          # hold still while parked
                a[:i0] = a[i0]; a[iland:] = a[iland]
            for a in rpy[:2]:                               # level on the ground
                a[:i0] = 0; a[iland:] = 0
                n = 12; a[i0:i0 + n] *= np.linspace(0, 1, n); a[iland - n:iland] *= np.linspace(1, 0, n)
            g0, g1 = surface(x[i0], y[i0]) + SKID, surface(x[iland], y[iland]) + SKID
            off = np.interp(self.t, [self.t[i0], self.t[iland]], [g0 - z[i0], g1 - z[iland]])
            z = z + off; z[:i0] = g0; z[iland:] = g1; z = np.maximum(z, np.minimum(g0, g1))
            z = smooth(self.t, z, 0.15)
            self.d[int(k)] = dict(p=np.stack([x, y, z], -1), rpy=np.stack(rpy, -1), t_on=t_on, t_land=self.t[iland],
                                  t_off=t_off, offsets=(g0 - pos[2][i0], off[-1]),
                                  bat=(ta, r[:, c['battery_pct']]), alt=(ta, r[:, c['alt_m']]))

    def pos(self, k, t):
        return np.stack([np.interp(t, self.t, self.d[k]['p'][:, i]) for i in range(3)], -1)

    def euler(self, k, t):
        """Blender XYZ euler (radians) for the +X-forward, +Z-up model."""
        r, p, y = (np.interp(t, self.t, self.d[k]['rpy'][:, i]) for i in range(3))
        return np.radians(np.stack([r, -p, 90 - y], -1))

    def spin(self, k, t):
        """Propeller speed 0..1: spools up on arming, down after touchdown."""
        d = self.d[k]
        return np.clip((np.asarray(t) - d['t_on']) / 1.6, 0, 1) * np.clip(1 - (np.asarray(t) - d['t_off']) / 2.0, 0, 1)

    def battery(self, k, t):
        return np.interp(t, *self.d[k]['bat'])


class Surface:
    """Ground and roof heights."""
    def __init__(self, world):
        h = np.load(f'{world}/heights.npz'); self.Z, self.R = h['Z'], float(h['R']); self.cell = 2 * self.R / (len(self.Z) - 1)
        self.chm, self.cc = h['chm'], float(h['cell'])
        b = np.load(f'{world}/buildings.npz'); m = b['nz'] > 0.05
        P = b['P'][m]; near = (abs(P[:, 0, 0] + 170) < 300) & (abs(P[:, 0, 1] - 150) < 300); self.roof = P[near]

    def ground(self, x, y):
        fx, fy = (np.asarray(x) + self.R) / self.cell, (np.asarray(y) + self.R) / self.cell
        i, j = np.floor(fx).astype(int), np.floor(fy).astype(int); u, v = fx - i, fy - j; Z = self.Z
        return (Z[j, i] * (1 - u) + Z[j, i + 1] * u) * (1 - v) + (Z[j + 1, i] * (1 - u) + Z[j + 1, i + 1] * u) * v

    def roof_at(self, x, y):
        a, b, c = self.roof[:, 0], self.roof[:, 1], self.roof[:, 2]
        d = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1]); d[abs(d) < 1e-9] = 1e-9
        u = ((b[:, 1] - c[:, 1]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (y - c[:, 1])) / d
        v = ((c[:, 1] - a[:, 1]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (y - c[:, 1])) / d
        m = (u >= 0) & (v >= 0) & (u + v <= 1)
        return (u * a[:, 2] + v * b[:, 2] + (1 - u - v) * c[:, 2])[m].max() if m.any() else None

    def __call__(self, x, y):
        g = float(self.ground(x, y)); r = self.roof_at(float(x), float(y))
        return g if r is None else max(g, float(r))
