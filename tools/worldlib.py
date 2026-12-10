"""Shared helpers for the world tools: config, coordinates, DEM sampling, OSM parsing.

Coordinate frames
  WGS84 lat/lon            what Gazebo's NavSat and PX4 report
  LV95 (EPSG:2056) E/N     the swisstopo data; heights LHN95 (~ metres above sea level)
  local ENU x/y/z          Gazebo world frame: metres east/north/up of the anchor, on the plane
                           tangent to the WGS84 ellipsoid at the anchor (exactly what gz-math's
                           SphericalCoordinates uses, via ECEF), z = 0 at the anchor's altitude.
Heights: the DEM's orthometric height is used as Gazebo's 'elevation' (D-026): PX4's gz bridge
reports that number as both MSL and ellipsoid altitude, so the ~49 m geoid offset is not modelled.
"""
import glob, json, os
import numpy as np
import yaml
from pyproj import Transformer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A_WGS, F_WGS = 6378137.0, 1 / 298.257223563
E2_WGS = F_WGS * (2 - F_WGS)
_to_lv95 = Transformer.from_crs(4326, 2056, always_xy=True)
_to_wgs = Transformer.from_crs(2056, 4326, always_xy=True)


def load_world(name):
    path = os.path.join(REPO, 'worlds', f'{name}.yaml')
    w = yaml.safe_load(open(path))
    w['_dir_data'] = os.path.join(REPO, 'data', name)
    w['_dir_gen'] = os.path.join(REPO, 'worlds', 'generated', name)
    return w


def wgs_to_lv95(lon, lat):
    return _to_lv95.transform(lon, lat)


def lv95_to_wgs(e, n):
    return _to_wgs.transform(e, n)          # -> lon, lat


def geodetic_to_ecef(lat, lon, h):
    lat, lon = np.radians(lat), np.radians(lon)
    n = A_WGS / np.sqrt(1 - E2_WGS * np.sin(lat) ** 2)
    return ((n + h) * np.cos(lat) * np.cos(lon), (n + h) * np.cos(lat) * np.sin(lon),
            (n * (1 - E2_WGS) + h) * np.sin(lat))


def ecef_to_geodetic(x, y, z):
    lon = np.arctan2(y, x)
    p = np.hypot(x, y)
    lat = np.arctan2(z, p * (1 - E2_WGS))
    for _ in range(6):
        n = A_WGS / np.sqrt(1 - E2_WGS * np.sin(lat) ** 2)
        h = p / np.cos(lat) - n
        lat = np.arctan2(z, p * (1 - E2_WGS * n / (n + h)))
    n = A_WGS / np.sqrt(1 - E2_WGS * np.sin(lat) ** 2)
    h = p / np.cos(lat) - n
    return np.degrees(lat), np.degrees(lon), h


class Frame:
    """ENU tangent frame at the anchor (lat0, lon0, alt0)."""

    def __init__(self, lat0, lon0, alt0):
        self.lat0, self.lon0, self.alt0 = lat0, lon0, alt0
        self.o = np.array(geodetic_to_ecef(lat0, lon0, alt0))
        la, lo = np.radians(lat0), np.radians(lon0)
        self.R = np.array([[-np.sin(lo), np.cos(lo), 0],
                           [-np.sin(la) * np.cos(lo), -np.sin(la) * np.sin(lo), np.cos(la)],
                           [np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)]])

    def to_local(self, lat, lon, h):
        d = np.stack(geodetic_to_ecef(np.asarray(lat, float), np.asarray(lon, float),
                                      np.asarray(h, float)), -1) - self.o
        enu = d @ self.R.T
        return enu[..., 0], enu[..., 1], enu[..., 2]

    def to_geodetic(self, x, y, z):
        enu = np.stack([np.asarray(x, float), np.asarray(y, float), np.asarray(z, float)], -1)
        ecef = enu @ self.R + self.o
        return ecef_to_geodetic(ecef[..., 0], ecef[..., 1], ecef[..., 2])

    def lv95_to_local(self, e, n, h):
        lon, lat = lv95_to_wgs(np.asarray(e, float), np.asarray(n, float))
        return self.to_local(lat, lon, h)

    def local_to_lv95(self, x, y, z=0.0):
        lat, lon, _ = self.to_geodetic(x, y, np.broadcast_to(z, np.shape(x)))
        return wgs_to_lv95(lon, lat)


