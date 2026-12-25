"""Titles, drone labels, flight trails and photo coverage, drawn over the clean render.

  python overlay.py WORLD_DIR CLEAN.mp4|FRAMES_DIR OUT.mp4          (needs numpy skia-python, ffmpeg)
  python overlay.py WORLD_DIR FRAMES_DIR OUT_DIR --stills 60,700    (frame numbers from 0)

Everything is placed with the same camera as the render (shots.py), so labels sit on the drones.
Numbers come from the recording: data/tracks.json and data/survey.json."""
import glob, json, math, os, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import skia
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shots import Film
from tracks import PALETTE
HERE = os.path.dirname(os.path.abspath(__file__)); W, H = 1920, 1080
SKY, INK, DEEP, WHITE, RED = '#4DB6F7', '#0B0C0F', '#0E4F80', '#FFFFFF', '#FF4B3E'
START = 26.12                                       # simulation time of "mission started"
SLANT = -0.052                                      # the shared tilt of every edge, about -3 degrees
face = lambda n: skia.Typeface.MakeFromFile(f'{HERE}/fonts/archivo-{n}.ttf')
FACES = {n: face(n) for n in ('black-condensed', 'bold', 'medium')}
CAPTIONS = {                                        # shot: headline (white, blue), line below
    'pads': ('LIFT-', 'OFF', 'Six drones arm and climb together'),
    'climb': ('UP TO ', '45 M', 'Drone 1, with the town falling away'),
    'fan': ('ONE LANE ', 'EACH', 'Every drone crosses at its own height, 8 m apart'),
    'chase': ('LANE ', 'ONE', 'Drone 1 surveys at 5 m/s'),
    'survey': ('PHOTO BY ', 'PHOTO', None),
    'battery': ('BATTERY ', 'CRITICAL', 'Simulated failure: drone 3 drops to 10 % and turns for home'),
    'down': ('DOWN ', 'SAFELY', 'The autopilot lands drone 3 where it is'),
    'takeover': ('DRONE 4 ', 'TAKES OVER', 'It flies the lane drone 3 could not finish'),
    'home': ('LAST ONE ', 'HOME', None)}


def col(h, a=1.0):
    return skia.Color(int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16), int(round(255 * max(0, min(1, a)))))


def paint(h, a=1.0, stroke=0.0):
    p = skia.Paint(AntiAlias=True, Color=col(h, a))
    if stroke: p.setStyle(skia.Paint.kStroke_Style); p.setStrokeWidth(stroke); p.setStrokeJoin(skia.Paint.kRound_Join); p.setStrokeCap(skia.Paint.kRound_Cap)
    return p


def poly(pts, close=True):
    p = skia.Path(); p.moveTo(*map(float, pts[0]))
    for q in pts[1:]: p.lineTo(*map(float, q))
    if close: p.close()
    return p


def text(c, s, x, y, size, font='medium', colour=WHITE, a=1.0):
    f = skia.Font(FACES[font], size); f.setSubpixel(True); f.setEdging(skia.Font.Edging.kAntiAlias)
    c.drawString(s, x, y, f, paint(colour, a)); return f.measureText(s)


def width(s, size, font='medium'):
    return skia.Font(FACES[font], size).measureText(s)


ease = lambda x: (lambda u: 1 - (1 - u) ** 3)(min(1.0, max(0.0, x)))


