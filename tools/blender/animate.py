"""Key the drones, propellers and camera on every video frame.  python animate.py IN.blend WORLD TRACKS OUT.blend"""
import math, os, sys
import bpy
import numpy as np
from mathutils import Matrix
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shots import Film


def key(idb, path, vals, const=False):
    """vals: frames x components, first video frame = Blender frame 1."""
    vals = np.asarray(vals, np.float32); vals = vals.reshape(len(vals), -1); fr = np.arange(1, len(vals) + 1, dtype=np.float32)
    if not idb.animation_data: idb.animation_data_create()
    ad = idb.animation_data
    if not ad.action:
        ad.action = bpy.data.actions.new(idb.name)
    for i in range(vals.shape[1]):
        fc = ad.action.fcurve_ensure_for_datablock(idb, path, index=i)
        fc.keyframe_points.add(len(fr)); fc.keyframe_points.foreach_set('co', np.stack([fr, vals[:, i]], -1).ravel())
        for p in ([] if not const else fc.keyframe_points): p.interpolation = 'CONSTANT'
        if not const: fc.keyframe_points.foreach_set('interpolation', np.full(len(fr), 1, np.int32))
        # cuts: hold the last frame of a shot, so motion blur never smears across a cut
        for c in CUTS: fc.keyframe_points[c].interpolation = 'CONSTANT'
        fc.update()


src, world, tracks, out = (os.path.abspath(p) for p in sys.argv[1:5])
bpy.ops.wm.open_mainfile(filepath=src); sc = bpy.context.scene
F = Film(world, tracks); n = F.n; t = np.array([F.at(f)[2] for f in range(n)]); sc.frame_start, sc.frame_end = 1, n
CUTS = [s['f0'] + s['n'] - 1 for s in F.shots]
for k in range(1, 7):
    root = bpy.data.objects[f'drone_{k}']; key(root, 'location', F.T.pos(k, t)); key(root, 'rotation_euler', F.T.euler(k, t))
    s = F.T.spin(k, t); fast = s > 0.45
    turn = np.cumsum(np.where(fast, 0.83, 0.06 + s * 1.1) * (s > 0))           # radians per video frame: what a camera would alias to
    for i in range(4):
        p, d = bpy.data.objects[f'drone_{k}_prop_{i}'], bpy.data.objects[f'drone_{k}_disc_{i}']; a = p['spin'] * turn + math.radians(20 + 50 * i)
        for o in (p, d): key(o, 'rotation_euler', np.stack([0 * a, 0 * a, a], -1))
        key(p, 'hide_render', fast, True); key(d, 'hide_render', ~fast, True); key(p, 'hide_viewport', fast, True); key(d, 'hide_viewport', ~fast, True)
C = [F.camera(f) for f in range(n)]; cam = sc.camera; cam.rotation_mode = 'QUATERNION'
q = [Matrix(c[1].tolist()).to_quaternion() for c in C]
for a, b in zip(q, q[1:]):
    if a.dot(b) < 0: b.negate()
key(cam, 'location', [c[0] for c in C]); key(cam, 'rotation_quaternion', [list(v) for v in q]); key(cam.data, 'lens', [c[2] for c in C])
key(cam.data, 'dof.use_dof', [c[3] is not None for c in C], True); key(cam.data, 'dof.focus_distance', [c[3] or 100 for c in C]); cam.data.dof.aperture_fstop = 1.4
for s in F.shots: sc.timeline_markers.new(s['name'], frame=s['f0'] + 1)
sc.render.use_motion_blur = True; sc.render.motion_blur_shutter = 0.4; sc.render.motion_blur_position = 'START'
bpy.ops.file.make_paths_absolute(); bpy.ops.wm.save_as_mainfile(filepath=out)
print('frames', n, 'seconds', n / 24); [print(s['name'], s['f0'], s['n'], f"x{s['speed']:.1f}") for s in F.shots]
