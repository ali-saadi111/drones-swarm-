"""Black-and-white 'cutout' renders of the drone model for the dashboard's drone cards
(transparent PNG, one pose per drone, studio light).

  python tools/blender/render_cutouts.py OUT_DIR [--size 720] [--samples 64]
(needs the bpy module: pip install bpy, or run inside Blender: blender -b -P this.py -- OUT_DIR)
"""
import math, os, sys
import bpy
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drone_model

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
out = argv[0] if argv else 'dashboard/public/drones'
size = int(argv[argv.index('--size') + 1]) if '--size' in argv else 720
samples = int(argv[argv.index('--samples') + 1]) if '--samples' in argv else 64
os.makedirs(out, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = 'CYCLES'
sc.cycles.device = 'CPU'
sc.cycles.samples = samples
sc.cycles.use_denoising = True
sc.render.film_transparent = True
sc.render.resolution_x = size
sc.render.resolution_y = int(size * 0.82)
sc.render.image_settings.file_format = 'PNG'
sc.render.image_settings.color_mode = 'RGBA'
sc.view_settings.view_transform = 'Standard'
sc.view_settings.look = 'None'
sc.world = bpy.data.worlds.new('w')
sc.world.use_nodes = True
sc.world.node_tree.nodes['Background'].inputs['Strength'].default_value = 0.35

drone = drone_model.build('drone')

def light(name, kind, loc, energy, size=1.0):
    l = bpy.data.lights.new(name, kind)
    l.energy = energy
    if kind == 'AREA':
        l.size = size
    o = bpy.data.objects.new(name, l)
    sc.collection.objects.link(o)
    o.location = loc
    d = o.location.normalized()
    o.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    return o

light('key', 'AREA', (1.2, -1.4, 1.6), 62, 1.2)
light('rim', 'AREA', (-1.5, 1.0, 0.9), 95, 0.8)
light('fill', 'AREA', (0.4, 1.6, -0.3), 14, 2.0)

cam_data = bpy.data.cameras.new('cam')
cam_data.lens = 85
cam = bpy.data.objects.new('cam', cam_data)
sc.collection.objects.link(cam)
sc.camera = cam
target = bpy.data.objects.new('target', None)
sc.collection.objects.link(target)
target.location = (0, 0, 0)
tc = cam.constraints.new('TRACK_TO')
tc.target = target
tc.track_axis = 'TRACK_NEGATIVE_Z'
tc.up_axis = 'UP_Y'

# (azimuth deg from +X, elevation deg, drone roll, drone pitch, distance)
poses = [(-35, 18, 0, 0, 2.0), (-140, 22, 8, -6, 2.05), (30, 10, -10, 8, 2.0),
         (-70, 34, 0, 10, 2.1), (-15, 6, 14, 0, 1.95), (-110, 14, -6, -8, 2.0)]
for k, (az, el, roll, pitch, dist) in enumerate(poses, 1):
    a, e = math.radians(az), math.radians(el)
    cam.location = (dist * math.cos(e) * math.cos(a), dist * math.cos(e) * math.sin(a), dist * math.sin(e))
    drone.rotation_euler = (math.radians(roll), math.radians(pitch), 0)
    sc.render.filepath = os.path.join(out, f'drone_{k}_color.png')
    bpy.ops.render.render(write_still=True)
    print('wrote', sc.render.filepath, flush=True)

# black and white, a little more contrast (the cards' photo-cutout look); keeps the alpha
try:
    from PIL import Image, ImageOps, ImageEnhance
    for k in range(1, len(poses) + 1):
        src = os.path.join(out, f'drone_{k}_color.png')
        im = Image.open(src).convert('RGBA')
        g = ImageOps.grayscale(im.convert('RGB'))
        g = ImageEnhance.Contrast(g).enhance(1.25)
        g = ImageEnhance.Brightness(g).enhance(1.06)
        bw = Image.merge('RGBA', (g, g, g, im.getchannel('A')))
        bw.save(os.path.join(out, f'drone_{k}.webp'), quality=88, method=4)
        os.remove(src)
        print('wrote', os.path.join(out, f'drone_{k}.webp'), flush=True)
except ImportError:
    print('Pillow missing: kept the colour PNGs')
