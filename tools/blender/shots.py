"""The edit: which moment of the mission each video frame shows, and where the camera is.

Every shot maps video frames to simulation time (t0..t1), so one frame number gives the drones,
the camera and the graphics. Used by animate.py (Blender) and overlay.py (titles and labels)."""
import os
import numpy as np
from tracks import Tracks, Surface
FPS = 24
PAD = np.array([-234.5, 121.0, -2.3])


class Film:
    def __init__(self, world, tracks):
        self.s = Surface(world); self.T = Tracks(tracks, self.s); self.shots = []
        T = self.T; slow = {}
        def follow(k, t, w=1.0):                       # drone position averaged over +-w seconds
            return np.mean([T.pos(k, np.clip(t + q, 19, 334)) for q in np.linspace(-w, w, 9)], 0)
        ez = lambda u: u * u * (3 - 2 * u)
        A = lambda *v: np.array(v, float)
        lerp = lambda a, b, u: a + (b - a) * u

        def establish(u, t): return lerp(A(-40, 1370, 480), A(-95, 1120, 400), u), lerp(A(-150, -700, 30), A(-160, -520, -10), u), 27, None
        def pads(u, t):
            c = lerp(A(-240.95, 109.15, -1.95), A(-241.15, 109.0, -1.55), u); lift = follow(1, t, 0.25)[2] + 2.1
            return c, A(-238.2, 113.4, -1.95 + 0.55 * lift), 24, 2.4
        def climb(u, t):
            p = follow(1, t, 0.8); a = np.radians(lerp(238, 214, ez(u)))
            return p + A(2.3 * np.cos(a), 2.3 * np.sin(a), lerp(0.25, 0.85, u)), p + A(1.2, 1.5, lerp(0.05, -0.3, u)), 24, 2.4
        def fan(u, t): return lerp(A(-330, -95, 165), A(-255, -120, 195), u), A(-150, 140, 22), 28, None
        def chase(u, t):
            p = follow(1, t, 1.5); return p + A(lerp(-0.75, 0.9, u), -1.75, lerp(0.42, 0.62, u)), p + A(0.35, 4, -0.75), 24, 2.0
        def survey(u, t): return lerp(A(-150, -55, 250), A(-112, -30, 262), u), A(-146, 148, 0), 30, None
        def battery(u, t):
            p = follow(3, t, 0.8); a = np.radians(lerp(-62, -20, u)); return p + A(2.1 * np.cos(a), 2.1 * np.sin(a), lerp(0.6, 0.25, u)), p + A(0.12, 0.12, -0.02), 32, 2.1
        def down(u, t): return lerp(A(-226, 62, 47), A(-214, 58, 38), u), lerp(A(-164, 133, 28), A(-160, 134, 8), ez(u)), 28, None
        def takeover(u, t):
            p = follow(4, t, 5.0); return A(lerp(-205, -196, u), p[1] - 62, 84), A(-166, p[1] + 22, 12), 28, None
        # the last landing, then the same view held for the closing card
        low = lambda v: lerp(A(-228.05, 109.0, -1.42), A(-228.35, 108.45, -1.22), v)
        def home(u, t):
            p = follow(4, t, 0.5); return low(u * 0.55), A(-230.1, 112.2, lerp(-1.85, max(p[2], -2.0) - 0.1, 0.92)), 26, 2.4
        def parked(u, t): return low(0.55 + 0.45 * u), A(-230.1 - 0.7 * ez(u), 112.2 + 0.8 * ez(u), -2.07 + 0.25 * ez(u)), 26, 2.4

        for name, sec, t0, t1, cam in (
                ('establish', 5.5, 20.0, 26.0, establish), ('pads', 6.0, 27.2, 33.2, pads), ('climb', 4.5, 33.2, 47.0, climb),
                ('fan', 7.0, 48.0, 88.0, fan), ('chase', 4.5, 76.0, 85.0, chase), ('survey', 6.5, 84.0, 103.5, survey),
                ('battery', 6.0, 102.6, 108.6, battery), ('down', 5.0, 108.6, 158.6, down), ('takeover', 6.0, 166.0, 214.0, takeover),
                ('home', 6.0, 297.0, 308.4, home), ('parked', 6.0, 308.4, 314.4, parked)):
            n = int(round(sec * FPS)); f0 = sum(s['n'] for s in self.shots)
            self.shots.append(dict(name=name, n=n, f0=f0, t0=t0, t1=t1, cam=cam, speed=(t1 - t0) / sec))
        self.n = sum(s['n'] for s in self.shots)

    def at(self, f):
        """frame -> shot, local progress, simulation time"""
        s = next(s for s in reversed(self.shots) if f >= s['f0']); u = (f - s['f0']) / max(1, s['n'] - 1)
        return s, u, s['t0'] + (s['t1'] - s['t0']) * (f - s['f0']) / s['n']

    def camera(self, f):
        """position, 3x3 rotation (columns: right, up, back), lens (36 mm sensor), focus distance or None"""
        s, u, t = self.at(f); c, p, lens, focus = s['cam'](u, t)
        b = c - p; b = b / np.linalg.norm(b); r = np.cross([0, 0, 1.0], b); r /= np.linalg.norm(r)
        return c, np.stack([r, np.cross(b, r), b], 1), lens, focus

    def project(self, f, P, w=1920, h=1080):
        """world points -> pixels and depth"""
        c, R, lens, _ = self.camera(f); q = (np.atleast_2d(P) - c) @ R; z = -q[:, 2]; k = lens / 36 * w
        zz = np.where(z > 0.05, z, np.nan); return np.stack([w / 2 + q[:, 0] / zz * k, h / 2 - q[:, 1] / zz * k], -1), z