class Overlay:
    def __init__(self, world):
        self.F = Film(world, f'{HERE}/data/tracks.json'); s = json.load(open(f'{HERE}/data/survey.json'))
        self.foot, self.area, self.lanes = s['footprints'], s['area'], s['lanes']; self.cov = np.array(s['coverage'], float)
        self.ground = float(self.F.s.ground(-150, 150))

    def px(self, f, P):
        return self.F.project(f, np.asarray(P, float), W, H)

    def ground_line(self, f, pts, n=24):
        pts = np.array(pts, float); q = np.concatenate([pts[i] + (pts[i + 1] - pts[i]) * np.linspace(0, 1, n)[:, None] for i in range(len(pts) - 1)])
        return self.px(f, np.column_stack([q, np.full(len(q), self.ground)]))[0]

    # ---- things that live in the scene
    def coverage(self, c, f, t):
        ring = self.ground_line(f, self.area + self.area[:1])
        c.save(); c.clipPath(poly(ring), skia.ClipOp.kIntersect, True)
        c.saveLayerAlpha(None, 78)
        for ts, k, q in self.foot:
            if ts <= t: c.drawPath(poly(self.ground_line(f, q + q[:1], 6)), paint(SKY))
        c.restore()
        for ts, k, q in self.foot:                  # the newest photos flash in the drone's colour
            age = (t - ts) / 3.0
            if 0 <= age < 1: c.drawPath(poly(self.ground_line(f, q + q[:1], 6)), paint(PALETTE[k], 0.75 * (1 - age), 2.5))
        c.restore(); c.drawPath(poly(ring), paint(WHITE, 0.9, 2.5))

    def lane_lines(self, c, f, t, only=None):
        for i, a, b in self.lanes:
            if only not in (None, i): continue
            k = i + 1; P = self.ground_line(f, [a, b]); c.drawPath(poly(P, False), paint(PALETTE[k], 0.7, 3))

    def trail(self, c, f, k, t0, t, w=5):
        T = self.F.T; t1 = min(t, T.d[k]['t_land']); t0 = max(t0, T.d[k]['t_on'])
        if t1 - t0 < 0.3: return
        P, z = self.px(f, T.pos(k, np.linspace(t0, t1, 91)))
        for a in range(0, 90, 3):
            if np.all(z[a:a + 4] > 1): c.drawPath(poly(P[a:a + 4], False), paint(PALETTE[k], 0.25 + 0.75 * (a / 90) ** 1.3, w))

    def labels(self, c, f, t, drones, sub=None, near=False):
        tags = []
        for k in drones:
            (p,), (z,) = self.px(f, self.F.T.pos(k, t)[None])
            if z > 0.5 and -40 < p[0] < W + 40 and -40 < p[1] < H + 40: tags.append([k, p[0], p[1], p[1] - (58 if not near else 150)])
        tags.sort(key=lambda q: q[3])
        for _ in range(12):                          # push overlapping tags apart
            for i in range(len(tags)):
                for j in range(i + 1, len(tags)):
                    a, b = tags[i], tags[j]
                    if abs(a[1] - b[1]) < 124 and abs(a[3] - b[3]) < 44:
                        d = (44 - abs(a[3] - b[3])) / 2; s = 1 if b[3] >= a[3] else -1; a[3] -= s * d; b[3] += s * d
        for k, x, y, ty in tags:
            s = sub(k) if sub else ''; h = PALETTE[k]; w = 40 + (width(s, 21, 'bold') + 20 if s else 0); x0 = min(max(x - 20, 8), W - 8 - w)
            top = 150 if x0 + w > W - 400 else 30 - SLANT * w         # stay on screen and clear of the mission clock
            if ty < top: ty = max(top, y + 52) if y > top - 58 else top
            if not near: c.drawCircle(x, y, 7, paint(h, 1, 2.5))
            ends = (ty + 60, ty + 17) if near else (y + 9, ty - 17) if ty > y else (y - 9, ty + 17)
            c.drawPath(poly([(x, ends[0]), (x, ends[1])], False), paint(h, 0.9, 2))
            box = [(x0, ty - 17), (x0 + w, ty - 17 + SLANT * w), (x0 + w, ty + 19 + SLANT * w), (x0, ty + 19)]
            c.drawPath(poly(box), paint(INK, 0.92)); c.drawPath(poly([box[0], (x0 + 40, ty - 17 + SLANT * 40), (x0 + 40, ty + 19 + SLANT * 40), box[3]]), paint(h))
            c.save(); c.rotate(math.degrees(math.atan(SLANT)), x0, ty); text(c, str(k), x0 + 20 - width(str(k), 32, 'black-condensed') / 2, ty + 12, 32, 'black-condensed', INK)
            if s: text(c, s, x0 + 50, ty + 9, 21, 'bold')
            c.restore()

    # ---- screen furniture
    def headline(self, c, x, y, white, blue, size, a=1.0, accent=SKY):
        c.save(); c.rotate(math.degrees(math.atan(SLANT)), x, y); w = text(c, white, x, y, size, 'black-condensed', WHITE, a); text(c, blue, x + w, y, size, 'black-condensed', accent, a); c.restore()

    def caption(self, c, s, u, t):
        white, blue, sub = CAPTIONS[s['name']]; sec = u * s['n'] / 24; left = (1 - u) * s['n'] / 24
        k = ease((sec - 0.15) / 0.5) * ease(left / 0.22)
        if k <= 0: return
        if s['name'] == 'survey':
            i = np.searchsorted(self.cov[:, 0], t, 'right') - 1; tt = self.cov[:, 0]
            sub = f'{int(self.cov[i, 1])} photos, {np.interp(t, tt, self.cov[:, 2]) * 100:.0f} % of the block covered'
        if s['name'] == 'home': sub = f'Drone 4 lands {self.clock(self.F.T.d[4]["t_land"])} into the mission'
        red = s['name'] in ('battery',); size = 92; hw = width(white + blue, size, 'black-condensed'); w = max(hw, width(sub, 27) + 6) + 150
        x = -w * (1 - k); top = 868
        c.drawPath(poly([(x, top), (x + w + 14, top + SLANT * w), (x + w - 14, H + 5), (x, H + 5)]), paint(INK, 0.94))
        c.drawPath(poly([(x, top - 12), (x + w * 0.42, top - 12 + SLANT * w * 0.42), (x + w * 0.42, top + SLANT * w * 0.42), (x, top)]), paint(RED if red else SKY))
        self.headline(c, x + 72, 978, white, blue, size, accent=RED if red else SKY); text(c, sub, x + 74, 1032, 27, 'medium', '#DCE3EA')

    @staticmethod
    def clock(t):
        m = max(0, int(t - START)); return f'{m // 60}:{m % 60:02d}'

    def hud(self, c, s, t):
        """top right: mission clock and playback speed"""
        sp = s['speed']; sp = 'REAL TIME' if sp < 1.15 else f'{sp:.0f}× SPEED'; w = 370; x = W - w; y = 0
        c.drawPath(poly([(x + 22, y), (W, y), (W, y + 86), (x, y + 86 - SLANT * w)]), paint(SKY))
        text(c, self.clock(t), x + 46, 66, 60, 'black-condensed', INK); text(c, 'MISSION', x + 190, 36, 20, 'bold', INK); text(c, sp, x + 190, 64, 23, 'bold', INK)

    def title(self, c, u, s):
        sec = u * s['n'] / 24; left = (1 - u) * s['n'] / 24; k = ease((sec - 0.35) / 0.8)
        if k <= 0: return
        x = -1000 * (1 - k); c.drawPath(poly([(x, 0), (x + 830, 0), (x + 700, H), (x, H)]), paint(INK, 0.95))
        c.drawPath(poly([(x + 830, 0), (x + 862, 0), (x + 732, H), (x + 700, H)]), paint(SKY))
        a = ease((sec - 0.8) / 0.6); text(c, 'RECORDED SIMULATOR MISSION', x + 96, 384, 25, 'bold', SKY, a)
        self.headline(c, x + 92, 520, 'SIX DRONES', '', 140, a); self.headline(c, x + 92, 650, 'ONE ', 'TOWN', 140, a)
        text(c, 'Langnau im Emmental, Switzerland', x + 96, 736, 32, 'medium', WHITE, a); text(c, 'Flown in PX4 and Gazebo, rendered in Blender', x + 96, 782, 27, 'medium', '#9AA3AD', a)

    def end(self, c, u, s):
        sec = u * s['n'] / 24; k = ease((sec - 0.5) / 0.8)
        if k <= 0: return
        x = W - 880 * k; c.drawPath(poly([(x + 130, 0), (W + 900, 0), (W + 900, H), (x, H)]), paint(INK, 0.95)); c.drawPath(poly([(x + 98, 0), (x + 130, 0), (x, H), (x - 32, H)]), paint(SKY))
        a = ease((sec - 1.0) / 0.6); X = x + 170
        text(c, 'MISSION COMPLETE', X, 178, 25, 'bold', SKY, a); self.headline(c, X - 4, 316, 'BLOCK ', 'MAPPED', 112, a)
        rows = (('115', 'photos taken'), ('100 %', 'of 42,000 m² covered'), ('5 of 6', 'back at base, drone 3 down safely'), (self.clock(self.F.T.d[4]['t_land']), 'from start to last landing'))
        for i, (n, l) in enumerate(rows):
            b = ease((sec - 1.2 - 0.15 * i) / 0.5); y = 440 + i * 104; text(c, n, X - 14 * i, y, 80, 'black-condensed', WHITE, b); text(c, l, X - 14 * i + 215, y - 6, 27, 'medium', '#DCE3EA', b)
        for i, l in enumerate(('Terrain, photos, buildings and trees: swisstopo. Distant mountains: Terrain Tiles.', 'Sky: Poly Haven. Wall colours, windows and landing mats are invented.')):
            text(c, l, X - 72, 978 + i * 28, 17, 'medium', '#9AA3AD', ease((sec - 1.9) / 0.6))

    def wipe(self, c, f):
        """a slanted band that crosses the screen over the three chapter cuts"""
        for name, h in (('pads', INK), ('battery', RED), ('takeover', SKY)):
            f0 = next(s['f0'] for s in self.F.shots if s['name'] == name); d = f - f0 + 0.5
            if abs(d) < 9:
                x = W / 2 + d / 9 * (W * 1.5 + 260); hw = W * 0.5 + 330
                c.drawPath(poly([(x - hw + 130, 0), (x + hw + 130, 0), (x + hw - 130, H), (x - hw - 130, H)]), paint(h))
                c.drawPath(poly([(x - hw + 90, 0), (x - hw + 130, 0), (x - hw - 130, H), (x - hw - 170, H)]), paint(WHITE if h != INK else SKY))

    def draw(self, rgb, f):
        """rgb: H x W x 3 uint8, frame f counted from 0"""
        im = np.empty((H, W, 4), np.uint8); im[..., :3] = rgb; im[..., 3] = 255
        c = skia.Canvas(im, colorType=skia.kRGBA_8888_ColorType, alphaType=skia.kPremul_AlphaType); s, u, t = self.F.at(f); n = s['name']; T = self.F.T
        alt = lambda k: f'{max(0, T.pos(k, t)[2] - T.d[k]["p"][0][2]):.0f} m'; bat = lambda k: f'{T.battery(k, t):.0f} %'
        if n == 'fan':
            self.lane_lines(c, f, t); [self.trail(c, f, k, 44, t) for k in PALETTE]; self.labels(c, f, t, PALETTE, alt)
        elif n == 'survey':
            self.coverage(c, f, t); [self.trail(c, f, k, t - 14, t) for k in PALETTE]; self.labels(c, f, t, PALETTE)
        elif n == 'climb': self.labels(c, f, t, range(2, 7), alt)
        elif n == 'chase': self.labels(c, f, t, range(2, 7), alt)
        elif n == 'battery': self.labels(c, f, t, [3], bat, near=True)
        elif n == 'down': [self.trail(c, f, k, t - 14, t) for k in (3, 4, 5, 6)]; self.labels(c, f, t, PALETTE, alt)
        elif n == 'takeover':
            self.lane_lines(c, f, t, only=2); self.trail(c, f, 3, 88, 200, 4); self.trail(c, f, 4, 166, t, 7); self.labels(c, f, t, [k for k in PALETTE if k != 3 and T.d[k]['t_land'] > t or k == 3], lambda k: 'landed' if t > T.d[k]['t_land'] else alt(k))
        if n == 'establish': self.title(c, u, s)
        elif n == 'parked': self.end(c, u, s)
        else: self.caption(c, s, u, t)
        if n not in ('establish', 'parked'): self.hud(c, s, t)
        self.wipe(c, f); del c; return im[..., :3]


