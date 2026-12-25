"""Turn the swisstopo downloads into Blender-ready arrays and textures, all in the simulator's
local frame (metres east/north/up of the world anchor, tools/worldlib.py Frame).

  python prep.py GEO_DIR WORLD_DIR        (needs numpy scipy pillow rasterio pyproj pyyaml)
"""
import glob, math, os, re, sys, time
import numpy as np
import rasterio
from PIL import Image
from scipy import ndimage as ndi
geo, out = sys.argv[1:3]
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import worldlib as wl
os.makedirs(out, exist_ok=True)
frame = wl.Frame(46.936753, 7.786329, 673.599)
t0 = time.time(); log = lambda *a: print(f'{time.time()-t0:5.1f}s', *a, flush=True)
HERO_C, HERO_R = (-170.0, 150.0), 205.0          # survey block + pads, 0.1 m imagery
NEAR, MID = 1400.0, 4200.0


class Mosaic:
    def __init__(self, sub, factor=1, bands=1):
        """factor: read decimated (from overviews) by this integer."""
        ps = glob.glob(f'{geo}/{sub}/*.tif')
        ks = {p: tuple(int(v) for v in re.search(r'(\d{4})-(\d{4})', p).groups()) for p in ps}
        self.e0 = min(k[0] for k in ks.values()) * 1000; n1 = max(k[1] for k in ks.values()) * 1000 + 1000
        w = max(k[0] for k in ks.values()) * 1000 + 1000 - self.e0; h = n1 - min(k[1] for k in ks.values()) * 1000
        self.n1 = n1
        for p, (e, n) in ks.items():
            with rasterio.open(p) as s:
                self.res = s.res[0] * factor; m = int(round(1000 / self.res))
                if not hasattr(self, 'd'):
                    self.d = np.zeros((bands, int(h / self.res), int(w / self.res)), s.dtypes[0])
                r, c = int((n1 - n * 1000 - 1000) / self.res), int((e * 1000 - self.e0) / self.res)
                self.d[:, r:r + m, c:c + m] = s.read(list(range(1, bands + 1)), out_shape=(bands, m, m),
                                                    resampling=rasterio.enums.Resampling.average if factor > 1 else rasterio.enums.Resampling.nearest)

    def rc(self, e, n):
        return (self.n1 - n) / self.res - 0.5, (e - self.e0) / self.res - 0.5

    def __call__(self, e, n, band=0, order=1):
        r, c = self.rc(np.asarray(e), np.asarray(n))
        return ndi.map_coordinates(self.d[band], [r, c], order=order, mode='nearest', output=np.float32)


def lv(x, y):
    e, n = frame.local_to_lv95(np.asarray(x, float), np.asarray(y, float))
    return np.asarray(e), np.asarray(n)


# LV95 -> local is a smooth, almost linear map: fit it once, quadratic, and use it on big arrays
def fit(R):
    g = np.linspace(-R, R, 9); X, Y = np.meshgrid(g, g); e, n = lv(X, Y)
    A = lambda a, b: np.stack([np.ones_like(a), a, b, a * a, a * b, b * b], -1)
    s = R
    P = A(X.ravel() / s, Y.ravel() / s)
    ce, cn = np.linalg.lstsq(P, e.ravel(), rcond=None)[0], np.linalg.lstsq(P, n.ravel(), rcond=None)[0]
    f = lambda x, y: tuple(sum(c * t for c, t in zip(cc, (1, x / s, y / s, (x / s) ** 2, x * y / s / s, (y / s) ** 2))) for cc in (ce, cn))
    r = f(X, Y); log('LV95 fit max error', max(abs(r[0] - e).max(), abs(r[1] - n).max()), 'm')
    return f


tolv = fit(MID)
drop = lambda x, y: (x * x + y * y) / (2 * 6378137.0)            # earth curvature below the tangent plane


def texture(mos, cx, cy, R, px, name):
    g = (np.arange(px) + 0.5) / px * 2 * R - R
    im = np.zeros((px, px, 3), np.uint8)
    for a in range(0, px, 512):                                 # row 0 = north
        X, Y = np.meshgrid(cx + g, cy + g[::-1][a:a + 512]); e, n = tolv(X, Y)
        for b in range(3):
            im[a:a + 512, :, b] = np.clip(mos(e, n, b), 0, 255)
    Image.fromarray(im).save(f'{out}/{name}.jpg', quality=93)
    log(name, im.shape, im.mean((0, 1)).round()); return im


dem = Mosaic('dem'); log('dem', dem.d.shape)
hgt = lambda x, y: dem(*tolv(x, y)) - 673.599 - drop(x, y)


def grid(R, cell, hole=0.0, H=hgt):
    n = int(round(2 * R / cell)) + 1; xs = np.linspace(-R, R, n).astype(np.float64)
    X, Y = np.meshgrid(xs, xs); Z = H(X, Y)
    i = np.arange(n * n).reshape(n, n)
    F = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
    if hole:
        cx = (X[:-1, :-1] + cell / 2).ravel(); cy = (Y[:-1, :-1] + cell / 2).ravel()
        F = F[np.maximum(abs(cx), abs(cy)) > hole]
    return np.stack([X, Y, Z], -1).reshape(-1, 3).astype(np.float32), F.astype(np.int32), Z


