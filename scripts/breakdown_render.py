"""Renders every element of the tech-breakdown film from the real project file.

blender -b miss_minutes_emotions.blend --python scripts/breakdown_render.py -- OUTDIR JOB [ARGS]

  dump                         rig data for the overlays (channel values, projected controls, statistics)
  pass STYLE FRAMES SCALE      performance in one look, e.g.  pass normal 217-252 100
  explode STYLE FRAMES         exploded view (0-239)
  orbit main|witness FRAMES    virtual camera move and the outside view of it (0-191)
  slider STYLE FRAMES          one-parameter-at-a-time face tests (0-191)

Everything is written as transparent PNG; breakdown_comp.py does the 2D work.
"""
import json
import math
import os
import sys
import bpy
import bmesh
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tva_lib as L                    # noqa: E402
import emotions as EM                  # noqa: E402

A = sys.argv[sys.argv.index('--') + 1:]
OUT, JOB, ARGS = os.path.abspath(A[0]), A[1], A[2:]
sc = bpy.context.scene
vl = bpy.context.view_layer
D = bpy.data
cam = sc.camera
ctrl, body, root, glow = (D.objects[n] for n in ('MM_FaceCtrl', 'MM_BodyCtrl', 'MM_Root', 'MM_Glow'))
CHAR = D.collections['MissMinutes']


def frames(spec):
    out = []
    for part in spec.split(','):
        a, _, b = part.partition('-')
        out += range(int(a), int(b or a) + 1)
    return out


def smooth(t):
    t = min(1.0, max(0.0, t))
    return t * t * t * (t * (6 * t - 15) + 10)


def setup(w=1920, h=1080, scale=100, samples=8):
    r = sc.render
    r.resolution_x, r.resolution_y, r.resolution_percentage = w, h, int(scale)
    r.film_transparent = True
    r.image_settings.color_mode = 'RGBA'
    r.image_settings.compression = 15
    sc.eevee.taa_render_samples = samples
    cam.data.sensor_fit = 'VERTICAL'       # same framing as the square clips
    cam.data.sensor_height = 36


def shoot(tag, f):
    p = os.path.join(OUT, tag, f'{f:04d}.png')
    if os.path.exists(p):
        return
    sc.render.filepath = p
    bpy.ops.render.render(write_still=True)


# ---------------------------------------------------------------------------
# looks
# ---------------------------------------------------------------------------
def fresh(name):
    m = D.materials.new(name)
    m.use_nodes = True
    m.node_tree.nodes.clear()
    return m, m.node_tree.nodes.new, m.node_tree.links.new


def look_wire():
    m, N, K = fresh('X_Wire')
    w, em, bg, mx, out = (N(t) for t in ('ShaderNodeWireframe', 'ShaderNodeEmission', 'ShaderNodeEmission',
                                         'ShaderNodeMixShader', 'ShaderNodeOutputMaterial'))
    w.use_pixel_size = True
    w.inputs[0].default_value = 1.1
    em.inputs[0].default_value = L.hex_rgba('#58E6FF')
    em.inputs[1].default_value = 1.0
    lay = N('ShaderNodeLayerWeight')
    lay.inputs[0].default_value = 0.35
    rm = N('ShaderNodeMix')
    rm.data_type = 'RGBA'
    ins = [i for i in rm.inputs if i.type == 'RGBA']
    ins[0].default_value, ins[1].default_value = L.hex_rgba('#07171D'), L.hex_rgba('#12465A')
    K(lay.outputs['Facing'], rm.inputs[0])
    K(next(o for o in rm.outputs if o.type == 'RGBA'), bg.inputs[0])
    K(w.outputs[0], mx.inputs[0])
    K(bg.outputs[0], mx.inputs[1])
    K(em.outputs[0], mx.inputs[2])
    K(mx.outputs[0], out.inputs[0])
    return m


def look_clay():
    m, N, K = fresh('X_Clay')
    b, out = N('ShaderNodeBsdfPrincipled'), N('ShaderNodeOutputMaterial')
    b.inputs['Base Color'].default_value = L.hex_rgba('#B9B2AA')
    b.inputs['Roughness'].default_value = 0.55
    K(b.outputs[0], out.inputs[0])
    return m


