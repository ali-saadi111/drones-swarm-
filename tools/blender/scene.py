"""Build the Langnau scene for the mission replay (static world, light, six drones).

  python scene.py WORLD_DIR ASSETS_DIR OUT.blend TRACKS.json      (needs the bpy module, 5.x)

Terrain, imagery, buildings and tree positions/heights are swisstopo measurements prepared by
prep.py. Leaf shapes, wall colours and windows are invented: the data does not contain them."""
import math, os, sys
import bpy
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drone_model
from tracks import PALETTE

SUN_AZ, SUN_EL = 197.0, 43.0            # compass degrees; matches the shadows already in the photos
HAZE = (0.50, 0.68, 0.92)


def srgb(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c) + (1.0,)


def mesh(name, V, F, mat, smooth=True, coll=None):
    me = bpy.data.meshes.new(name); k = F.shape[1]
    me.vertices.add(len(V)); me.vertices.foreach_set('co', V.astype(np.float32).ravel())
    me.loops.add(F.size); me.loops.foreach_set('vertex_index', F.astype(np.int32).ravel())
    me.polygons.add(len(F)); me.polygons.foreach_set('loop_start', np.arange(0, F.size, k, dtype=np.int32))
    me.polygons.foreach_set('use_smooth', np.full(len(F), smooth))
    me.update(calc_edges=True); me.materials.append(mat)
    o = bpy.data.objects.new(name, me); (coll or bpy.context.scene.collection).objects.link(o)
    return o


def attr(me, name, kind, domain, data):
    a = me.attributes.new(name, kind, domain)
    a.data.foreach_set('vector' if 'VECTOR' in kind or kind == 'FLOAT2' else 'color' if 'COLOR' in kind else 'value', data.ravel())


class N:
    """Tiny helper to wire shader nodes."""
    def __init__(self, name):
        self.m = bpy.data.materials.new(name); self.m.use_nodes = True
        self.t = self.m.node_tree; self.t.nodes.clear()

    def __call__(self, kind, inp=None, **props):
        n = self.t.nodes.new(kind)
        for k, v in props.items(): setattr(n, k, v)
        for k, v in (inp or {}).items():
            s = n.inputs[k]
            if isinstance(v, bpy.types.NodeSocket): self.t.links.new(v, s)
            else: s.default_value = v
        return n

    def math(self, op, a, b=0.0, c=0.0, clamp=False):
        n = self('ShaderNodeMath', {0: a, 1: b, 2: c}, operation=op, use_clamp=clamp); return n.outputs[0]

    def mix(self, f, a, b, blend='MIX'):
        n = self.t.nodes.new('ShaderNodeMix'); n.data_type = 'RGBA'; n.blend_type = blend
        for i, v in ((0, f), (6, a), (7, b)):
            if isinstance(v, bpy.types.NodeSocket): self.t.links.new(v, n.inputs[i])
            else: n.inputs[i].default_value = v
        return n.outputs[2]

    def image(self, path, vec, ext='EXTEND', cs='sRGB'):
        im = bpy.data.images.load(path, check_existing=True); im.colorspace_settings.name = cs
        return self('ShaderNodeTexImage', {'Vector': vec}, image=im, extension=ext)

    def finish(self, shader, haze=26000.0):
        """Aerial perspective by distance: cheap, and no volume noise."""
        if haze:
            d = self('ShaderNodeCameraData').outputs['View Distance']
            f = self.math('SUBTRACT', 1.0, self.math('EXPONENT', self.math('MULTIPLY', d, -1.0 / haze)))
            cam = self('ShaderNodeLightPath').outputs['Is Camera Ray']
            e = self('ShaderNodeEmission', {'Color': (*HAZE, 1), 'Strength': 0.92})
            shader = self('ShaderNodeMixShader', {0: self.math('MULTIPLY', f, cam), 1: shader, 2: e.outputs[0]}).outputs[0]
        self.m.cycles.emission_sampling = 'NONE'      # haze glow is not a light source (and 5M emissive triangles are slow)
        self('ShaderNodeOutputMaterial', {'Surface': shader}); return self.m


