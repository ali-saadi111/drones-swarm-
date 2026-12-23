#!/usr/bin/env python3
"""Cut the captured dashboard frames into the demo video (30 fps, 1920x1080, H.264).

Each output frame asks for a replay position; the captured frame whose (interpolated) replay
position is nearest is used, so speed can change per segment without re-recording. Title and
end cards cross-fade in and out; captions fade over the dashboard.
  python3 tools/video/assemble.py CAPTURE_DIR CARDS_DIR OUT.mp4
"""
import bisect, json, os, shutil, subprocess, sys

CAP, CARDS, OUT = sys.argv[1:4]
FPS = 30
frames = json.load(open(f'{CAP}/frames.json'))
pos = json.load(open(f'{CAP}/pos.json'))

# replay position at a wall time: linear between the samples where the position changed
pt, pp = [p['t'] for p in pos], [p['pos'] for p in pos]
def pos_at(t):
    i = bisect.bisect_right(pt, t)
    if i == 0: return pp[0]
    if i >= len(pt): return pp[-1]
    t0, t1, p0, p1 = pt[i - 1], pt[i], pp[i - 1], pp[i]
    return p0 + (p1 - p0) * (t - t0) / max(1e-6, t1 - t0)

play_t = pt[1] if len(pt) > 1 else pt[0]                  # first sample after play started
fr = [(f['t'], pos_at(f['t']), f['f']) for f in frames if f['t'] >= play_t - 0.5]
fpos = [x[1] for x in fr]
end_pos = pp[-1]

def frame_for_pos(p):
    i = min(range(max(0, bisect.bisect_left(fpos, p) - 2), min(len(fr), bisect.bisect_left(fpos, p) + 2)),
            key=lambda j: abs(fpos[j] - p))
    return fr[i][2]

# segments: (replay from, replay to, speed); positions in seconds of the bag
SEG = [(0.0, 11, 5.0), (11, 22, 1.6), (22, 27, 4.0), (27, 60, 3.0), (60, 98, 3.0), (98, 116, 1.5),
       (116, 420, 16.0), (420, end_pos, 6.0)]
seq = []
for a, b, sp in SEG:
    n = int(round((b - a) / sp * FPS))
    seq += [frame_for_pos(a + k * sp / FPS) for k in range(n)]
# hold: the debrief after the bag ended, by wall time
t_end = next(t for t, p in zip(pt, pp) if p >= end_pos - 0.01)
tail = [x for x in fr if x[0] >= t_end + 2.5]
hold = 3.5
for k in range(int(hold * FPS)):
    t = t_end + 2.5 + k / FPS
    seq.append(min(tail, key=lambda x: abs(x[0] - t))[2] if tail else seq[-1])

# caption windows in output seconds (after the title), derived from the segment table
def out_t(p):
    t = 0.0
    for a, b, sp in SEG:
        if p <= b: return t + max(0.0, p - a) / sp
        t += (b - a) / sp
    return t
main_s = len(seq) / FPS
caps = [('01', out_t(11.3), out_t(21.8)), ('02', out_t(28), out_t(58)), ('03', out_t(61), out_t(86)),
        ('04', out_t(88), out_t(100)), ('05', out_t(103.6), out_t(115.5)), ('06', out_t(150), out_t(236)),
        ('07', main_s - hold - 1.0, main_s)]

work = f'{CAP}/seq'
shutil.rmtree(work, ignore_errors=True); os.makedirs(work)
for i, f in enumerate(seq):
    os.symlink(os.path.abspath(f'{CAP}/frames/{f}.jpg'), f'{work}/{i:06d}.jpg')
print(f'main {main_s:.1f} s, {len(seq)} frames from {len(set(seq))} distinct captures')

TITLE, END, XF = 4.0, 4.0, 0.6
inputs = ['-loop', '1', '-t', str(TITLE), '-framerate', str(FPS), '-i', f'{CARDS}/title.png',
          '-framerate', str(FPS), '-i', f'{work}/%06d.jpg',
          '-loop', '1', '-t', str(END), '-framerate', str(FPS), '-i', f'{CARDS}/end.png']
for n, _, _ in caps:
    inputs += ['-loop', '1', '-framerate', str(FPS), '-i', f'{CARDS}/cap_{n}.png']
fc = ['[0:v]format=yuv420p,setsar=1[t]', '[1:v]format=yuv420p,setsar=1[m0]', '[2:v]format=yuv420p,setsar=1[e]']
cur = 'm0'
for k, (n, a, b) in enumerate(caps):
    d = 0.3
    fc.append(f'[{3 + k}:v]format=rgba,fade=in:st={a:.2f}:d={d}:alpha=1,fade=out:st={b - d:.2f}:d={d}:alpha=1[c{k}]')
    fc.append(f'[{cur}][c{k}]overlay=0:0:enable=\'between(t,{a:.2f},{b:.2f})\':shortest=1,format=yuv420p[m{k + 1}]')
    cur = f'm{k + 1}'
fc.append(f'[t][{cur}]xfade=transition=fade:duration={XF}:offset={TITLE - XF}[tm]')
fc.append(f'[tm][e]xfade=transition=fade:duration={XF}:offset={TITLE - XF + main_s - XF}[v]')
cmd = ['ffmpeg', '-nostdin', '-y', '-loglevel', 'error', *inputs, '-filter_complex', ';'.join(fc), '-map', '[v]',
       '-c:v', 'libx264', '-preset', 'slow', '-crf', '22', '-pix_fmt', 'yuv420p', '-r', str(FPS),
       '-movflags', '+faststart', OUT]
subprocess.run(cmd, check=True)
print('wrote', OUT)