O = None
def _work(job):
    """one stretch of the film: decode, draw, encode losslessly enough to be joined"""
    global O
    world, src, a, b, out = job; O = O or Overlay(world)
    inp = ['-start_number', str(a + 1), '-framerate', '24', '-i', f'{src}/%05d.jpg'] if os.path.isdir(src) else ['-ss', f'{a / 24:.5f}', '-i', src]
    r = subprocess.Popen(['ffmpeg', '-v', 'error', *inp, '-frames:v', str(b - a), '-vf', f'scale={W}:{H}', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE)
    w = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', '24', '-i', '-', '-vf', 'scale=out_color_matrix=bt709:out_range=tv', '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-threads', '2',
                          '-pix_fmt', 'yuv420p', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', out], stdin=subprocess.PIPE)
    for f in range(a, b):
        d = r.stdout.read(W * H * 3); assert len(d) == W * H * 3, f'frame {f} missing'
        w.stdin.write(O.draw(np.frombuffer(d, np.uint8).reshape(H, W, 3), f).tobytes())
    w.stdin.close(); assert w.wait() == 0; r.wait(); return out


if __name__ == '__main__':
    world, src, out = sys.argv[1:4]
    if '--stills' in sys.argv:
        o = Overlay(world); os.makedirs(out, exist_ok=True)
        for f in map(int, sys.argv[sys.argv.index('--stills') + 1].split(',')):
            p = f'{src}/{f + 1:05d}.jpg'; im = skia.Image.open(p).resize(W, H).convert(colorType=skia.kRGBA_8888_ColorType)
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-i', '-', '-q:v', '3', f'{out}/{f:05d}.jpg'], input=o.draw(np.array(im)[..., :3], f).tobytes(), check=True)
        sys.exit()
    n = Film(world, f'{HERE}/data/tracks.json').n; cut = [round(i * n / 8) for i in range(9)]; parts = [f'{out}.{i}.mp4' for i in range(8)]
    with ProcessPoolExecutor(4) as ex: list(ex.map(_work, [(world, src, cut[i], cut[i + 1], parts[i]) for i in range(8)]))
    open(f'{out}.txt', 'w').write(''.join(f"file '{os.path.abspath(p)}'\n" for p in parts))
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', f'{out}.txt', '-c', 'copy', '-movflags', '+faststart', out], check=True)
    for p in parts + [f'{out}.txt']: os.remove(p)