def photo_colour(n, W, hero=True):
    """The aerial photo at this x, y: 0.34 m pixels, 0.1 m inside the survey block."""
    xyz = n('ShaderNodeSeparateXYZ', {0: n('ShaderNodeNewGeometry').outputs['Position']}).outputs
    def uv(cx, cy, R):
        u = n.math('MULTIPLY_ADD', xyz[0], 0.5 / R, 0.5 - cx * 0.5 / R); v = n.math('MULTIPLY_ADD', xyz[1], 0.5 / R, 0.5 - cy * 0.5 / R)
        return n('ShaderNodeCombineXYZ', {0: u, 1: v}).outputs[0], u, v
    c = n.image(f'{W}/tex_near.jpg', uv(0, 0, 1400.0)[0]).outputs[0]
    if hero:
        vec, u, v = uv(-170.0, 150.0, 205.0)
        e = n.math('MINIMUM', n.math('MINIMUM', u, v), n.math('MINIMUM', n.math('SUBTRACT', 1.0, u), n.math('SUBTRACT', 1.0, v)))
        c = n.mix(n.math('MULTIPLY', e, 30.0, clamp=True), c, n.image(f'{W}/tex_hero.jpg', vec).outputs[0])
    return c, xyz


def grade(n, c, gain=1.0, sat=1.18):
    return n('ShaderNodeHueSaturation', {'Color': c, 'Saturation': sat, 'Value': gain}).outputs[0]


def principled(n, colour, rough=0.9, spec=0.2, **kw):
    return n('ShaderNodeBsdfPrincipled', {'Base Color': colour, 'Roughness': rough, 'Specular IOR Level': spec, **kw}).outputs[0]


def terrain(W):
    n = N('ground'); c, xyz = photo_colour(n, W); c = grade(n, c, 1.08)
    pos = n('ShaderNodeNewGeometry').outputs['Position']; near = n.math('SUBTRACT', 1.0, n.math('DIVIDE', n('ShaderNodeCameraData').outputs['View Distance'], 45.0), clamp=True)
    g1 = n('ShaderNodeTexNoise', {'Vector': pos, 'Scale': 38.0, 'Detail': 4.0, 'Roughness': 0.7}).outputs[0]; g2 = n('ShaderNodeTexNoise', {'Vector': pos, 'Scale': 1.7, 'Detail': 5.0}).outputs[0]
    v = n.math('ADD', n.math('MULTIPLY', g1, 0.9), n.math('MULTIPLY', g2, 0.8)); grain = n.math('ADD', n.math('MULTIPLY', n.math('SUBTRACT', v, 0.93), near), 1.0)
    c = n.mix(1.0, c, n('ShaderNodeCombineColor', {0: grain, 1: grain, 2: grain}).outputs[0], 'MULTIPLY')
    m = n.finish(principled(n, c))
    d = np.load(f'{W}/near.npz'); mesh('terrain_near', d['V'], d['F'], m)
    n = N('ground_mid'); xyz = n('ShaderNodeSeparateXYZ', {0: n('ShaderNodeNewGeometry').outputs['Position']}).outputs
    v = n('ShaderNodeCombineXYZ', {0: n.math('MULTIPLY_ADD', xyz[0], 0.5 / 4200, 0.5), 1: n.math('MULTIPLY_ADD', xyz[1], 0.5 / 4200, 0.5)}).outputs[0]
    m = n.finish(principled(n, grade(n, n.image(f'{W}/tex_mid.jpg', v).outputs[0], 1.08)))
    d = np.load(f'{W}/mid.npz'); mesh('terrain_mid', d['V'], d['F'], m)
    # horizon: no imagery, coloured by height and slope (forest and pasture, rock, snow)
    n = N('ground_far'); g = n('ShaderNodeNewGeometry')
    h = n('ShaderNodeAttribute', attribute_name='msl').outputs['Fac']; nz = n('ShaderNodeSeparateXYZ', {0: g.outputs['Normal']}).outputs[2]
    noise = n('ShaderNodeTexNoise', {'Vector': g.outputs['Position'], 'Scale': 0.0016, 'Detail': 6.0}).outputs[0]
    low = n.mix(n.math('MULTIPLY', n.math('SUBTRACT', noise, 0.44), 9.0, clamp=True), (0.018, 0.035, 0.014, 1), (0.10, 0.16, 0.045, 1))
    hh = n.math('MULTIPLY_ADD', noise, 700.0, n.math('SUBTRACT', h, 350.0))
    rock = n.mix(n.math('MULTIPLY', n.math('SUBTRACT', hh, 1650.0), 1 / 350.0, clamp=True), low, (0.17, 0.16, 0.15, 1))
    snow = n.math('MULTIPLY', n.math('MULTIPLY', n.math('SUBTRACT', hh, 1850.0), 1 / 350.0, clamp=True), n.math('MULTIPLY', n.math('SUBTRACT', nz, 0.5), 5.0, clamp=True))
    m = n.finish(principled(n, n.mix(snow, rock, (0.85, 0.88, 0.93, 1))), haze=48000.0)
    d = np.load(f'{W}/far.npz'); o = mesh('terrain_far', d['V'], d['F'], m); attr(o.data, 'msl', 'FLOAT', 'POINT', d['msl'])


