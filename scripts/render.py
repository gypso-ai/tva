"""blender -b file.blend --python render.py -- OUTDIR SIZE SAMPLES FRAMES   (FRAMES: 1-864 | 5,9,12)"""
import os
import sys
import bpy

out, size, samples, spec = sys.argv[sys.argv.index('--') + 1:]
sc = bpy.context.scene
sc.render.resolution_x = sc.render.resolution_y = int(size)
sc.eevee.taa_render_samples = int(samples)
if '-' in spec:
    a, b = spec.split('-')
    frames = range(int(a), int(b) + 1)
else:
    frames = [int(f) for f in spec.split(',')]
for f in frames:
    path = os.path.join(os.path.abspath(out), f'f_{f:04d}.png')
    if '-' in spec and os.path.exists(path):
        continue                             # lets an interrupted render resume
    sc.frame_set(f)
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