def look_normal():
    m, N, K = fresh('X_Normal')
    g, vt, mul, add, em, out = (N(t) for t in ('ShaderNodeNewGeometry', 'ShaderNodeVectorTransform',
                                               'ShaderNodeVectorMath', 'ShaderNodeVectorMath',
                                               'ShaderNodeEmission', 'ShaderNodeOutputMaterial'))
    vt.vector_type, vt.convert_from, vt.convert_to = 'NORMAL', 'WORLD', 'CAMERA'
    mul.operation, add.operation = 'MULTIPLY', 'ADD'
    mul.inputs[1].default_value = (0.5, 0.5, -0.5)          # camera space looks down +Z here
    add.inputs[1].default_value = (0.5, 0.5, 0.5)
    K(g.outputs['Normal'], vt.inputs[0])
    K(vt.outputs[0], mul.inputs[0])
    K(mul.outputs[0], add.inputs[0])
    gm = N('ShaderNodeGamma')                               # show the encoded values as they are
    gm.inputs[1].default_value = 2.2
    K(add.outputs[0], gm.inputs[0])
    K(gm.outputs[0], em.inputs[0])
    K(em.outputs[0], out.inputs[0])
    return m


def look_depth():
    m, N, K = fresh('X_Depth')
    c, r, em, out = (N(t) for t in ('ShaderNodeCameraData', 'ShaderNodeMapRange', 'ShaderNodeEmission',
                                    'ShaderNodeOutputMaterial'))
    y = -cam.location.y
    r.inputs['From Min'].default_value, r.inputs['From Max'].default_value = y - 0.50, y + 0.32
    r.inputs['To Min'].default_value, r.inputs['To Max'].default_value = 1.0, 0.015
    K(c.outputs['View Z Depth'], r.inputs['Value'])
    K(r.outputs[0], em.inputs[0])
    K(em.outputs[0], out.inputs[0])
    return m


ID = ['#FF4D6D', '#FFB703', '#3A86FF', '#06D6A0', '#B388FF', '#F72585', '#4CC9F0', '#80ED99', '#FF7B00',
      '#E0FF4F', '#9D4EDD', '#00B4D8']


def recolour(fn):
    """Turn each character material into a flat emission of fn(material); culling (ink hulls) is kept."""
    mats = [m for m in D.materials if m.name.startswith('MM_') and m.node_tree]
    for i, m in enumerate(sorted(mats, key=lambda m: m.name)):
        col = fn(m, i)
        nt = m.node_tree
        em = nt.nodes.new('ShaderNodeEmission')
        out = next(n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL')
        if isinstance(col, str):
            em.inputs[0].default_value = L.hex_rgba(col)
        else:
            nt.links.new(col, em.inputs[0])
        nt.links.new(em.outputs[0], out.inputs[0])


def base_colour(m, i):
    nt = m.node_tree
    n = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    s = n.inputs['Base Color'] if n else next(n for n in nt.nodes if n.type == 'EMISSION').inputs[0]
    if s.links:
        return s.links[0].from_socket
    rgb = nt.nodes.new('ShaderNodeRGB')
    rgb.outputs[0].default_value = s.default_value
    return rgb.outputs[0]


def is_ink(m):
    return any(k in m.name for k in ('Ink', 'Outline', 'Vein'))


def style(name):
    if name == 'beauty':
        return
    glow.hide_render = True
    if name in ('wire', 'clay', 'normal', 'depth'):
        for o in D.objects:
            if 'Outline' in o.modifiers:
                o.modifiers['Outline'].show_render = o.modifiers['Outline'].show_viewport = False
        vl.material_override = {'wire': look_wire, 'clay': look_clay, 'normal': look_normal,
                                'depth': look_depth}[name]()
    elif name == 'id':
        recolour(lambda m, i: '#15131A' if is_ink(m) else ID[i * 5 % len(ID)])
    elif name == 'line':
        recolour(lambda m, i: '#FFE9C9' if is_ink(m) or 'Pupil' in m.name or 'Leg' in m.name else '#1A1210')
    elif name == 'flat':
        recolour(base_colour)
    else:
        raise SystemExit('unknown style ' + name)


def aim(az, el, dist, target, lens):
    a, e = math.radians(az), math.radians(el)
    t = Vector(target)
    cam.location = t + Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))) * dist
    cam.rotation_euler = (t - cam.location).to_track_quat('-Z', 'Y').to_euler()
    cam.data.lens = lens