def buildings(W):
    d = np.load(f'{W}/buildings.npz'); P, bid, roof = d['P'], d['bid'], d['roof']
    inside = np.maximum(abs(P[:, 0, 0]), abs(P[:, 0, 1])) < 1390
    # roofs in the photographed square: the photo itself, seen from above (it lines up with the model)
    n = N('roof_photo'); c, xyz = photo_colour(n, W)
    m1 = n.finish(principled(n, grade(n, c, 1.15, 1.25), 0.75, 0.3))
    n = N('roof_plain'); c = n('ShaderNodeAttribute', attribute_name='col').outputs['Color']; m2 = n.finish(principled(n, grade(n, c, 1.2), 0.8))
    for name, sel, m in (('roofs', roof & inside, m1), ('roofs_far', roof & ~inside, m2)):
        q = P[sel]; o = mesh(name, q.reshape(-1, 3), np.arange(3 * len(q)).reshape(-1, 3), m, smooth=False)
        if name == 'roofs_far':
            rgb = d['roofcol'][bid[sel]] ** 2.2
            attr(o.data, 'col', 'FLOAT_COLOR', 'FACE', np.column_stack([rgb, np.ones(len(rgb))]).astype(np.float32))
    # walls: plain render or timber by building, with regular windows (invented)
    n = N('walls'); uv = n('ShaderNodeSeparateXYZ', {0: n('ShaderNodeAttribute', attribute_name='wuv').outputs['Vector']}).outputs
    r = n('ShaderNodeAttribute', attribute_name='rnd').outputs['Fac']
    ramp = n('ShaderNodeValToRGB', {0: r}); ramp.color_ramp.interpolation = 'CONSTANT'
    cols = [(0, '#D8D0BF'), (.2, '#E4DFD5'), (.38, '#CDBE9F'), (.5, '#8A6A4C'), (.62, '#CFC7BC'), (.72, '#6F5540'), (.8, '#DDC48F'), (.9, '#B9BCBC')]
    el = ramp.color_ramp.elements
    while len(el) < len(cols): el.new(0.5)
    for e, (p, h) in zip(el, cols): e.position = p; e.color = srgb(h)
    dirt = n('ShaderNodeTexNoise', {'Vector': n('ShaderNodeNewGeometry').outputs['Position'], 'Scale': 0.35, 'Detail': 5.0}).outputs[0]
    base = n.mix(0.35, ramp.outputs[0], n.mix(dirt, (0.35, 0.33, 0.3, 1), (1, 1, 1, 1)), 'MULTIPLY')
    big = n('ShaderNodeAttribute', attribute_name='big').outputs['Fac']                       # halls and factories: a high strip of glazing
    pu, pv = n.math('ADD', 2.5, n.math('FRACT', n.math('MULTIPLY', r, 17.3))), 2.85
    cu, cv = n.math('ADD', n.math('DIVIDE', uv[0], pu), 0.5), n.math('DIVIDE', uv[1], pv)
    fu, fv = n.math('ABSOLUTE', n.math('SUBTRACT', n.math('FRACT', cu), 0.5)), n.math('FRACT', cv)
    cell = n('ShaderNodeTexWhiteNoise', {'Vector': n('ShaderNodeCombineXYZ', {0: n.math('FLOOR', cu), 1: n.math('FLOOR', cv), 2: n.math('MULTIPLY', r, 999.0)}).outputs[0]}).outputs[0]
    AND = lambda *v: v[0] if len(v) == 1 else n.math('MULTIPLY', v[0], AND(*v[1:]))
    LT = lambda a, b: n.math('LESS_THAN', a, b); GT = lambda a, b: n.math('GREATER_THAN', a, b)
    small = LT(big, 0.5); there = AND(small, LT(cell, 0.80)); high = AND(GT(fv, 0.36), LT(fv, 0.77))
    win = n.math('MAXIMUM', AND(there, LT(fu, 0.145), high), AND(big, GT(uv[1], 3.4), LT(uv[1], 4.6), LT(fu, 0.44), LT(cell, 0.72)))
    frame = AND(there, LT(fu, 0.17), GT(fv, 0.335), LT(fv, 0.795))
    shut = AND(there, GT(fu, 0.18), LT(fu, 0.285), high, GT(n.math('FRACT', n.math('MULTIPLY', r, 7.7)), 0.45))
    sc_ = n('ShaderNodeValToRGB', {0: n.math('FRACT', n.math('MULTIPLY', r, 31.1))}); sc_.color_ramp.interpolation = 'CONSTANT'; e = sc_.color_ramp.elements
    e[0].color = srgb('#3F5B45'); e[1].position = 0.4; e[1].color = srgb('#6B4532'); x = e.new(0.7); x.color = srgb('#7E8488')
    col = n.mix(shut, n.mix(frame, base, (0.62, 0.60, 0.56, 1)), sc_.outputs[0]); col = n.mix(win, col, n.mix(cell, (0.03, 0.04, 0.05, 1), (0.11, 0.13, 0.15, 1)))
    m = n.finish(principled(n, col, n.math('SUBTRACT', 0.85, n.math('MULTIPLY', win, 0.7)), n.math('ADD', 0.2, n.math('MULTIPLY', win, 0.5))))
    sel = ~roof; q = P[sel]; o = mesh('walls', q.reshape(-1, 3), np.arange(3 * len(q)).reshape(-1, 3), m, smooth=False)
    attr(o.data, 'wuv', 'FLOAT_VECTOR', 'CORNER', np.concatenate([d['uv'][sel], np.zeros((len(q), 3, 1), np.float32)], -1).astype(np.float32))
    attr(o.data, 'rnd', 'FLOAT', 'FACE', d['rnd'][bid[sel]])
    q = P[roof]; area = np.bincount(bid[roof], 0.5 * np.linalg.norm(np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]), axis=1), d['rnd'].size)
    attr(o.data, 'big', 'FLOAT', 'FACE', (area > 900)[bid[sel]].astype(np.float32))


