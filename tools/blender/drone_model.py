"""Procedural quadcopter model for the Blender views (an original X-frame survey quad, ~0.5 m motor
to motor, the size class of PX4's x500). Used by render_replay.py and render_cutouts.py.

  import drone_model; obj = drone_model.build(name='drone_1', accent=(r, g, b, 1))

Returns the root empty; children: body, arms, motors, props (named 'prop_*', spun by the replay),
skids, gimbal camera, GPS mast. Units: metres, +X forward, +Z up.
"""
import math
import bpy
import bmesh


def _mat(name, color, metal=0.0, rough=0.5, emit=None):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = color
    b.inputs['Metallic'].default_value = metal
    b.inputs['Roughness'].default_value = rough
    if emit:
        b.inputs['Emission Color'].default_value = emit
        b.inputs['Emission Strength'].default_value = 6.0
    return m


def _obj(name, mesh, mat, parent, loc=(0, 0, 0), rot=(0, 0, 0)):
    o = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(o)
    o.data.materials.append(mat)
    o.parent = parent
    o.location = loc
    o.rotation_euler = rot
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def _mesh(name, fn):
    bm = bmesh.new()
    fn(bm)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return me


def _rounded_box(sx, sy, sz, bevel, segs=4):
    def f(bm):
        bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            v.co.x *= sx; v.co.y *= sy; v.co.z *= sz
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=segs, affect='EDGES', profile=0.5)
    return f


def _cyl(r, h, n=32, r2=None):
    def f(bm):
        bmesh.ops.create_cone(bm, cap_ends=True, segments=n, radius1=r, radius2=r if r2 is None else r2, depth=h)
    return f


def _blade(length, chord, pitch_deg=12):
    """Two-blade propeller, tapered, slightly twisted."""
    def f(bm):
        for s in (1, -1):
            n = 10
            prev = None
            for i in range(n + 1):
                t = i / n
                x = s * (0.012 + t * length)
                c = chord * (1.0 - 0.55 * t) * (0.6 + 0.4 * math.sin(math.pi * min(1, t * 1.6)))
                a = math.radians(pitch_deg * (1 - 0.5 * t)) * s
                dy, dz = c / 2 * math.cos(a), c / 2 * math.sin(a)
                v1 = bm.verts.new((x, -dy, -dz)); v2 = bm.verts.new((x, dy, dz))
                if prev:
                    bm.faces.new((prev[0], prev[1], v2, v1) if s > 0 else (prev[1], prev[0], v1, v2))
                prev = (v1, v2)
    return f


def build(name='drone', accent=(0.30, 0.72, 1.0, 1.0), props_blur=False):
    root = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(root)
    root.empty_display_size = 0.3

    shell = _mat('drone_shell', (0.82, 0.83, 0.85, 1), rough=0.32)            # light grey shell
    carbon = _mat('drone_carbon', (0.035, 0.037, 0.04, 1), rough=0.38, metal=0.2)
    metal = _mat('drone_metal', (0.55, 0.56, 0.58, 1), metal=1.0, rough=0.28)
    glass = _mat('drone_lens', (0.01, 0.01, 0.012, 1), rough=0.05)
    acc = _mat(f'{name}_accent', accent, rough=0.35, emit=accent)
    prop = _mat('drone_prop', (0.05, 0.05, 0.055, 1), rough=0.45)

    # body: carbon base plate + light shell on top, nose slightly longer
    _obj(f'{name}_plate', _mesh('plate', _rounded_box(0.20, 0.13, 0.012, 0.005)), carbon, root, (0, 0, 0.0))
    _obj(f'{name}_shell', _mesh('shell', _rounded_box(0.17, 0.105, 0.05, 0.022, 5)), shell, root, (0.008, 0, 0.032))
    _obj(f'{name}_belly', _mesh('belly', _rounded_box(0.13, 0.085, 0.03, 0.01)), carbon, root, (0, 0, -0.02))
    # accent stripe (drone colour, glowing slightly) and status LEDs
    _obj(f'{name}_stripe', _mesh('stripe', _rounded_box(0.172, 0.02, 0.052, 0.008)), acc, root, (0.008, 0, 0.034))
    # GPS mast
    _obj(f'{name}_mast', _mesh('mast', _cyl(0.004, 0.07, 12)), carbon, root, (-0.05, 0, 0.09))
    _obj(f'{name}_gps', _mesh('gps', _cyl(0.028, 0.012, 32)), shell, root, (-0.05, 0, 0.128))

    # arms (X), motors, props
    R = 0.25                                       # centre to motor
    for i, ang in enumerate((45, 135, 225, 315)):
        a = math.radians(ang)
        cx, cy = R * math.cos(a), R * math.sin(a)
        arm = _obj(f'{name}_arm{i}', _mesh('arm', _cyl(0.0085, R - 0.05, 16)), carbon, root,
                   (cx / 2 * 1.1, cy / 2 * 1.1, 0.004), (0, math.pi / 2, a))
        _obj(f'{name}_motorbase{i}', _mesh('mbase', _cyl(0.018, 0.012, 24)), carbon, root, (cx, cy, 0.008))
        _obj(f'{name}_motor{i}', _mesh('motor', _cyl(0.022, 0.026, 32, 0.02)), metal, root, (cx, cy, 0.027))
        _obj(f'{name}_cap{i}', _mesh('cap', _cyl(0.008, 0.012, 16)), acc if i < 2 else carbon, root, (cx, cy, 0.046))
        p = _obj(f'{name}_prop_{i}', _mesh('blade', _blade(0.115, 0.03)), prop, root, (cx, cy, 0.044),
                 (0, 0, math.radians(20 + 50 * i)))
        p['spin'] = 1 if i in (0, 2) else -1
        # motor LED under the arm tip: front = accent, rear = white (orientation cue)
        _obj(f'{name}_led{i}', _mesh('led', _cyl(0.006, 0.004, 12)), acc if math.cos(a) > 0 else shell, root, (cx * 0.86, cy * 0.86, -0.008))

    # landing skids: two legs per side and a rail
    for s in (1, -1):
        for x in (0.06, -0.06):
            _obj(f'{name}_leg', _mesh('leg', _cyl(0.005, 0.12, 12)), carbon, root, (x, s * 0.075, -0.075), (s * math.radians(18), 0, 0))
        _obj(f'{name}_skid', _mesh('skid', _cyl(0.006, 0.22, 12)), carbon, root, (0, s * 0.094, -0.132), (0, math.pi / 2, 0))

    # gimbal camera under the nose
    _obj(f'{name}_gimbal', _mesh('gimbal', _rounded_box(0.035, 0.05, 0.03, 0.01)), carbon, root, (0.09, 0, -0.04))
    _obj(f'{name}_cam', _mesh('cam', _rounded_box(0.04, 0.042, 0.036, 0.012)), shell, root, (0.1, 0, -0.07))
    _obj(f'{name}_lens', _mesh('lens', _cyl(0.013, 0.012, 24)), glass, root, (0.122, 0, -0.07), (0, math.pi / 2, 0))
    return root
