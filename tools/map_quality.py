#!/usr/bin/env python3
"""Score a run's 3D map (map.bt) against the world's ground-truth geometry (Phase 7).

    tools/map_quality.py RUN_DIR [--world langnau] [--mode lite] [--cell 1.0]   prints MAPQ {json}

Truth: every mesh the world was built from (worlds/generated/<world>/<mode>/meshes/*.obj: terrain,
buildings, tree crowns and trunks, roads, rail, poles), rasterised to a top-surface height grid
(DSM) at --cell metres over the mission area. Power wires are left out: a 2 cm wire is not
something a 0.5 m map can hold, and counting it would only add noise. Gazebo's world frame is ENU
at the world anchor, which is also the mission reference, so map and truth share one frame.

Map: the occupied leaves of the ground station's OctoMap (map.bt, read here without the octomap
library: the binary format is two bits per child, see octomap's OcTree::readBinaryNode), each
cell taking the top of its highest occupied voxel.

Formula (cells = grid cells inside the mission area):
  completeness   C = cells with at least one occupied voxel / all cells
  accuracy       A = observed cells whose map top is within tol (1 m, two voxels) of truth
                     / observed cells
  ghosts         G = occupied voxels whose centre is more than tol above the truth surface
                     of their cell / occupied voxels in the area (things that are not there)
  map quality    Q = C * A * (1 - G)              (0..1; 1 = everything seen, nothing wrong)
plus the median and 95th percentile of |map top - truth top| over observed cells.
"""
import argparse
import glob
import json
import math
import os
import struct
import sys

import numpy as np
import yaml

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP = ('wire_',)


def read_bt(path):
    """occupied leaves of an OctoMap .bt file -> (N, 4) array x, y, z, size"""
    with open(path, 'rb') as f:
        if not f.readline().startswith(b'# Octomap OcTree binary file'):
            raise ValueError('not an OctoMap binary file')
        size = res = None
        while True:
            line = f.readline().strip()
            if line.startswith(b'#') or not line:
                continue
            k, _, v = line.partition(b' ')
            if k == b'size':
                size = int(v)
            elif k == b'res':
                res = float(v)
            elif k == b'data':
                break
        data = f.read()
    out = []
    pos = 0
    # iterative depth-first walk; each inner node is 2 bytes in pre-order
    stack = [(0.0, 0.0, 0.0, res * 2 ** 16)]       # centre x, y, z, edge of the node to read
    while stack:
        cx, cy, cz, edge = stack.pop()
        b1, b2 = data[pos], data[pos + 1]
        pos += 2
        inner = []
        for i in range(8):
            bits = (b1 if i < 4 else b2) >> (2 * (i % 4)) & 3
            if not bits:
                continue
            q = edge / 4
            ch = (cx + (q if i & 1 else -q), cy + (q if i & 2 else -q), cz + (q if i & 4 else -q), edge / 2)
            if bits == 2:                      # bit 2i+1 set: occupied leaf
                out.append(ch)
            elif bits == 3:                    # both: has children, read after these 8
                inner.append(ch)
        stack.extend(reversed(inner))          # children are read in order 0..7
    if size is not None and pos != len(data):
        print(f'warning: {len(data) - pos} bytes left after the tree', file=sys.stderr)
    return np.array(out, dtype=np.float64).reshape(-1, 4), res


def load_obj(path):
    v, f = [], []
    for line in open(path):
        if line.startswith('v '):
            v.append(line.split()[1:4])
        elif line.startswith('f '):
            f.append([int(p.split('/')[0]) - 1 for p in line.split()[1:4]])
    return np.array(v, dtype=np.float64).reshape(-1, 3), np.array(f, dtype=np.int64).reshape(-1, 3)


def truth_dsm(mesh_dir, x0, y0, nx, ny, cell):
    """top surface height per cell from every mesh (sampled densely on each triangle)"""
    dsm = np.full((ny, nx), -np.inf)
    for p in sorted(glob.glob(os.path.join(mesh_dir, '*.obj'))):
        if os.path.basename(p).startswith(SKIP):
            continue
        v, f = load_obj(p)
        if not len(f):
            continue
        t = v[f]                                              # (T, 3, 3)
        lo, hi = t[:, :, :2].min(1), t[:, :, :2].max(1)
        keep = (hi[:, 0] >= x0) & (lo[:, 0] <= x0 + nx * cell) & (hi[:, 1] >= y0) & (lo[:, 1] <= y0 + ny * cell)
        t = t[keep]
        if not len(t):
            continue
        edge = np.max(np.linalg.norm(t[:, [1, 2, 0], :2] - t[:, :, :2], axis=2), axis=1)
        n = np.clip(np.ceil(edge / (cell * 0.4)).astype(int), 1, 200)
        for m in np.unique(n):
            tt = t[n == m]
            i, j = np.meshgrid(np.arange(m + 1), np.arange(m + 1))
            ok = i + j <= m
            a, b = i[ok] / m, j[ok] / m                       # barycentric samples
            pts = tt[:, None, 0] + a[None, :, None] * (tt[:, None, 1] - tt[:, None, 0]) \
                + b[None, :, None] * (tt[:, None, 2] - tt[:, None, 0])
            pts = pts.reshape(-1, 3)
            cx = np.floor((pts[:, 0] - x0) / cell).astype(int)
            cy = np.floor((pts[:, 1] - y0) / cell).astype(int)
            s = (cx >= 0) & (cx < nx) & (cy >= 0) & (cy < ny)
            np.maximum.at(dsm, (cy[s], cx[s]), pts[s, 2])
    return dsm