V, F, Znear = grid(NEAR, 2.5); np.savez(f'{out}/near.npz', V=V, F=F); log('near', len(V))
V, F, _ = grid(MID, 20.0, hole=NEAR - 10); np.savez(f'{out}/mid.npz', V=V, F=F); log('mid', len(V))

# far horizon: AWS terrain tiles (Terrarium), zoom 10
z = 10; T = {tuple(map(int, re.findall(r'_(\d+)', p))): p for p in glob.glob(f'{geo}/far/*.png')}
x0, y0 = min(k[0] for k in T), min(k[1] for k in T); W, Hh = max(k[0] for k in T) - x0 + 1, max(k[1] for k in T) - y0 + 1
M = np.zeros((Hh * 256, W * 256), np.float32)
for (a, b), p in T.items():
    im = np.asarray(Image.open(p).convert('RGB')).astype(np.float32)
    M[(b - y0) * 256:(b - y0 + 1) * 256, (a - x0) * 256:(a - x0 + 1) * 256] = im[..., 0] * 256 + im[..., 1] + im[..., 2] / 256 - 32768
def farH(x, y):
    lat, lon, _ = frame.to_geodetic(x, y, np.zeros_like(x)); N = 2 ** z
    px = ((lon + 180) / 360 * N - x0) * 256 - 0.5
    py = ((1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2 * N - y0) * 256 - 0.5
    h = ndi.map_coordinates(M, [py, px], order=1, mode='nearest')
    return h - 673.599 - drop(x, y)
V, F, Z = grid(62000.0, 200.0, hole=MID - 200, H=farH)
r = np.maximum(abs(V[:, 0]), abs(V[:, 1])); V[r < MID + 300, 2] -= 25          # tuck the coarse edge under the fine one
np.savez(f'{out}/far.npz', V=V, F=F, msl=(V[:, 2] + 673.6 + drop(V[:, 0], V[:, 1])).astype(np.float32)); log('far', len(V), 'max', Z.max())

ortho2 = Mosaic('ortho', bands=3); texture(ortho2, 0, 0, MID, 4200, 'tex_mid'); del ortho2
o10 = Mosaic('ortho10', factor=2, bands=3); log('ortho 0.2 m', o10.d.shape)
near_im = texture(o10, 0, 0, NEAR, 8192, 'tex_near')
with rasterio.open(f'{geo}/ortho10/2626-1198.tif') as s:
    class One(Mosaic):
        def __init__(self): self.d = s.read(); self.res = 0.1; self.e0, self.n1 = s.bounds.left, s.bounds.top
    texture(One(), *HERO_C, HERO_R, 4096, 'tex_hero')

# ---- buildings
B = np.load(os.path.join(HERE, 'data', 'buildings_langnau.npz')); tr, bid = B['tris'] / 100 + B['origin'], B['bid'].astype(np.int64)
lon, lat = wl.lv95_to_wgs(tr[..., 0].ravel(), tr[..., 1].ravel())
P = np.stack(frame.to_local(lat, lon, tr[..., 2].ravel()), -1).reshape(-1, 3, 3)
nb = bid.max() + 1
keep = ~np.isin(B['kind'], ['Unterirdisches Gebaeude'])[bid]; P, bid = P[keep], bid[keep]
vol = np.bincount(bid, np.einsum('ij,ij->i', P[:, 0], np.cross(P[:, 1], P[:, 2])), nb)
# signed volume about a far origin is unstable: use the building's own centre
cen = np.stack([np.bincount(bid, P[:, :, k].mean(1), nb) for k in range(3)], -1) / np.maximum(np.bincount(bid, minlength=nb), 1)[:, None]
Q = P - cen[bid][:, None]; vol = np.bincount(bid, np.einsum('ij,ij->i', Q[:, 0], np.cross(Q[:, 1], Q[:, 2])), nb)
fl = vol[bid] < 0; P[fl] = P[fl][:, ::-1]
nrm = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]); L = np.linalg.norm(nrm, axis=1); ok = L > 1e-4
P, bid, nrm = P[ok], bid[ok], nrm[ok] / L[ok][:, None]
roof = nrm[:, 2] > 0.25
zmin = np.full(nb, 1e9); np.minimum.at(zmin, bid, P[:, :, 2].min(1))
c = P[roof].mean(1); inside = np.maximum(abs(c[:, 0]), abs(c[:, 1])) < NEAR - 5
col = np.zeros((nb, 3)); cnt = np.zeros(nb)
pr, pc = ((NEAR - c[inside, 1]) / (2 * NEAR) * 8192).astype(int), ((c[inside, 0] + NEAR) / (2 * NEAR) * 8192).astype(int)
A = L[ok][roof][inside]
for k in range(3): col[:, k] = np.bincount(bid[roof][inside], near_im[pr, pc, k] * A, nb)
cnt = np.bincount(bid[roof][inside], A, nb); has = cnt > 0
col[has] /= cnt[has][:, None]; rng = np.random.default_rng(7)
col[~has] = col[has][rng.integers(0, has.sum(), (~has).sum())]
# wall UV in metres: along the wall, up from the building's lowest point
h = np.stack([-nrm[:, 1], nrm[:, 0]], -1); h /= np.maximum(np.linalg.norm(h, axis=1, keepdims=True), 1e-9)
U = np.einsum('ijk,ik->ij', P[:, :, :2] - cen[bid][:, None, :2], h); Vv = P[:, :, 2] - zmin[bid][:, None]
np.savez(f'{out}/buildings.npz', P=P.astype(np.float32), bid=bid, roof=roof, nz=nrm[:, 2].astype(np.float32),
         uv=np.stack([U, Vv], -1).astype(np.float32), roofcol=(col / 255).astype(np.float32), rnd=rng.random(nb).astype(np.float32))