def leaves(rng, c, nrm, size, aspect=1.0):
    """Quads at centres c, roughly facing nrm."""
    k = len(c); a = rng.normal(size=(k, 3)); t = np.cross(nrm, a); t /= np.linalg.norm(t, axis=1, keepdims=True)
    b = np.cross(nrm, t); s = (size * rng.uniform(0.7, 1.3, k))[:, None]
    V = np.stack([c - t * s - b * s * aspect, c + t * s - b * s * aspect, c + t * s + b * s * aspect, c - t * s + b * s * aspect], 1)
    return V.reshape(-1, 3)


def tree_models(coll):
    """Unit-height trees: 4 conifers then 4 broadleaf, all leaf geometry, no transparency."""
    def leaf_mat(name, tint, trans):
        n = N(name); c = n('ShaderNodeAttribute', attribute_name='tcol', attribute_type='INSTANCER').outputs['Color']
        v = n('ShaderNodeAttribute', attribute_name='shade').outputs['Fac']
        col = n.mix(1.0, n.mix(0.55, tint, c), n('ShaderNodeCombineColor', {0: v, 1: v, 2: v}).outputs[0], 'MULTIPLY')
        a = n('ShaderNodeBsdfDiffuse', {'Color': col}).outputs[0]; b = n('ShaderNodeBsdfTranslucent', {'Color': n.mix(1.0, col, (1.0, 1.15, 0.5, 1), 'MULTIPLY')}).outputs[0]
        return n.finish(n('ShaderNodeMixShader', {0: trans, 1: a, 2: b}).outputs[0])
    con, leaf = leaf_mat('conifer', (0.055, 0.105, 0.040, 1), 0.2), leaf_mat('broadleaf', (0.20, 0.33, 0.06, 1), 0.38)
    n = N('bark'); bark = n.finish(principled(n, (0.09, 0.065, 0.045, 1)), haze=0)
    def add(name, V, shade, m, r):
        F = np.arange(len(V)).reshape(-1, 4); a = np.linspace(0, 2 * np.pi, 7)[:-1]
        T = np.concatenate([np.stack([rr * np.cos(a), rr * np.sin(a), np.full(6, z)], -1) for rr, z in ((r, -0.05), (r * 0.25, 0.8))])
        TF = np.array([[i, (i + 1) % 6, 6 + (i + 1) % 6, 6 + i] for i in range(6)])
        o = mesh(name, np.vstack([V, T]), np.vstack([F, TF + len(V)]), m, coll=coll); o.data.materials.append(bark)
        mi = np.zeros(len(F) + 6, np.int32); mi[len(F):] = 1; o.data.polygons.foreach_set('material_index', mi)
        attr(o.data, 'shade', 'FLOAT', 'FACE', np.concatenate([shade, np.ones(6)]).astype(np.float32))
    for q in range(4):
        rng = np.random.default_rng(q); k = 1900; z = 1 - rng.uniform(0, 1, k) ** 0.62 * 0.9      # more needles low down
        R = 0.155 * (1 - z) ** 0.85 * (0.78 + 0.3 * np.sin(z * 60 + rng.uniform(0, .6, k))) + 0.004
        f = rng.uniform(0.35, 1.0, k) ** 0.6; a = rng.uniform(0, 2 * np.pi, k); r = R * f * (1 + 0.18 * np.sin(3 * a + q + z * 9))
        c = np.stack([r * np.cos(a), r * np.sin(a), z - r * 0.35], -1)
        nr = np.stack([np.cos(a) * 0.55, np.sin(a) * 0.55, np.ones(k)], -1) + rng.normal(0, 0.28, (k, 3)); nr /= np.linalg.norm(nr, axis=1, keepdims=True)
        add(f'tree_{q}', leaves(rng, c, nr, 0.0065 + 0.0135 * (1 - z), 1.7), 0.35 + 0.95 * f ** 2, con, 0.011)
    for q in range(4):
        rng = np.random.default_rng(10 + q); L = 9
        lc = np.column_stack([rng.normal(0, 0.13, (L, 2)), rng.uniform(0.42, 0.80, L)]); lr = rng.uniform(0.13, 0.21, L)
        k = 2600; w = rng.integers(0, L, k); u = rng.normal(size=(k, 3)); u /= np.linalg.norm(u, axis=1, keepdims=True)
        c = lc[w] + u * (lr[w] * rng.uniform(0.75, 1.05, k))[:, None] * [1, 1, 0.9]
        depth = np.min(np.linalg.norm(c[:, None] - lc[None], axis=2) / lr, axis=1); ok = depth > 0.7
        nr = u + rng.normal(0, 0.45, (k, 3)); nr /= np.linalg.norm(nr, axis=1, keepdims=True)
        c, nr, dd, zz = c[ok], nr[ok], depth[ok], c[ok][:, 2]
        add(f'tree_{4 + q}', leaves(rng, c, nr, 0.019), np.clip(0.25 + 0.75 * (zz - 0.25) / 0.6, 0.3, 1.15) * rng.uniform(0.8, 1.15, len(c)), leaf, 0.016)


