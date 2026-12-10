#!/usr/bin/env python3
"""Download the raw geodata a world needs into data/<world>/raw/ (git-ignored).

  tools/fetch_world_data.py langnau [--margin 600]

Sources (licences quoted in docs/DECISIONS.md "Data sources and licences"):
  swisstopo STAC API https://data.geo.admin.ch/api/stac/v0.9  (swissALTI3D, SWISSIMAGE, swissBUILDINGS3D)
  OpenStreetMap via the Overpass API                         (roads, trees, forest, power, poles)
Files already present are not downloaded again. Writes data/<world>/raw/manifest.json.
"""
import argparse, json, os, sys, time, urllib.parse, urllib.request
import yaml
from pyproj import Transformer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAC = 'https://data.geo.admin.ch/api/stac/v0.9'
UA = {'User-Agent': 'swarmsim-world-builder/0.1 (research simulator)'}


def get_json(url, data=None):
    req = urllib.request.Request(url, data=data, headers=UA)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.load(r)
        except Exception as e:  # network hiccup: back off and retry
            if attempt == 3:
                raise
            print(f'  retry {url[:80]}: {e}', file=sys.stderr)
            time.sleep(2 ** attempt * 3)


def download(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return False
    tmp = path + '.part'
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=600) as r, open(tmp, 'wb') as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    os.replace(tmp, path)
    return True


def stac_items(collection, bbox_wgs):
    url = f'{STAC}/collections/{collection}/items?bbox={",".join(f"{v:.6f}" for v in bbox_wgs)}&limit=100'
    items = []
    while url:
        d = get_json(url)
        items += d['features']
        url = next((l['href'] for l in d.get('links', []) if l.get('rel') == 'next'), None)
    return items


def newest_per_tile(items, tile_of):
    """Several survey years cover the same tile; keep the newest of each."""
    best = {}
    for it in items:
        t = tile_of(it['id'])
        if t not in best or it['id'] > best[t]['id']:
            best[t] = it
    return list(best.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('world')
    ap.add_argument('--margin', type=float, default=600.0,
                    help='metres added around the square (room to re-frame the centre)')
    a = ap.parse_args()
    w = yaml.safe_load(open(os.path.join(REPO, 'worlds', f'{a.world}.yaml')))
    raw = os.path.join(REPO, 'data', a.world, 'raw')
    os.makedirs(raw, exist_ok=True)

    to_lv95 = Transformer.from_crs(4326, 2056, always_xy=True)
    to_wgs = Transformer.from_crs(2056, 4326, always_xy=True)
    e0, n0 = to_lv95.transform(w['anchor']['lon'], w['anchor']['lat'])
    h = w['size_m'] / 2 + a.margin
    E1, N1, E2, N2 = e0 - h, n0 - h, e0 + h, n0 + h
    lon1, lat1 = to_wgs.transform(E1, N1)
    lon2, lat2 = to_wgs.transform(E2, N2)
    bbox = (min(lon1, lon2), min(lat1, lat2), max(lon1, lon2), max(lat1, lat2))
    print(f'area LV95 E {E1:.0f}..{E2:.0f} N {N1:.0f}..{N2:.0f}  ({2*h:.0f} m square)')
    manifest = {'world': a.world, 'lv95_bbox': [E1, N1, E2, N2], 'wgs84_bbox': bbox,
                'fetched_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'files': []}

    def tile_key(item_id):              # ..._2626-1198 -> '2626-1198'
        return item_id.rsplit('_', 1)[-1]

    def in_area(key):
        e, n = (int(v) * 1000 for v in key.split('-'))
        return e < E2 and e + 1000 > E1 and n < N2 and n + 1000 > N1

    for layer in ('dem', 'orthophoto'):
        cfg = w['data'][layer]
        sub = os.path.join(raw, layer); os.makedirs(sub, exist_ok=True)
        items = [i for i in newest_per_tile(stac_items(cfg['collection'], bbox), tile_key)
                 if in_area(tile_key(i['id']))]
        gsd = str(cfg['gsd_m'])
        n_new = 0
        for it in sorted(items, key=lambda i: i['id']):
            asset = next(v for k, v in it['assets'].items()
                         if k.endswith('.tif') and f'_{gsd}_' in k)
            path = os.path.join(sub, os.path.basename(asset['href']))
            n_new += download(asset['href'], path)
            manifest['files'].append({'layer': layer, 'item': it['id'], 'url': asset['href'],
                                      'path': os.path.relpath(path, REPO)})
        print(f'{layer}: {len(items)} tiles ({n_new} downloaded)')

    cfg = w['data']['buildings']
    sub = os.path.join(raw, 'buildings'); os.makedirs(sub, exist_ok=True)
    items = stac_items(cfg['collection'], bbox)
    sheets = {}
    for it in items:                     # per map sheet (e.g. 1168-32), newest release with gdb
        sheet = it['id'].rsplit('_', 1)[-1]
        if '-' not in sheet:
            continue                     # whole-country releases: too large, skip
        if any(k.endswith('.gdb.zip') for k in it['assets']):
            if sheet not in sheets or it['id'] > sheets[sheet]['id']:
                sheets[sheet] = it
    for sheet, it in sorted(sheets.items()):
        asset = next(v for k, v in it['assets'].items() if k.endswith('.gdb.zip'))
        path = os.path.join(sub, os.path.basename(asset['href']))
        new = download(asset['href'], path)
        manifest['files'].append({'layer': 'buildings', 'item': it['id'], 'url': asset['href'],
                                  'path': os.path.relpath(path, REPO)})
        print(f'buildings: sheet {sheet} {it["id"]} ({"downloaded" if new else "cached"})')

    osm_path = os.path.join(raw, 'osm.json')
    if not os.path.exists(osm_path):
        s, wv, n, ev = bbox[1], bbox[0], bbox[3], bbox[2]
        q = f"""[out:json][timeout:180];
(
  way["highway"]({s},{wv},{n},{ev});
  way["railway"]({s},{wv},{n},{ev});
  way["waterway"]({s},{wv},{n},{ev});
  way["power"]({s},{wv},{n},{ev});
  node["power"]({s},{wv},{n},{ev});
  node["natural"="tree"]({s},{wv},{n},{ev});
  way["natural"="tree_row"]({s},{wv},{n},{ev});
  way["natural"="wood"]({s},{wv},{n},{ev});
  way["landuse"="forest"]({s},{wv},{n},{ev});
  relation["natural"="wood"]({s},{wv},{n},{ev});
  relation["landuse"="forest"]({s},{wv},{n},{ev});
  node["highway"="street_lamp"]({s},{wv},{n},{ev});
);
out body; >; out skel qt;"""
        d = get_json(w['data']['osm']['overpass'],
                     data=urllib.parse.urlencode({'data': q}).encode())
        json.dump(d, open(osm_path, 'w'))
        print(f'osm: {len(d["elements"])} elements (downloaded)')
    else:
        print('osm: cached')
    manifest['files'].append({'layer': 'osm', 'url': w['data']['osm']['overpass'],
                              'path': os.path.relpath(osm_path, REPO)})
    json.dump(manifest, open(os.path.join(raw, 'manifest.json'), 'w'), indent=1)


if __name__ == '__main__':
    main()