def billboard(offset=0.75):
    """keep the character's glow behind her, whatever the camera does"""
    for c in list(glow.constraints):
        glow.constraints.remove(c)
    vl.update()
    c0 = body.matrix_world.translation
    d = (c0 - cam.location).normalized()
    glow.location = c0 + d * offset
    glow.rotation_euler = d.to_track_quat('Y', 'Z').to_euler()


def screen(p):
    v = world_to_camera_view(sc, cam, Vector(p))
    return [round(v.x, 5), round(1 - v.y, 5)]


# ---------------------------------------------------------------------------
# jobs
# ---------------------------------------------------------------------------
def job_dump():
    sc.render.resolution_x = sc.render.resolution_y = 1080
    pts = {n: D.objects['MM_' + n] for n in ('HandL', 'HandR', 'ElbowL', 'ElbowR', 'FootL', 'FootR',
                                             'BodyCtrl', 'EyeL', 'EyeR', 'Mouth', 'BrowL', 'BrowR')}
    names = [k for k in ctrl.keys() if isinstance(ctrl[k], float)]
    vals, scr, xf = {n: [] for n in names}, {n: [] for n in pts}, []
    for f in range(1, sc.frame_end + 1):
        sc.frame_set(f)
        ev = ctrl.evaluated_get(vl.depsgraph)
        for n in names:
            vals[n].append(round(ev[n], 4))
        for n, o in pts.items():
            scr[n].append(screen(o.matrix_world.translation))
        xf.append([round(v, 4) for v in (*body.location, *body.rotation_euler, *body.scale)])
    sc.frame_set(1)
    dg = vl.depsgraph
    tris = verts = 0
    for o in CHAR.objects:
        if o.type in ('MESH', 'CURVE'):
            me = o.evaluated_get(dg).to_mesh()
            if me:
                me.calc_loop_triangles()
                tris += len(me.loop_triangles)
                verts += len(me.vertices)
            o.evaluated_get(dg).to_mesh_clear()
    drv, exprs = 0, {}
    for i in list(D.objects) + [m.node_tree for m in D.materials if m.node_tree]:
        if i.animation_data:
            drv += len(i.animation_data.drivers)
    for on in ('MM_EyeR', 'MM_BrowR', 'MM_Mouth', 'MM_Tick_12'):
        o = D.objects[on]
        ident = {}
        if o.modifiers and o.modifiers[0].type == 'NODES':
            ident = {i.identifier: i.name for i in o.modifiers[0].node_group.interface.items_tree
                     if i.item_type == 'SOCKET' and i.in_out == 'INPUT'}
        for d in o.animation_data.drivers:
            key = d.data_path.split('.')[-2] if ident else d.data_path
            exprs[f'{on}:{ident.get(key, key)}'] = dict(
                expr=d.driver.expression,
                vars={v.name: v.targets[0].data_path[2:-2] for v in d.driver.variables})
    keys = sum(len(fc.keyframe_points) for a in D.actions for la in a.layers for st in la.strips
               for cb in st.channelbags for fc in cb.fcurves)
    gn = {g.name: len(g.nodes) for g in D.node_groups if g.bl_idname == 'GeometryNodeTree'}
    json.dump(dict(values=vals, screen=scr, body=xf, exprs=exprs,
                   stats=dict(objects=len(CHAR.objects), tris=tris, verts=verts, drivers=drv, keys=keys,
                              gn_nodes=sum(gn.values()), gn=gn, channels=len(names), actions=len(D.actions),
                              frames=sc.frame_end)),
              open(os.path.join(OUT, 'data.json'), 'w'))
    print('STATS', len(CHAR.objects), tris, verts, drv, keys, gn)