def trees(W):
    coll = bpy.data.collections.new('tree_models'); bpy.context.scene.collection.children.link(coll); tree_models(coll)
    d = np.load(f'{W}/trees.npz'); V, h, con, rng = d['xyz'].copy(), d['h'], d['conifer'], np.random.default_rng(3); k = len(h)
    me = bpy.data.meshes.new('tree_points'); me.vertices.add(k); V[:, 2] -= 0.3; me.vertices.foreach_set('co', V.ravel())
    width = np.where(con, 1.25, np.clip(d['nn'] / (0.42 * h), 0.75, 1.5)) * rng.uniform(0.9, 1.12, k)
    attr(me, 'size', 'FLOAT_VECTOR', 'POINT', np.stack([h * width, h * width, h], -1).astype(np.float32))
    attr(me, 'spin', 'FLOAT_VECTOR', 'POINT', np.stack([rng.normal(0, .025, k), rng.normal(0, .025, k), rng.uniform(0, 6.28, k)], -1).astype(np.float32))
    attr(me, 'which', 'INT', 'POINT', (rng.integers(0, 4, k) + np.where(con, 0, 4)).astype(np.int32))
    # photo colour at the tree top, pulled to a sane brightness (the photo has shadows in it)
    c = d['col'].astype(np.float64) ** 2.2; lum = c.mean(1, keepdims=True); c = c / np.maximum(lum, 1e-3) * np.clip(lum * 1.6, 0.07, 0.2)
    c *= rng.uniform(0.75, 1.3, (k, 1)); attr(me, 'tcol', 'FLOAT_COLOR', 'POINT', np.column_stack([c, np.ones(k)]).astype(np.float32))
    o = bpy.data.objects.new('trees', me); bpy.context.scene.collection.objects.link(o)
    g = bpy.data.node_groups.new('trees', 'GeometryNodeTree')
    g.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry'); g.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    def node(kind, **p):
        x = g.nodes.new(kind)
        for a, b in p.items(): setattr(x, a, b)
        return x
    def named(name, t):
        x = node('GeometryNodeInputNamedAttribute', data_type=t); x.inputs['Name'].default_value = name; return x.outputs['Attribute']
    gi, go = node('NodeGroupInput'), node('NodeGroupOutput'); inst = node('GeometryNodeInstanceOnPoints'); ci = node('GeometryNodeCollectionInfo')
    ci.inputs['Collection'].default_value = coll; ci.inputs['Separate Children'].default_value = True; ci.inputs['Reset Children'].default_value = True
    inst.inputs['Pick Instance'].default_value = True; e2r = node('FunctionNodeEulerToRotation'); L = g.links.new
    L(gi.outputs[0], inst.inputs['Points']); L(ci.outputs[0], inst.inputs['Instance']); L(named('which', 'INT'), inst.inputs['Instance Index'])
    L(named('spin', 'FLOAT_VECTOR'), e2r.inputs[0]); L(e2r.outputs[0], inst.inputs['Rotation']); L(named('size', 'FLOAT_VECTOR'), inst.inputs['Scale']); L(inst.outputs[0], go.inputs[0])
    o.modifiers.new('trees', 'NODES').node_group = g
    lc = bpy.context.view_layer.layer_collection.children['tree_models']; lc.exclude = False; coll.hide_render = True; coll.hide_viewport = True


