"""swissBUILDINGS3D 'Building_solid' -> npz of triangles, one id per building.
Needs GDAL (python3-gdal). Made data/buildings_langnau.npz; only needed again for another place or release.

  read_buildings.py FILE.gdb OUT.npz E0 N0 RADIUS_M        (LV95 centre; triangles are stored in cm from it)"""
import sys, numpy as np
from osgeo import ogr
ogr.UseExceptions()
gdb, out, E0, N0, R = sys.argv[1], sys.argv[2], *map(float, sys.argv[3:6])
ds = ogr.Open(gdb)  # keep a reference: the layer dies with it
lyr = ds.GetLayerByName('Building_solid')
T, I, kinds, seen = [], [], [], set()
for f in lyr:
    u = f.GetField('UUID')
    if u in seen: continue
    seen.add(u); g = f.GetGeometryRef(); tr = []
    if g is None: continue
    e = g.GetEnvelope()
    if e[1] < E0 - R or e[0] > E0 + R or e[3] < N0 - R or e[2] > N0 + R: continue
    for i in range(g.GetGeometryCount()):
        p = g.GetGeometryRef(i).GetGeometryRef(0).GetPoints()
        if len(p) >= 4: tr.append(p[:3])
    if tr:
        T += tr; I += [len(kinds)] * len(tr); kinds.append(f.GetField('OBJEKTART'))
o = np.array([E0, N0, 673.0])
np.savez_compressed(out, tris=np.round((np.array(T) - o) * 100).astype(np.int32), bid=np.array(I, np.uint16), kind=np.array(kinds), origin=o)
print(len(kinds), 'buildings', len(T), 'triangles', sorted(set(kinds)))