def job_pass(name, spec, scale='100'):
    setup(scale=scale)
    style(name)
    tag = f'pass_{name}' + ('' if scale == '100' else '_s')
    for f in frames(spec):
        sc.frame_set(f)
        shoot(tag, f)


# -- exploded view ----------------------------------------------------------
def bake_parts(frame):
    """Freeze the pose into plain meshes and split the procedural face into its real layers."""
    sc.frame_set(frame)
    dg = vl.depsgraph
    centre = body.matrix_world.translation.copy()
    parts = []
    for o in list(CHAR.objects):
        if o.type not in ('MESH', 'CURVE') or o is glow:
            continue
        ev = o.evaluated_get(dg)
        if min(abs(s) for s in ev.matrix_world.to_scale()) < 1e-3:
            continue
        me = D.meshes.new_from_object(ev, depsgraph=dg)
        if not me.polygons:
            continue
        me.transform(ev.matrix_world)
        mats = [m.name if m else '' for m in me.materials]
        layered = o.name in ('MM_EyeL', 'MM_EyeR', 'MM_Mouth', 'MM_ArmL', 'MM_ArmR')
        groups = {}
        if layered:
            bm = bmesh.new()
            bm.from_mesh(me)
            bm.faces.ensure_lookup_table()
            seen = set()
            for face in bm.faces:
                if face.index in seen:
                    continue
                stack, isl = [face], []
                seen.add(face.index)
                while stack:
                    x = stack.pop()
                    isl.append(x.index)
                    for e in x.edges:
                        for y in e.link_faces:
                            if y.index not in seen:
                                seen.add(y.index)
                                stack.append(y)
                mat = mats[bm.faces[isl[0]].material_index]
                if mat == 'MM_EyeWhite' and len(bm.faces[isl[0]].verts) > 4:
                    mat = 'glint'                 # the pie-cut and sparkles are n-gons
                groups.setdefault(mat, []).extend(isl)
            bm.free()
        else:
            groups[''] = range(len(me.polygons))
        for g, idx in groups.items():
            faces = [me.polygons[i] for i in idx]
            used = sorted({v for p in faces for v in p.vertices})
            co = [me.vertices[v].co.copy() for v in used]
            size = max((max(c[a] for c in co) - min(c[a] for c in co)) for a in range(3))
            if size < 0.012:
                continue
            c = sum(co, Vector()) / len(co)
            rm = {v: i for i, v in enumerate(used)}
            nm = D.meshes.new('X_' + o.name + g)
            nm.from_pydata([v - c for v in co], [], [[rm[v] for v in p.vertices] for p in faces])
            for m in me.materials:
                nm.materials.append(m)
            for q, p in zip(nm.polygons, faces):
                q.material_index, q.use_smooth = p.material_index, p.use_smooth
            ob = D.objects.new('X_' + o.name + ('.' + g if g else ''), nm)
            sc.collection.objects.link(ob)
            ob.location = c
            parts.append((ob, o.name, g, c, centre))
    for o in CHAR.objects:
        o.hide_render = True
    return parts


FACE_Y = {'MM_EyeWhite': 1.25, 'MM_Pupil': 1.62, 'glint': 1.95, 'MM_TearFlat': 1.45, 'MM_FaceInk': 2.35,
          'MM_MouthFlat': 1.25, 'MM_TongueFlat': 1.55, 'MM_TeethFlat': 1.90}