def area_mask(area, x0, y0, nx, ny, cell):
    cxy = np.stack(np.meshgrid(x0 + (np.arange(nx) + 0.5) * cell, y0 + (np.arange(ny) + 0.5) * cell), -1)
    h = math.radians(area.get('heading_deg', 0.0))
    # lanes run along the heading (0 = north); "size" = [along lanes, across lanes]
    along = np.array([math.sin(h), math.cos(h)])
    across = np.array([math.cos(h), -math.sin(h)])
    d = cxy - np.array(area['center'])
    return (np.abs(d @ along) <= area['size'][0] / 2) & (np.abs(d @ across) <= area['size'][1] / 2)


def score(run_dir, world='langnau', mode='lite', cell=1.0, tol=1.0):
    mp = os.path.join(run_dir, 'inputs', 'mission.yaml')
    mission = yaml.safe_load(open(mp))
    area = mission['area']
    r = math.hypot(*area['size']) / 2 + 2
    x0, y0 = area['center'][0] - r, area['center'][1] - r
    nx = ny = int(math.ceil(2 * r / cell))
    inside = area_mask(area, x0, y0, nx, ny, cell)
    dsm = truth_dsm(os.path.join(REPO, 'worlds', 'generated', world, mode, 'meshes'), x0, y0, nx, ny, cell)
    vox, res = read_bt(os.path.join(run_dir, 'map.bt'))
    # leaves bigger than one cell are spread over the cells they cover
    pts = []
    for sz in np.unique(vox[:, 3]):
        v = vox[vox[:, 3] == sz]
        k = max(1, int(round(sz / cell)))
        if k == 1:
            pts.append(v[:, :3] + [0, 0, sz / 2])
        else:
            o = (np.arange(k) + 0.5) * sz / k - sz / 2
            ox, oy = np.meshgrid(o, o)
            pts.append((v[:, None, :3] + np.stack([ox.ravel(), oy.ravel(), np.full(k * k, sz / 2)], -1)[None]).reshape(-1, 3))
    tops = np.concatenate(pts) if pts else np.zeros((0, 3))
    cx = np.floor((tops[:, 0] - x0) / cell).astype(int)
    cy = np.floor((tops[:, 1] - y0) / cell).astype(int)
    s = (cx >= 0) & (cx < nx) & (cy >= 0) & (cy < ny)
    cx, cy, tz = cx[s], cy[s], tops[s, 2]
    s = inside[cy, cx]
    cx, cy, tz = cx[s], cy[s], tz[s]
    top = np.full((ny, nx), -np.inf)
    np.maximum.at(top, (cy, cx), tz)
    seen = inside & np.isfinite(top)
    valid = inside & np.isfinite(dsm)
    err = np.abs(top - dsm)[seen & valid]
    # ghosts: voxel centres (top - half a voxel) more than tol above the truth top of their cell
    ghost = (tz - res / 2) > dsm[cy, cx] + tol
    C = float(seen.sum() / max(1, inside.sum()))
    A = float((err <= tol).mean()) if err.size else 0.0
    G = float(ghost.mean()) if ghost.size else 0.0
    return {'cell_m': cell, 'tol_m': tol, 'voxel_m': res, 'area_cells': int(inside.sum()),
            'truth_cells': int(valid.sum()), 'observed_cells': int(seen.sum()), 'voxels_in_area': int(tz.size),
            'completeness': round(C, 4), 'accuracy': round(A, 4), 'ghosts': round(G, 4),
            'quality': round(C * A * (1 - G), 4),
            'err_median_m': round(float(np.median(err)), 3) if err.size else None,
            'err_p95_m': round(float(np.percentile(err, 95)), 3) if err.size else None}


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('run_dir')
    ap.add_argument('--world', default='langnau')
    ap.add_argument('--mode', default='lite')
    ap.add_argument('--cell', type=float, default=1.0)
    a = ap.parse_args()
    print('MAPQ ' + json.dumps(score(a.run_dir, a.world, a.mode, a.cell)), flush=True)
