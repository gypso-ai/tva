"""blender -b --factory-startup --python build.py  ->  ../miss_minutes_emotions.blend"""
import os
import sys
import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stage      # noqa: E402
import rig        # noqa: E402
import emotions as EM   # noqa: E402

OUT = os.path.abspath(os.path.join(HERE, '..', 'miss_minutes_emotions.blend'))
sc, coll = stage.setup()
mm = rig.EmoteMissMinutes(coll, root_loc=(0, 0, 1.83), name='MM')

OBJ = {'root.': mm.root, 'body.': mm.body_ctrl, 'L.': mm.hand['L'], 'R.': mm.hand['R'], 'Le.': mm.elbow['L'],
       'Re.': mm.elbow['R'], 'Lf.': mm.foot['L'], 'Rf.': mm.foot['R']}
AX = {'x': ('location', 0), 'y': ('location', 1), 'z': ('location', 2), 'rx': ('rotation_euler', 0),
      'ry': ('rotation_euler', 1), 'rz': ('rotation_euler', 2), 'sx': ('scale', 0), 'sy': ('scale', 1),
      'sz': ('scale', 2)}


def resolve(ch):
    """channel -> (object, data path, index)"""
    if '.' in ch:
        p, a = ch.split('.')
        path, i = AX[a]
        return OBJ[p + '.'], path, i
    return mm.ctrl, f'["{ch}"]', 0


rest = {n: 0.0 for n in rig.BLENDSHAPES}
rest.update({n: float(v[0]) for n, v in rig.EXTRAS.items()})
rest['mouthSmileLeft'] = rest['mouthSmileRight'] = 0.42      # her resting face is friendly
for ch in EM.XFORM:
    o, path, i = resolve(ch)
    rest[ch] = getattr(o, path)[i]
for n in ('mouthSmileLeft', 'mouthSmileRight'):
    mm.ctrl[n] = rest[n]

tracks = {}
start = 1
for name, label, fn, peak in EM.EMOTIONS:
    c = EM.Clip(name, label, rest, peak)
    fn(c)
    act = bpy.data.actions.new(f'EMO_{label}')
    act.use_fake_user = True
    strip = act.layers.new('Layer').strips.new(type='KEYFRAME')
    bags = {}
    nk = 0
    for ch, keys in c.keys.items():
        o, path, i = resolve(ch)
        if o not in bags:
            slot = act.slots.new('OBJECT', o.name)
            bags[o] = (slot, strip.channelbag(slot, ensure=True))
        fc = bags[o][1].fcurves.new(path, index=i)
        fc.keyframe_points.add(len(keys))
        for kp, (f, v, e) in zip(fc.keyframe_points, keys):
            kp.co = (f, v)
            kp.interpolation, kp.easing = EM.EASE[e]
            if e == 'pop':
                kp.back = 1.9
            elif e == 'spring':
                kp.amplitude, kp.period = 0.5, 4.0
        fc.update()
        nk += len(keys)
        assert keys[-1][0] <= EM.LENGTH, (name, ch, keys[-1])
        assert abs(keys[-1][1] - rest[ch]) < 1e-5, (name, ch, 'does not return to neutral')
    for o, (slot, _) in bags.items():
        if o not in tracks:
            ad = o.animation_data or o.animation_data_create()
            tracks[o] = ad.nla_tracks.new()
            tracks[o].name = 'Emotions'
        s = tracks[o].strips.new(label, start, act)
        s.action_slot = slot
        s.action_frame_start, s.action_frame_end = 0, EM.LENGTH
        s.frame_start, s.frame_end = start, start + EM.LENGTH
        s.extrapolation = 'HOLD'
    sc.timeline_markers.new(label, frame=start)
    print(f'{label:11s} frames {start}-{start + EM.LENGTH - 1}  keys {nk}')
    start += EM.LENGTH

sc.frame_start, sc.frame_end = 1, start - 1
sc.frame_set(EM.EMOTIONS[0][3] + 1)
sc.render.filepath = '//renders/frames/f_'
controls = {mm.root, mm.ctrl, *OBJ.values()}
for o in coll.objects:                       # only the controls are clickable in the viewport
    o.hide_select = o not in controls
    if o.type == 'EMPTY' and o not in controls:
        o.hide_viewport = False
        o.empty_display_size = 0.001
bpy.context.view_layer.objects.active = mm.ctrl
mm.ctrl.select_set(True)
bpy.ops.wm.save_as_mainfile(filepath=OUT, compress=True)
bad = [(i.name, d.data_path) for i in list(bpy.data.objects) + [m.node_tree for m in bpy.data.materials]
       if i and i.animation_data for d in i.animation_data.drivers
       if not d.driver.is_valid or not d.driver.is_simple_expression]
print('objects', len(coll.objects), 'invalid drivers', len(bad), bad[:5])
