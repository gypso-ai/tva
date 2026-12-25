"""Step 2 (Blender): put a captured human performance on Miss Minutes.

    blender -b ../miss_minutes_emotions.blend --python human_apply.py -- capture.json out.blend

Channel names already match, so this only adds cartoon exaggeration: a human smile scores
~0.5-0.9 but brows rarely pass 0.5, and she needs visible eyebrows for them to read.
"""
import json
import os
import sys
import bpy

src, out = sys.argv[sys.argv.index('--') + 1:][:2]
data = json.load(open(src, encoding='utf-8'))
ctrl = bpy.data.objects['MM_FaceCtrl']
sc = bpy.context.scene
GAIN = {'brow': 1.35, 'mouthFrown': 1.6, 'mouthSmile': 1.15, 'jawOpen': 1.4, 'eyeWide': 1.5, 'eyeSquint': 0.6,
        'eyeBlink': 0.9, 'mouthPress': 0.4, 'mouthShrug': 0.5, 'mouthRoll': 0.5}


def gain(n):
    return next((g for k, g in GAIN.items() if n.startswith(k)), 1.0)


sc.frame_set(1)                                         # neutral body pose
for o in sc.objects:                                    # mute the eight acted clips
    if o.animation_data:
        for t in o.animation_data.nla_tracks:
            t.mute = True
ctrl.animation_data.action = None
start, last = 1, None
step = sc.render.fps / data['fps']
for i, fr in enumerate(data['frames']):
    fr = fr or last
    if fr is None:
        continue
    last = fr
    v = {n: min(1.2, s * gain(n)) for n, s in fr.items() if n in ctrl.keys()}
    # human eyes rest a little closed and squinted; do not let that read as sleepy
    # a sincere human smile also pulls the brows down (browDown ~0.8 on Google's sample portrait);
    # on a cartoon face that reads as anger, so the smile cancels it, and shows its teeth instead
    smile = min(1.0, (v['mouthSmileLeft'] + v['mouthSmileRight']) / 2)
    v['jawOpen'] = min(1.2, v['jawOpen'] + 0.45 * smile * v['mouthUpperUpLeft'])
    for side in ('Left', 'Right'):
        v['browDown' + side] *= 1.0 - smile
        v['eyeBlink' + side] = max(0.0, (v['eyeBlink' + side] - 0.12) / 0.75)
        act = max(v['browDown' + side], v['browOuterUp' + side], v['browInnerUp'])
        v['x_browShow' + side] = min(1.0, max(0.0, (act - 0.15) * 3))
        v['x_lidTilt' + side] = 0.35 * v['browInnerUp'] - 0.45 * v['browDown' + side]
        v['cheekSquint' + side] = 0.45 * v['mouthSmile' + side]
        v['mouthDimple' + side] = max(v['mouthDimple' + side], v['mouthSmile' + side])
    v['x_browThick'] = 1.2
    for n, x in v.items():
        ctrl[n] = float(x)
        ctrl.keyframe_insert(f'["{n}"]', frame=start + i * step)
sc.frame_start, sc.frame_end = 1, max(1, round(1 + (len(data['frames']) - 1) * step))
sc.timeline_markers.clear()
sc.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out), compress=True)