def offset(name, g, c, centre):
    """Where a part flies to: face layers toward the viewer, limbs outward, boots down."""
    side = -1.0 if c.x < centre.x else 1.0
    n = name[3:]
    r = c - centre
    if n == 'Rim':
        return Vector((0, 1.3, 0)), 0.00
    if n == 'Body':
        return Vector((0, 0.10, 0)), 0.02
    if n == 'RingEdge':
        return Vector((0, -0.38, 0)), 0.05
    if n == 'RingFront':
        return Vector((0, -0.62, 0)), 0.07
    if n.startswith('Tick'):
        return Vector((r.x * 0.16, -1.08, r.z * 0.16)), 0.10 + (math.atan2(r.x, r.z) % (2 * math.pi)) * 0.012
    if n.startswith('Eye') or n == 'Mouth':
        return Vector((0, -1.4 * FACE_Y.get(g, 1.4), 0)), 0.12 + FACE_Y.get(g, 1.4) * 0.045
    if n == 'Nose':
        return Vector((0, -2.35, 0)), 0.2
    if n.startswith('Blush'):
        return Vector((side * 0.05, -1.05, 0)), 0.16
    if n.startswith('Brow'):
        return Vector((0, -1.6, 0.1)), 0.2
    if n.startswith('Arm'):
        return Vector((side * 0.34, 0.30 if 'Ink' in g else -0.02, 0)), 0.06
    for s in 'LR':
        if n.startswith(s + '_'):
            sg = -1.0 if s == 'L' else 1.0
            if 'Boot' in n:
                lift = {'BootSole': -0.62, 'BootUpper': -0.34, 'BootCollar': -0.10, 'BootHi': -0.20}[n[2:]]
                return Vector((sg * 0.12, -0.32 if n.endswith('Hi') else 0.0, lift)), 0.14 - lift * 0.1
            hand = D.objects['MM_Hand' + s].matrix_world.translation
            d = c - hand
            k = 0.35 if 'Cuff' in n else 1.05
            return Vector((sg * (0.42 if 'Cuff' in n else 0.62), 0, 0.06)) + d * k, 0.16
    if n.startswith('Leg'):
        return Vector((0, 0, -0.12)), 0.08
    return Vector((0, -0.5, 0)), 0.1


LABELS = [('rim', 'MM_Rim', ''), ('body', 'MM_Body', ''), ('ring', 'MM_RingFront', ''), ('tick', 'MM_Tick_12', ''),
          ('white', 'MM_EyeR', 'MM_EyeWhite'), ('pupil', 'MM_EyeR', 'MM_Pupil'), ('glint', 'MM_EyeR', 'glint'),
          ('ink', 'MM_EyeR', 'MM_FaceInk'), ('mouth', 'MM_Mouth', 'MM_MouthFlat'),
          ('teeth', 'MM_Mouth', 'MM_TeethFlat'), ('lip', 'MM_Mouth', 'MM_FaceInk'),
          ('glove', 'MM_R_open_Middle', ''), ('boot', 'MM_R_BootUpper', ''), ('sole', 'MM_L_BootSole', '')]


def job_explode(name, spec):
    setup()
    parts = bake_parts(20 + 1)                     # HAPPY, "ta-da"
    style(name)
    glow.hide_render = True
    plan = [(ob, c, *offset(n, g, c, ce)) for ob, n, g, c, ce in parts]
    tag = f'explode_{name}'
    lab = {}
    print('PARTS', len(parts), sorted({n for _, n, _, _, _ in parts})[:80])
    for f in frames(spec):
        for ob, c, off, delay in plan:
            t_out = (f - 14) / 62.0 - delay * 1.15
            t_in = (f - 196) / 24.0 - (0.45 - delay) * 0.5
            k = smooth(t_out) + 0.045 * math.sin(min(1, max(0, t_out - 0.75) * 2.2) * math.pi) - 1.0 * smooth(t_in)
            drift = 0.02 * math.sin(f * 0.06 + delay * 40) * smooth(t_out) * (1 - smooth(t_in))
            ob.location = c + off * (k + drift)
        s, e = smooth((f - 4) / 90.0), smooth((f - 188) / 46.0)
        sway = -64 * s + 14 * smooth((f - 84) / 110.0)
        aim(sway * (1 - e), (13 * s) * (1 - e), 13.6 + 3.2 * s * (1 - e),
            (0.10 * s * (1 - e), -0.85 * s * (1 - e), 1.90 - 0.16 * s * (1 - e)), 112)
        vl.update()
        row = {}
        for key, on, g in LABELS:
            hit = next((ob for ob, n, gg, _, _ in parts if n == on and gg == g), None)
            if hit:
                row[key] = screen(hit.location)
        lab[f] = row
        shoot(tag, f)
    p = os.path.join(OUT, 'explode_labels.json')
    if name == 'beauty':
        old = json.load(open(p)) if os.path.exists(p) else {}
        old.update({str(k): v for k, v in lab.items()})
        old['parts'] = len(parts)
        json.dump(old, open(p, 'w'))