def sky(assets, hdr='kloofendal_48d_partly_cloudy_puresky'):
    sc = bpy.context.scene; w = sc.world = bpy.data.worlds.new('sky'); w.use_nodes = True; t = w.node_tree; t.nodes.clear(); L = t.links.new
    im = bpy.data.images.load(f'{assets}/{hdr}.hdr'); W, H = im.size
    px = np.empty(W * H * 4, np.float32); im.pixels.foreach_get(px); px = px.reshape(H, W, 4)[..., :3].sum(-1)
    j, i = np.unravel_index(px.argmax(), px.shape); u = (i + 0.5) / W
    # turn the panorama so that the photographed sun sits where the sun lamp is
    az_im = 90.0 - math.degrees((0.5 - u) * 2 * math.pi) # compass azimuth of the sun in the unrotated map (+X = u 0.5)
    tc, mp, tx = (t.nodes.new(k) for k in ('ShaderNodeTexCoord', 'ShaderNodeMapping', 'ShaderNodeTexEnvironment')); tx.image = im
    mp.inputs['Rotation'].default_value[2] = math.radians(SUN_AZ - az_im); L(tc.outputs['Generated'], mp.inputs[0]); L(mp.outputs[0], tx.inputs[0])
    # clip the sun disc: the sun lamp below replaces it (less noise)
    mn = t.nodes.new('ShaderNodeVectorMath'); mn.operation = 'MINIMUM'; mn.inputs[1].default_value = (2.2, 2.2, 2.2); L(tx.outputs[0], mn.inputs[0])
    bg = t.nodes.new('ShaderNodeBackground'); bg.inputs[1].default_value = 1.0; L(mn.outputs[0], bg.inputs[0])
    o = t.nodes.new('ShaderNodeOutputWorld'); L(bg.outputs[0], o.inputs[0]); print('hdri sun', u, 90 * (2 * (j + .5) / H - 1))
    s = bpy.data.lights.new('sun', 'SUN'); s.energy = 4.2; s.angle = math.radians(0.7); s.color = (1.0, 0.92, 0.80)
    so = bpy.data.objects.new('sun', s); sc.collection.objects.link(so)
    so.rotation_euler = (math.radians(90 - SUN_EL), 0, math.radians(180 - SUN_AZ))