class Raster:
    """A mosaic of the downloaded GeoTIFF tiles (LV95), sampled bilinearly."""

    def __init__(self, folder):
        import rasterio
        from rasterio.merge import merge
        srcs = [rasterio.open(p) for p in sorted(glob.glob(os.path.join(folder, '*.tif')))]
        if not srcs:
            raise SystemExit(f'no tiles in {folder}: run tools/fetch_world_data.py first')
        self.data, self.transform = merge(srcs)
        self.nodata = srcs[0].nodata
        for s in srcs:
            s.close()
        self.res = self.transform.a
        self.e0, self.n0 = self.transform.c, self.transform.f   # upper-left corner

    def sample(self, e, n, band=0, order=1):
        from scipy.ndimage import map_coordinates
        col = (np.asarray(e) - self.e0) / self.res - 0.5
        row = (self.n0 - np.asarray(n)) / self.res - 0.5
        out = map_coordinates(self.data[band].astype(np.float64), [row.ravel(), col.ravel()],
                              order=order, mode='nearest')
        return out.reshape(np.shape(e))


def anchor_frame(w, dem):
    a = w['anchor']
    e, n = wgs_to_lv95(a['lon'], a['lat'])
    alt = float(dem.sample(np.array(e), np.array(n))) if a.get('alt', 'dem') == 'dem' else float(a['alt'])
    return Frame(a['lat'], a['lon'], alt)


def load_osm(w):
    d = json.load(open(os.path.join(w['_dir_data'], 'raw', 'osm.json')))
    nodes, ways, rels = {}, [], []
    for el in d['elements']:
        if el['type'] == 'node':
            if el['id'] not in nodes or el.get('tags'):
                nodes[el['id']] = el
        elif el['type'] == 'way':
            ways.append(el)
        else:
            rels.append(el)
    way_by_id = {w_['id']: w_ for w_ in ways}
    return nodes, ways, rels, way_by_id


def way_lv95(way, nodes):
    pts = [nodes[i] for i in way.get('nodes', []) if i in nodes]
    if len(pts) < 2:
        return None
    e, n = wgs_to_lv95(np.array([p['lon'] for p in pts]), np.array([p['lat'] for p in pts]))
    return np.column_stack([e, n])


def load_buildings(w):
    """swissBUILDINGS3D 3.0 'Building_solid' (closed TIN per building, real roofs), all sheets.
    Cached in data/<world>/buildings.pkl. Each: tris (k,3,3) LV95 E,N,H; footprint (shapely,
    LV95); ground, roof_min, roof_max (m a.s.l.); kind (OBJEKTART)."""
    import pickle, zipfile
    from osgeo import ogr
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    cache = os.path.join(w['_dir_data'], 'buildings.pkl')
    if os.path.exists(cache):
        return pickle.load(open(cache, 'rb'))
    folder = os.path.join(w['_dir_data'], 'raw', 'buildings')
    out_dir = os.path.join(folder, 'unzipped')
    for z in glob.glob(os.path.join(folder, '*.gdb.zip')):
        zipfile.ZipFile(z).extractall(out_dir)
    seen, res = set(), []
    for gdb in sorted(glob.glob(os.path.join(out_dir, '*.gdb'))):
        ds = ogr.Open(gdb)
        lyr = ds.GetLayerByName('Building_solid')
        for f in lyr:
            uid = f.GetField('UUID')
            if uid in seen:                 # buildings on a sheet edge appear on both sheets
                continue
            seen.add(uid)
            g = f.GetGeometryRef()
            tris = []
            for i in range(g.GetGeometryCount()):
                ring = g.GetGeometryRef(i).GetGeometryRef(0)
                p = ring.GetPoints()
                if len(p) >= 4:
                    tris.append(p[:3])
            if not tris:
                continue
            tris = np.array(tris, float)
            polys = [Polygon(t[:, :2]) for t in tris]
            fp = unary_union([p.buffer(0.02) for p in polys if p.area > 1e-4])
            res.append({'uuid': uid, 'kind': f.GetField('OBJEKTART'), 'tris': tris,
                        'footprint': fp.buffer(-0.02),
                        'ground': f.GetField('GELAENDEPUNKT'), 'roof_min': f.GetField('DACH_MIN'),
                        'roof_max': f.GetField('DACH_MAX'), 'zmin': float(tris[:, :, 2].min())})
    pickle.dump(res, open(cache, 'wb'))
    return res