# -- virtual camera ----------------------------------------------------------
def cam_move(f):
    """0-127 slow-motion orbit, 128-191 dolly zoom. Returns the source frame of the performance."""
    if f < 128:
        u = f / 127.0
        s = smooth(u)
        az = -78 + 150 * s
        el = 4 + 30 * math.sin(math.pi * min(1, u * 1.15)) - 16 * smooth((u - 0.62) / 0.38)
        lens = 112 - 72 * math.sin(math.pi * u) ** 1.4
        h = 4.5 - 0.55 * math.sin(math.pi * u)
        aim(az, el, h * lens / 36.0, (0, 0, 2.05), lens)
        return 217 + 5.2 + 11.5 * u, dict(az=az, el=el, lens=lens, dist=h * lens / 36.0)
    u = (f - 128) / 63.0
    lens = 22.0 * (180.0 / 22.0) ** smooth(u)          # constant subject size, changing perspective
    h = 3.35
    aim(6 * (1 - u), 3 * (1 - u), h * lens / 36.0, (0, -0.42, 1.86), lens)
    return 325 + 71 + 12 * u, dict(az=6 * (1 - u), el=3 * (1 - u), lens=lens, dist=h * lens / 36.0)


def line(name, pts, r, col, cyclic=False):
    m = L.mat_emit('X_' + col, col, 1.0)
    return L.poly_curve(name, pts, r, m, sc.collection, cyclic=cyclic, bevel_res=2)


def job_orbit(which, spec):
    setup(*((1920, 1080) if which == 'main' else (960, 540)))
    fs = frames(spec)
    meta = {}
    if which == 'witness':
        w = D.objects.new('Witness', D.cameras.new('Witness'))
        sc.collection.objects.link(w)
        w.data.lens = 34
        for i in range(-6, 7):                       # floor grid
            line(f'gx{i}', [(i * 1.5, -9, 0), (i * 1.5, 9, 0)], 0.014, '#5A3A26')
            line(f'gy{i}', [(-9, i * 1.5, 0), (9, i * 1.5, 0)], 0.014, '#5A3A26')
        paths = []
        for rng in (range(0, 128, 3), range(128, 192, 3)):
            pts = []
            for f in rng:
                cam_move(f)
                pts.append(tuple(cam.location))
            paths.append(line(f'path{rng[0]}', pts, 0.06, '#FFB347'))
        fr = [line(f'fr{i}', [(0, 0, 0), (1, 0, 0)], 0.035, '#58E6FF') for i in range(8)]
        ball = L.ellipsoid('camball', (0, 0, 0), (0.28,) * 3, L.mat_emit('X_#58E6FF', '#58E6FF', 1.0),
                           sc.collection)
    for f in fs:
        src, info = cam_move(f)
        meta[f] = {**info, 'src': src}
        sc.frame_set(int(src), subframe=src - int(src))
        cam_move(f)
        billboard()
        vl.update()
        if which == 'main':
            meta[f]['hand'] = screen(D.objects['MM_HandL'].matrix_world.translation)
            shoot('orbit_main', f)
            continue
        mw = cam.matrix_world
        d = min(info['dist'], 99)
        hh = d * 18.0 / info['lens']
        hw = hh * 16 / 9
        cs = [mw @ Vector(v) for v in ((-hw, -hh, -d), (hw, -hh, -d), (hw, hh, -d), (-hw, hh, -d))]
        o = mw.translation
        segs = [(o, c) for c in cs] + [(cs[i], cs[(i + 1) % 4]) for i in range(4)]
        for ob, (a, b) in zip(fr, segs):
            for p, q in zip(ob.data.splines[0].points, (a, b)):
                p.co = (*q, 1)
        ball.location = o
        paths[0].hide_render, paths[1].hide_render = f >= 128, f < 128
        if f < 128:
            w.location = (15.0, -31.0, 17.0)
            tgt = Vector((0, -5.0, 2.2))
        else:
            w.location = (24.0, -15.0, 8.0)
            tgt = Vector((0, -8.2, 1.6))
        w.rotation_euler = (tgt - w.location).to_track_quat('-Z', 'Y').to_euler()
        sc.camera = w
        shoot('orbit_witness', f)
        sc.camera = cam
    if which == 'main':
        p = os.path.join(OUT, 'orbit.json')
        old = json.load(open(p)) if os.path.exists(p) else {}
        old.update({str(k): v for k, v in meta.items()})
        json.dump(old, open(p, 'w'))


