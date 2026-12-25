"""Download what the Blender replay needs (about 1 GB):  python fetch_data.py GEO_DIR ASSETS_DIR

  swisstopo   terrain 2 m and imagery 2 m for 9x9 km; imagery 10 cm and the 0.5 m surface model
              (trees included) for the central 3x3 km
  AWS terrain tiles (Terrarium) for the mountains on the horizon
  Poly Haven  one sky panorama (CC0)
Finished files are kept, so it can be run again after an interruption."""
import json, math, os, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
geo, assets = sys.argv[1:3]
STAC = 'https://data.geo.admin.ch/api/stac/v0.9'
UA = {'User-Agent': 'swarmsim-world-builder/0.1 (research simulator)'}
WIDE, NEAR = '7.729,46.897,7.844,46.977', '7.7705,46.9255,7.8022,46.9480'


def get(u):
    for k in range(4):
        try:
            return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=600).read()
        except Exception as e:
            err = e
    raise err


def save(job):
    u, p = job
    if not (os.path.exists(p) and os.path.getsize(p)):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        d = get(u)
        with open(p + '.part', 'wb') as f: f.write(d)
        os.replace(p + '.part', p)
    return os.path.getsize(p)


def tiles(coll, bbox, tag, sub):
    """newest item of every 1 km tile"""
    u = f'{STAC}/collections/{coll}/items?bbox={bbox}&limit=100'; best = {}
    while u:
        d = json.loads(get(u))
        for it in d['features']:
            t = it['id'].rsplit('_', 1)[-1]
            if t not in best or it['id'] > best[t]['id']: best[t] = it
        u = next((l['href'] for l in d.get('links', []) if l.get('rel') == 'next'), None)
    return [(next(v['href'] for k, v in it['assets'].items() if k.endswith('.tif') and tag in k), f'{geo}/{sub}/{t}.tif') for t, it in best.items()]


jobs = tiles('ch.swisstopo.swissalti3d', WIDE, '_2_', 'dem') + tiles('ch.swisstopo.swissimage-dop10', WIDE, '_2_', 'ortho')
jobs += tiles('ch.swisstopo.swissimage-dop10', NEAR, '_0.1_', 'ortho10') + tiles('ch.swisstopo.swisssurface3d-raster', NEAR, '_0.5_', 'dsm')
z = 10
def xy(lat, lon):
    n = 2 ** z; return int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
(x0, y0), (x1, y1) = xy(47.6, 6.9), xy(46.2, 8.75)
jobs += [(f'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png', f'{geo}/far/{z}_{x}_{y}.png') for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
sky = 'kloofendal_48d_partly_cloudy_puresky'
jobs.append((f'https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/4k/{sky}_4k.hdr', f'{assets}/{sky}.hdr'))
print(len(jobs), 'files', flush=True)
with ThreadPoolExecutor(8) as ex: print('done,', round(sum(ex.map(save, jobs)) / 1e6), 'MB')