near_b = np.maximum(abs(cen[:, 0]), abs(cen[:, 1])) < 750
log('buildings', len(np.unique(bid)), 'in the simulator square', len(np.unique(bid[near_b[bid]])))

# ---- trees from the measured surface model: DSM - DEM, buildings masked, local maxima
dsm = Mosaic('dsm'); cell = 0.7; n = int(2 * NEAR / cell); g = (np.arange(n) + 0.5) * cell - NEAR
X, Y = np.meshgrid(g, g); e, nn = tolv(X, Y)
ground = dem(e, nn); chm = np.clip(dsm(e, nn) - ground, 0, 60); log('CHM', chm.shape)
from PIL import ImageDraw
mask = Image.new('1', (n, n)); dr = ImageDraw.Draw(mask)
for t in ((P[:, :, :2] + NEAR) / cell): dr.polygon([tuple(v) for v in t], fill=1)
bm = ndi.binary_dilation(np.asarray(mask), iterations=3); chm[bm] = 0
# clutter: poles, wires and cars are only a pixel or two across
chm = np.minimum(chm, ndi.grey_opening(chm, size=3)); sm = ndi.gaussian_filter(chm, 0.9)
pk = np.zeros_like(sm, bool)
for lo, hi, w in ((3, 9, 5), (9, 18, 7), (18, 60, 9)):
    pk |= (sm == ndi.maximum_filter(sm, size=w)) & (sm >= lo) & (sm < hi)
j, i = np.nonzero(pk); hT = chm[j, i]; ok = hT > 3; j, i, hT = j[ok], i[ok], hT[ok]
from scipy.spatial import cKDTree
xy = np.stack([g[i], g[j]], -1); order = np.argsort(-hT); kd = cKDTree(xy)
alive = np.ones(len(xy), bool)
for q in order:                                             # merge double tops of one crown
    if alive[q]:
        for m in kd.query_ball_point(xy[q], 1.6 + 0.05 * hT[q]):
            if m != q and hT[m] <= hT[q]: alive[m] = False
xy, hT, j, i = xy[alive], hT[alive], j[alive], i[alive]
d = cKDTree(xy).query(xy, 2)[0][:, 1]
prow, pcol = ((NEAR - xy[:, 1]) / (2 * NEAR) * 8192).astype(int), ((xy[:, 0] + NEAR) / (2 * NEAR) * 8192).astype(int)
sm_im = np.stack([ndi.uniform_filter(near_im[..., k], 9) for k in range(3)], -1)
tc = sm_im[prow, pcol].astype(np.float32) / 255
# drop tall things that are not plants (unmodelled roofs, stacked goods, vehicles): grey in the photo
exg = (2 * tc[:, 1] - tc[:, 0] - tc[:, 2]) / np.maximum(tc.sum(1), 1e-3)
plant = (exg > 0.035) | (hT > 15) | ((d < 5) & (hT > 11) & (tc.mean(1) < 0.3))
xy, hT, j, i, d, tc = xy[plant], hT[plant], j[plant], i[plant], d[plant], tc[plant]; log('non-plants dropped', (~plant).sum())
gz = ground[j, i] - 673.599 - drop(xy[:, 0], xy[:, 1])
lum = tc.mean(1); conifer = (lum < np.percentile(lum, 62)) & (hT > 10)
np.savez(f'{out}/trees.npz', xyz=np.column_stack([xy, gz]).astype(np.float32), h=hT.astype(np.float32), nn=d.astype(np.float32),
         col=tc, conifer=conifer)
np.savez(f'{out}/heights.npz', Z=Znear.astype(np.float32), R=NEAR, chm=chm.astype(np.float32), cell=cell)
log('trees', len(hT), 'conifers', conifer.sum(), 'h pct', np.percentile(hT, [5, 50, 95]).round(1))
