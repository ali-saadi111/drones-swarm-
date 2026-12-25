# Blender mission replay

Renders the recorded signature mission as a film: six quadcopters over the real Langnau im Emmental.

```
pip install numpy scipy pillow rasterio pyproj pyyaml bpy==5.3.1        # Python 3.13
cd tools/blender
python fetch_data.py  build/geo build/assets                            # about 1 GB
python prep.py        build/geo build/world
python scene.py       build/world build/assets build/langnau.blend data/tracks.json
python animate.py     build/langnau.blend build/world data/tracks.json build/replay.blend
python render.py      build/replay.blend build/frames                   # NVIDIA GPU (OptiX), resumable
python overlay.py     build/world build/frames build/replay.mp4         # pip install skia-python; ffmpeg on the PATH
```

`shots.py` is the edit: which moment each video frame shows, and the camera.
`overlay.py` draws the titles, labels, trails and photo coverage with the same camera.

**Measured:** terrain, aerial photos, building shapes and roofs, tree positions and heights (swisstopo);
drone paths, attitude, battery and events (the recording, position noise smoothed).
**Invented:** wall colours and windows, leaf shapes, landing mats, the sky, and the drone's looks.
The simulator uses the same terrain and buildings but its own, simpler trees.

Credits: swisstopo (swissALTI3D, SWISSIMAGE, swissSURFACE3D, swissBUILDINGS3D); Terrain Tiles
(Mapzen, on AWS) for the distant mountains; Poly Haven (CC0) for the sky.

Font: Archivo (SIL Open Font License, `fonts/OFL.txt`).