# -- single parameters --------------------------------------------------------
def slider_values(f):
    """Channel values of the parameter test at frame f; 24 frames per parameter."""
    i, u = divmod(f, 24)
    u /= 24.0
    up = math.sin(math.pi * u) ** 0.8 if 0 < u < 1 else 0.0        # 0 -> 1 -> 0
    wave = math.sin(2 * math.pi * u)                               # 0 -> 1 -> -1 -> 0
    b = lambda n, v: {n + 'Left': v, n + 'Right': v}
    base = b('mouthSmile', 0.42)
    pos, neg = max(0, wave), max(0, -wave)
    sets = [
        b('eyeBlink', up),
        {**b('x_lidTilt', -0.6 * wave), **b('eyeBlink', 0.28 * abs(wave)), 'x_lash': 1 - abs(wave)},
        {**b('x_browShow', min(1, 4 * up)), **b('browDown', pos), 'browInnerUp': neg, 'x_browThick': 1.3,
         'x_lash': 1 - 0.7 * up},
        {**b('eyeWide', up * 0.5), 'x_pupilScale': 1 + 0.45 * wave, 'x_glint': 1.2 * pos,
         'eyeLookOutLeft': neg, 'eyeLookInRight': neg, **b('eyeLookUp', neg * 0.5)},
        {**b('mouthSmile', max(0, 0.42 + 0.7 * wave)), **b('mouthFrown', neg), **b('mouthDimple', pos)},
        {'jawOpen': up, **b('mouthSmile', 0.42 + 0.5 * up)},
        {'x_grit': up, 'x_mouthSquare': up, 'jawOpen': 0.4 * up, 'x_teeth': 1 + 2 * up, 'x_tongue': 1 - up,
         **b('mouthStretch', up), **b('mouthSmile', 0.42 * (1 - up)), **b('mouthFrown', 0.5 * up)},
        {'x_dialTurn': 12 * smooth(u), 'x_dialPulse': 1.2 * up},
    ]
    return {**base, **sets[min(i, 7)]}


def job_slider(name, spec):
    setup()
    for o in D.objects:
        if o.animation_data:
            for t in o.animation_data.nla_tracks:
                t.mute = True
    style(name)
    aim(0, 0, 2.55 * 112 / 36, (0, 0, 1.83), 112)
    cam.data.shift_x = 0.30                              # face on the left, read-outs on the right
    keep = {k: ctrl[k] for k in ctrl.keys() if isinstance(ctrl[k], float)}
    rows = {}
    for f in frames(spec):
        v = slider_values(f)
        for k in keep:
            ctrl[k] = float(v.get(k, 1.0 if k in ('x_browThick', 'x_pupilScale', 'x_lash', 'x_teeth', 'x_tongue')
                                  else 0.0))
        ctrl.update_tag()
        vl.update()
        rows[f] = v
        shoot(f'slider_{name}', f)
    if name == 'beauty':
        p = os.path.join(OUT, 'slider.json')
        old = json.load(open(p)) if os.path.exists(p) else {}
        old.update({str(k): v for k, v in rows.items()})
        json.dump(old, open(p, 'w'))


os.makedirs(OUT, exist_ok=True)
sc.frame_set(1)
{'dump': job_dump, 'pass': job_pass, 'explode': job_explode, 'orbit': job_orbit, 'slider': job_slider}[JOB](*ARGS)
print('JOB DONE', JOB, *ARGS)