def drones():
    """Six drones, each with fixed blades (parked) and blurred rotor discs (flying)."""
    n = N('rotor_blur'); uv = n('ShaderNodeSeparateXYZ', {0: n('ShaderNodeTexCoord').outputs['Object']}).outputs
    a = n.math('ARCTAN2', uv[1], uv[0]); r = n.math('MULTIPLY', n.math('SQRT', n.math('ADD', n.math('MULTIPLY', uv[0], uv[0]), n.math('MULTIPLY', uv[1], uv[1]))), 1 / 0.127)
    streak = n.math('POWER', n.math('ABSOLUTE', n.math('COSINE', a)), 7.0)
    op = n.math('MULTIPLY', n.math('ADD', 0.13, n.math('MULTIPLY', streak, 0.42)), n.math('MULTIPLY', n.math('SUBTRACT', 1.02, r), 9.0, clamp=True))
    m = n('ShaderNodeMixShader', {0: op, 1: n('ShaderNodeBsdfTransparent').outputs[0], 2: principled(n, (0.03, 0.03, 0.035, 1), 0.5, 0.4)}).outputs[0]
    blur = n.finish(m, haze=0)
    ang = np.linspace(0, 2 * np.pi, 41)[:-1]; ring = np.stack([0.127 * np.cos(ang), 0.127 * np.sin(ang), np.zeros(40)], -1)
    out = {}
    for k, h in PALETTE.items():
        c = bpy.data.collections.new(f'drone_{k}'); bpy.context.scene.collection.children.link(c)
        bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection.children[c.name]
        root = drone_model.build(f'drone_{k}', accent=srgb(h)); root.rotation_mode = 'XYZ'
        bpy.data.materials[f'drone_{k}_accent'].node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = 0.55
        for i in range(4):
            p = bpy.data.objects[f'drone_{k}_prop_{i}']; p.rotation_mode = 'XYZ'
            V = np.vstack([ring, [[0, 0, 0]]]); F = np.array([[j, (j + 1) % 40, 40] for j in range(40)])
            d = mesh(f'drone_{k}_disc_{i}', V, F, blur, coll=c); d.parent = root; d.location = p.location; d.visible_shadow = False
        out[k] = root
    bpy.context.view_layer.active_layer_collection = bpy.context.view_layer.layer_collection
    return out


def mats(world, tracks):
    """A landing mat under every take-off point (not in the simulator; they make the pads readable)."""
    from tracks import Surface, Tracks
    S = Surface(world); T = Tracks(tracks, S); a = np.linspace(0, 2 * np.pi, 65)[:-1]
    for k, h in PALETTE.items():
        x, y, _ = T.d[k]['p'][0]; z = S(x, y)
        for name, r, dz, c in (('rim', 0.62, 0.012, srgb(h)), ('mat', 0.54, 0.016, (0.02, 0.022, 0.026, 1)), ('dot', 0.10, 0.020, srgb(h))):
            n = N(f'mat_{name}_{k}'); m = n.finish(principled(n, c, 0.7), haze=0)
            V = np.vstack([np.stack([x + r * np.cos(a), y + r * np.sin(a), np.zeros(64)], -1), [[x, y, 0]]]); V[:, 2] = [float(S.ground(p[0], p[1])) + dz for p in V]
            mesh(f'mat_{name}_{k}', V, np.array([[j, (j + 1) % 64, 64] for j in range(64)]), m)


def settings(sc, w=1920, h=1080, samples=16):
    sc.render.engine = 'CYCLES'; c = sc.cycles; c.device = 'CPU'; c.samples = samples; c.use_adaptive_sampling = True; c.adaptive_threshold = 0.05
    c.use_denoising = True; c.denoiser = 'OPENIMAGEDENOISE'; c.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
    c.max_bounces = 4; c.diffuse_bounces = 2; c.glossy_bounces = 2; c.transmission_bounces = 1; c.transparent_max_bounces = 6; c.caustics_reflective = c.caustics_refractive = False
    c.sample_clamp_indirect = 4; sc.render.use_persistent_data = True; sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = w, h, 100
    sc.view_settings.view_transform = 'AgX'; sc.view_settings.look = 'AgX - Medium High Contrast'; sc.render.fps = 24; sc.view_settings.exposure = -0.12


if __name__ == '__main__':
    W, A, out = (os.path.abspath(p) for p in sys.argv[1:4])
    bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene
    terrain(W); buildings(W); trees(W); sky(A); drones(); mats(W, os.path.abspath(sys.argv[4])); settings(sc)
    cam = bpy.data.cameras.new('cam'); co = bpy.data.objects.new('cam', cam); sc.collection.objects.link(co); sc.camera = co; cam.clip_end = 200000; cam.clip_start = 0.05
    bpy.ops.wm.save_as_mainfile(filepath=out, compress=False); print('saved', out)
