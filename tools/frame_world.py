#!/usr/bin/env python3
"""Pick the world's centre, launch site and survey points from the data, and draw an overview.

  tools/frame_world.py langnau [--write]

Centre: searched within +-600 m of the YAML anchor (50 m steps) for the square whose 50 m cells
are ~40 % built-up (urban block + countryside) with the most relief; small penalty for moving.
Survey points: a road junction in town, a corner of the largest building, the highest ground.
Launch site: the flattest open cell (no building, forest or road within 25 m) near the centre.
--write puts the result into worlds/<name>.yaml (anchor, launch_site, survey_points).
Overview image: data/<name>/overview.png.
"""
import argparse, json, os, re, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import worldlib as wl
from shapely.geometry import Point, Polygon, LineString
from shapely.ops import unary_union
from shapely import prepared

ROAD_TYPES = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified',
              'residential', 'living_street', 'service'}


def forest_polys(nodes, ways, rels, way_by_id):
    polys = []
    for w_ in ways:
        t = w_.get('tags', {})
        if t.get('landuse') == 'forest' or t.get('natural') == 'wood':
            c = wl.way_lv95(w_, nodes)
            if c is not None and len(c) >= 4:
                polys.append(Polygon(c).buffer(0))
    for r in rels:
        t = r.get('tags', {})
        if t.get('landuse') == 'forest' or t.get('natural') == 'wood':
            outer = [wl.way_lv95(way_by_id[m['ref']], nodes) for m in r['members']
                     if m['type'] == 'way' and m.get('role') == 'outer' and m['ref'] in way_by_id]
            inner = [wl.way_lv95(way_by_id[m['ref']], nodes) for m in r['members']
                     if m['type'] == 'way' and m.get('role') == 'inner' and m['ref'] in way_by_id]
            from shapely.ops import polygonize
            o = unary_union(list(polygonize([LineString(c) for c in outer if c is not None])))
            i = unary_union(list(polygonize([LineString(c) for c in inner if c is not None])))
            if not o.is_empty:
                polys.append(o.difference(i))
    return unary_union(polys) if polys else Polygon()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('world')
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args()
    w = wl.load_world(a.world)
    dem = wl.Raster(os.path.join(w['_dir_data'], 'raw', 'dem'))
    blds = wl.load_buildings(w)
    nodes, ways, rels, way_by_id = wl.load_osm(w)
    forest = forest_polys(nodes, ways, rels, way_by_id)
    roads = [(w_, wl.way_lv95(w_, nodes)) for w_ in ways
             if w_.get('tags', {}).get('highway') in ROAD_TYPES]
    roads = [(w_, c) for w_, c in roads if c is not None]
    road_union = unary_union([LineString(c) for _, c in roads])
    rail_water = [wl.way_lv95(w_, nodes) for w_ in ways
                  if w_.get('tags', {}).get('railway') or w_.get('tags', {}).get('waterway')]
    rail_water = unary_union([LineString(c) for c in rail_water if c is not None])
    print(f'{len(blds)} buildings, {len(roads)} road ways, forest {forest.area/1e6:.2f} km2')

    # built-up mask on a 50 m grid over the fetched area
    E1, N1, E2, N2 = json.load(open(os.path.join(w['_dir_data'], 'raw', 'manifest.json')))['lv95_bbox']
    cell = 50.0
    ne, nn = int((E2 - E1) // cell), int((N2 - N1) // cell)
    cover = np.zeros((nn, ne))
    for b in blds:
        c = b['footprint'].centroid
        i, j = int((c.y - N1) // cell), int((c.x - E1) // cell)
        if 0 <= i < nn and 0 <= j < ne:
            cover[i, j] += b['footprint'].area
    urban = cover / cell ** 2 > 0.08
    e0, n0 = wl.wgs_to_lv95(w['anchor']['lon'], w['anchor']['lat'])
    half = w['size_m'] / 2
    best = None
    for de in np.arange(-600, 601, 50):
        for dn in np.arange(-600, 601, 50):
            ce, cn = e0 + de, n0 + dn
            j1, j2 = int((ce - half - E1) // cell), int((ce + half - E1) // cell)
            i1, i2 = int((cn - half - N1) // cell), int((cn + half - N1) // cell)
            if j1 < 0 or i1 < 0 or j2 > ne or i2 > nn:
                continue
            u = urban[i1:i2, j1:j2].mean()
            ee, nnn = np.meshgrid(np.linspace(ce - half, ce + half, 60), np.linspace(cn - half, cn + half, 60))
            hgt = dem.sample(ee, nnn)
            relief = np.percentile(hgt, 98) - np.percentile(hgt, 2)
            score = -abs(u - 0.4) * 2 + relief / 400 - np.hypot(de, dn) / 3000
            if best is None or score > best[0]:
                best = (score, ce, cn, u, relief)
    _, ce, cn, u, relief = best
    lon_c, lat_c = wl.lv95_to_wgs(ce, cn)
    alt_c = float(dem.sample(np.array(ce), np.array(cn)))
    print(f'centre LV95 {ce:.0f} {cn:.0f} = {lat_c:.6f} N {lon_c:.6f} E, ground {alt_c:.1f} m; '
          f'built-up cells {u:.0%}, relief {relief:.0f} m (moved {ce-e0:+.0f} E {cn-n0:+.0f} N)')
    square = Polygon([(ce - half, cn - half), (ce + half, cn - half), (ce + half, cn + half), (ce - half, cn + half)])
    inner = square.buffer(-150)

    # survey 1: road junction (node on >= 3 road segments) in town, nearest the built-up centroid
    uses = {}
    for w_, _ in roads:
        ns = w_['nodes']
        for k, nid in enumerate(ns):
            uses[nid] = uses.get(nid, 0) + (1 if k in (0, len(ns) - 1) else 2)
    town = [b['footprint'].centroid for b in blds if inner.contains(b['footprint'].centroid)]
    tc = np.mean([[p.x, p.y] for p in town], axis=0)
    juncs = []
    for nid, k in uses.items():
        if k >= 3 and nid in nodes:
            e, n = wl.wgs_to_lv95(nodes[nid]['lon'], nodes[nid]['lat'])
            p = Point(e, n)
            if inner.contains(p) and not any(b['footprint'].distance(p) < 6 for b in blds[:0]):
                juncs.append((np.hypot(e - tc[0], n - tc[1]), e, n, nid))
    juncs.sort()
    j = juncs[0]
    # survey 2: the corner of the largest building inside the square (south-west-most vertex)
    big = max((b for b in blds if inner.contains(b['footprint'].centroid)), key=lambda b: b['footprint'].area)
    fp = big['footprint'] if big['footprint'].geom_type == 'Polygon' else max(big['footprint'].geoms, key=lambda g: g.area)
    corner = min(fp.exterior.coords, key=lambda c: c[0] + c[1])
    # survey 3: highest ground in the square, away from buildings
    ee, nnn = np.meshgrid(np.arange(ce - half + 100, ce + half - 100, 4.0), np.arange(cn - half + 100, cn + half - 100, 4.0))
    hgt = dem.sample(ee, nnn)
    gy_, gx_ = np.gradient(hgt, 4.0)
    slope = np.degrees(np.arctan(np.hypot(gx_, gy_)))
    from scipy.ndimage import maximum_filter
    flat = maximum_filter(slope, size=3) < 8.0          # a drone can stand there (x500 tips ~15 deg)
    k = np.argmax(np.where(flat, hgt, -1e9))
    hill = (ee.ravel()[k], nnn.ravel()[k])

    # launch site: flattest open 10 m cell within 350 m of the centre
    bunion = prepared.prep(unary_union([b['footprint'] for b in blds]).buffer(35))
    fprep = prepared.prep(forest.buffer(20))
    rprep = prepared.prep(unary_union([road_union.buffer(15), rail_water.buffer(25)]))
    cand = []
    for x in np.arange(-350, 351, 10.0):
        for y in np.arange(-350, 351, 10.0):
            e, n = ce + x, cn + y
            g = np.linspace(-15, 15, 7)
            gx, gy = np.meshgrid(e + g, n + g)
            hh = dem.sample(gx, gy)
            p = Point(e, n)
            if bunion.contains(p) or fprep.contains(p) or rprep.contains(p):
                continue
            rough = hh.max() - hh.min()
            cand.append((rough + np.hypot(x, y) / 300, rough, e, n))
    cand.sort()
    _, rough, le, ln = cand[0]
    print(f'launch site LV95 {le:.0f} {ln:.0f}: height range {rough:.2f} m over 30x30 m')

    res = {'anchor': {'lat': round(float(lat_c), 6), 'lon': round(float(lon_c), 6)},
           'launch_site': {'e': round(float(le), 1), 'n': round(float(ln), 1)},
           'survey_points': [
               {'name': 'junction', 'what': f'road junction (OSM node {j[3]})', 'e': round(j[1], 2), 'n': round(j[2], 2)},
               {'name': 'building_corner', 'what': f'corner of {big["kind"]} {big["uuid"][1:9]} ({fp.area:.0f} m2)',
                'e': round(corner[0], 2), 'n': round(corner[1], 2)},
               {'name': 'hilltop', 'what': 'highest ground with slope < 8 deg (100 m border)',
                'e': round(float(hill[0]), 2), 'n': round(float(hill[1]), 2)}]}
    for p in res['survey_points']:
        p['dem_m'] = round(float(dem.sample(np.array(p['e']), np.array(p['n']))), 2)
        print(f"  {p['name']:16s} LV95 {p['e']:.1f} {p['n']:.1f}  DEM {p['dem_m']:.2f} m  {p['what']}")

    # overview image
    from PIL import Image, ImageDraw
    px = 2.0
    W, H = int((E2 - E1) / px), int((N2 - N1) / px)
    gx, gy = np.meshgrid(E1 + (np.arange(W) + 0.5) * px, N2 - (np.arange(H) + 0.5) * px)
    z = dem.sample(gx, gy)
    dzdx, dzdy = np.gradient(z, px)
    shade = np.clip((-dzdx * 0.7 + dzdy * 0.7 + 1.2) / np.sqrt(1 + dzdx ** 2 + dzdy ** 2) / 1.6, 0, 1)
    img = Image.fromarray((np.stack([shade] * 3, -1) * 200 + 40).astype(np.uint8))
    d = ImageDraw.Draw(img, 'RGBA')
    T = lambda e, n: ((e - E1) / px, (N2 - n) / px)
    for g in (forest.geoms if hasattr(forest, 'geoms') else [forest]):
        if not g.is_empty:
            d.polygon([T(*c) for c in g.exterior.coords], fill=(30, 120, 40, 90))
    for _, c in roads:
        d.line([T(*p) for p in c], fill=(250, 250, 250, 255), width=2)
    for b in blds:
        f = b['footprint']
        for g in (f.geoms if hasattr(f, 'geoms') else [f]):
            d.polygon([T(*c) for c in g.exterior.coords], fill=(200, 60, 40, 255))
    d.polygon([T(*c) for c in square.exterior.coords], outline=(255, 220, 0, 255), width=4)
    for p in res['survey_points']:
        x, y = T(p['e'], p['n']); d.ellipse([x - 8, y - 8, x + 8, y + 8], outline=(0, 0, 255, 255), width=4)
    x, y = T(le, ln); d.rectangle([x - 8, y - 8, x + 8, y + 8], outline=(255, 0, 255, 255), width=4)
    out = os.path.join(w['_dir_data'], 'overview.png')
    img.save(out)
    print('overview', out)
    json.dump(res, open(os.path.join(w['_dir_data'], 'frame.json'), 'w'), indent=1)

    if a.write:
        path = os.path.join(wl.REPO, 'worlds', f'{a.world}.yaml')
        s = open(path).read()
        s = re.sub(r'anchor: \{lat: [^,]+, lon: [^,]+,', f"anchor: {{lat: {res['anchor']['lat']}, lon: {res['anchor']['lon']},", s)
        s = re.sub(r'launch_site: \{x: [^,]+, y: [^,]+,',
                   f"launch_site: {{e: {res['launch_site']['e']}, n: {res['launch_site']['n']},", s)
        sp = 'survey_points:\n' + ''.join(
            f"  - {{name: {p['name']}, e: {p['e']}, n: {p['n']}, what: \"{p['what']}\"}}\n" for p in res['survey_points'])
        s = re.sub(r'survey_points: auto\n', sp, s)
        open(path, 'w').write(s)
        print('wrote', path)


if __name__ == '__main__':
    main()
