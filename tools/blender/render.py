"""Render the replay on the GPU, one JPEG per frame, resumable (finished frames are skipped).

  python render.py FILE.blend OUT_DIR [--samples 64] [--start 1] [--end N] [--step 1]"""
import argparse, os, time
import bpy
ap = argparse.ArgumentParser(); ap.add_argument('blend'); ap.add_argument('out'); ap.add_argument('--samples', type=int, default=64)
ap.add_argument('--start', type=int, default=1); ap.add_argument('--end', type=int, default=0); ap.add_argument('--step', type=int, default=1); a = ap.parse_args()
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(a.blend)); sc = bpy.context.scene
p = bpy.context.preferences.addons['cycles'].preferences; p.compute_device_type = 'OPTIX'; p.get_devices()
for d in p.devices: d.use = d.type == 'OPTIX'
print('devices', [(d.name, d.type) for d in p.devices if d.use]); assert any(d.use for d in p.devices), 'no OptiX device'
c = sc.cycles; c.device = 'GPU'; c.samples = a.samples; c.adaptive_threshold = 0.02; c.use_denoising = True; c.denoiser = 'OPENIMAGEDENOISE'; c.denoising_use_gpu = True; c.denoising_prefilter = 'ACCURATE'
sc.render.image_settings.file_format = 'JPEG'; sc.render.image_settings.quality = 96; out = os.path.abspath(a.out); os.makedirs(out, exist_ok=True)
for f in range(a.start, (a.end or sc.frame_end) + 1, a.step):
    path = os.path.join(out, f'{f:05d}.jpg')
    if os.path.exists(path): continue
    t = time.time(); sc.frame_set(f); sc.render.filepath = os.path.join(out, 'tmp.jpg'); bpy.ops.render.render(write_still=True)
    os.replace(os.path.join(out, 'tmp.jpg'), path); print(f'frame {f}/{sc.frame_end} {time.time() - t:.1f} s', flush=True)
print('DONE', flush=True)
