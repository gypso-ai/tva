"""Miss Minutes with a fully deformable face.

Body, clock ticks, gloves and boots are the project's own model (char_mm.py).
The face is replaced: every feature is a live Geometry Nodes shape driven by custom
properties on the `MM_FaceCtrl` empty.  Those properties use the 52-channel blendshape
vocabulary of Google's MediaPipe Face Landmarker; a few `x_*` channels add things a
human face does not have (pie-cut pupils, rage colour, steam...).

Left / Right follow MediaPipe: the SUBJECT's left, i.e. the right-hand side of the screen.
"""
import os
import sys
import math
import bpy
import bmesh
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tva_lib as L                       # noqa: E402
import char_mm                            # noqa: E402
import gn                                 # noqa: E402

# the full MediaPipe / ARKit list, in MediaPipe's order
BLENDSHAPES = """browDownLeft browDownRight browInnerUp browOuterUpLeft browOuterUpRight cheekPuff
cheekSquintLeft cheekSquintRight eyeBlinkLeft eyeBlinkRight eyeLookDownLeft eyeLookDownRight
eyeLookInLeft eyeLookInRight eyeLookOutLeft eyeLookOutRight eyeLookUpLeft eyeLookUpRight
eyeSquintLeft eyeSquintRight eyeWideLeft eyeWideRight jawForward jawLeft jawOpen jawRight
mouthClose mouthDimpleLeft mouthDimpleRight mouthFrownLeft mouthFrownRight mouthFunnel mouthLeft
mouthLowerDownLeft mouthLowerDownRight mouthPressLeft mouthPressRight mouthPucker mouthRight
mouthRollLower mouthRollUpper mouthShrugLower mouthShrugUpper mouthSmileLeft mouthSmileRight
mouthStretchLeft mouthStretchRight mouthUpperUpLeft mouthUpperUpRight noseSneerLeft
noseSneerRight""".split()

# name: (default, min, max, description)
EXTRAS = {
    'x_browShowLeft': (0, 0, 1, 'fade the eyebrow in (the neutral character has none)'),
    'x_browShowRight': (0, 0, 1, 'fade the eyebrow in'),
    'x_browThick': (1, 0.4, 2.5, 'eyebrow weight'),
    'x_browSlopeLeft': (0, -1, 1, 'extra eyebrow slope, + = inner end up'),
    'x_browSlopeRight': (0, -1, 1, 'extra eyebrow slope, + = inner end up'),
    'x_lidTiltLeft': (0, -1, 1, 'upper lid cut angle, + = sad, - = angry'),
    'x_lidTiltRight': (0, -1, 1, 'upper lid cut angle, + = sad, - = angry'),
    'x_lidHeavy': (0, 0, 1.5, 'upper lid ink weight'),
    'x_eyeSmile': (0, 0, 1, 'joyful closed ^ ^ eyes'),
    'x_pupilScale': (1, 0.3, 1.6, 'pupil size'),
    'x_pupilJitterX': (0, -1, 1, 'pupil tremble'),
    'x_pupilJitterZ': (0, -1, 1, 'pupil tremble'),
    'x_glint': (0, 0, 1.5, 'extra wet / starry highlights'),
    'x_wet': (0, 0, 1.6, 'tear pool on the lower lid'),
    'x_lash': (1, 0, 1.4, 'eyelash length'),
    'x_mouthSquare': (0, 0, 1, 'boxy mouth corners (gritted / snarl)'),
    'x_mouthTilt': (0, -1, 1, 'crooked mouth'),
    'x_mouthWave': (0, 0, 1, 'squiggly mouth'),
    'x_mouthWavePhase': (0, -20, 20, 'squiggle phase (quiver)'),
    'x_mouthWidth': (0, -1, 1, 'extra mouth width'),
    'x_teeth': (1, 0, 3, 'upper teeth height'),
    'x_grit': (0, 0, 1, 'clenched teeth lines'),
    'x_tongue': (1, 0, 1.5, 'tongue size'),
    'x_blush': (0, 0, 1.3, 'cheek blush'),
    'x_rage': (0, 0, 1, 'body and glow turn red'),
    'x_vein': (0, 0, 1.5, 'anger mark'),
    'x_steam': (0, 0, 1, 'steam puff progress'),
    'x_sweat': (0, 0, 1.2, 'sweat drop size'),
    'x_sweatDrop': (0, 0, 1, 'sweat drop slide'),
    'x_tearA': (0, 0, 1, 'tear bead 1 progress, screen-left cheek'),
    'x_tearB': (0, 0, 1, 'tear bead 2 progress, screen-left cheek'),
    'x_tearC': (0, 0, 1, 'tear bead 1 progress, screen-right cheek'),
    'x_tearD': (0, 0, 1, 'tear bead 2 progress, screen-right cheek'),
    'x_dialTurn': (0, -48, 48, 'hour marks travel around the dial, in hours (+ = clockwise)'),
    'x_dialPulse': (0, -1, 1.5, 'hour marks jump outward / shrink inward'),
    'x_gloveLeft': (0, 0, 2, 'hand shape: 0 fist, 1 open, 2 point'),
    'x_gloveRight': (0, 0, 2, 'hand shape: 0 fist, 1 open, 2 point'),
}

# colour, emission at rest -> at full rage
RAGE = {
    'MM_Body': ('#EC7812', 0.60, '#F0281C', 0.80),
    'MM_Side': ('#C9600F', 0.45, '#C81E16', 0.66),
    'MM_Rim': ('#7A2E0C', 0.42, '#5E0A08', 0.45),
    'MM_Shoe': ('#EC7E16', 0.52, '#E8301E', 0.68),
    'MM_Hi': ('#FFC552', 0.50, '#FF7A5A', 0.60),
    'MM_Glove': ('#F7F2E9', 0.40, '#FFE3DB', 0.45),
    'MM_EyeWhite': ('#FCF8F0', 1.0, '#FFE8E0', 1.0),
}


def drive(idb, path, expr, ctrl, names, index=-1):
    """names: {short var: property}. Plain-arithmetic expressions need no script auto-run."""
    fc = idb.driver_add(path) if index < 0 else idb.driver_add(path, index)
    d = fc.driver
    d.type = 'SCRIPTED'
    for short, prop in names.items():
        v = d.variables.new()
        v.name = short
        v.targets[0].id = ctrl
        v.targets[0].data_path = f'["{prop}"]'
    assert len(expr) < 256, (path, len(expr))
    d.expression = expr
    return fc


class EmoteMissMinutes(char_mm.MissMinutes):
    def __init__(self, coll, **kw):
        self.ctrl = L.new_empty('MM_FaceCtrl', coll, size=0.25)
        self.ctrl.empty_display_type = 'SPHERE'
        for n in BLENDSHAPES:
            self.ctrl[n] = 0.0
            self.ctrl.id_properties_ui(n).update(min=0.0, max=1.5, soft_max=1.0,
                                                 description='MediaPipe blendshape')
        for n, (d, lo, hi, txt) in EXTRAS.items():
            self.ctrl[n] = float(d)
            self.ctrl.id_properties_ui(n).update(min=lo, max=hi, description=txt)
        super().__init__(coll, **kw)
        self.ctrl.parent = self.body_ctrl
        self.ctrl.location = (0, -0.35, 1.35)

    # ---------------------------------------------------------------- helpers
    def _gn_object(self, name, tree, parent, loc, rot=(0, 0, 0)):
        me = bpy.data.meshes.new(name)
        ob = bpy.data.objects.new(name, me)
        self.coll.objects.link(ob)
        ob.parent = parent
        ob.location = loc
        ob.rotation_euler = rot
        mod = ob.modifiers.new('FaceRig', 'NODES')
        mod.node_group = tree
        return ob, mod

    @staticmethod
    def _sock(tree, name):
        return next(i.identifier for i in tree.interface.items_tree
                    if i.item_type == 'SOCKET' and i.in_out == 'INPUT' and i.name == name)

    def _set(self, mod, name, value):
        getattr(mod.properties.inputs, self._sock(mod.node_group, name)).value = value

    def _drv(self, ob, mod, name, expr, names):
        drive(ob, f'modifiers["{mod.name}"].properties.inputs.{self._sock(mod.node_group, name)}.value', expr, self.ctrl, names)

    # ------------------------------------------------------------------- body
    def _build_body(self):
        super()._build_body()
        M, bc = self.M, self.body_ctrl
        # the old inverted hull and its thin ink facets fought each other along the edge
        # (dashed line): use clean ink rings instead
        self.body.modifiers.clear()
        self.rim.location.y += 0.065        # its bevel used to cut through the dial's bevel
        for p in self.body.data.polygons:
            if p.material_index == 1:
                p.material_index = 0
        for tag, rad, y, w in (('RingFront', 0.952, -0.172, 0.0135), ('RingEdge', 1.004, -0.078, 0.024)):
            L.poly_curve(f'{self.name}_{tag}', L.circle_pts(rad, rad, 128), w, M['ink_solid'],
                         self.coll, parent=bc, loc=(0, y, 0), cyclic=True, bevel_res=4)
        # the dial is part of the acting: marks can run, tick, rattle and jump outward
        for t in self.ticks:
            t.location.y += 0.014               # stay underneath the eyes and mouth while turning
            drive(t, 'rotation_euler', 'h*0.5235988', self.ctrl, {'h': 'x_dialTurn'}, 1)
            for ax in (0, 2):
                drive(t, 'scale', '1 + 0.055*p', self.ctrl, {'p': 'x_dialPulse'}, ax)
        # any mark that is currently passing 11 or 1 o'clock sinks into the dial while the eyebrows
        # or widened eyes need the space (2 o'clock: the anger mark)
        for i, t in enumerate(self.ticks):
            near = lambda hour: f'max(0, 2.4-2.4*abs(fmod({i + 1}+t+48.01,12)-{hour}.01))'
            drive(t, 'location', f'{t.location[1]:.3f}+0.07*min(1, (a*1.6+b*2.2)*{near(11)} + '
                                 f'(c*1.6+d*2.2)*{near(1)} + 2*v*{near(2)})', self.ctrl,
                  {'a': 'x_browShowRight', 'b': 'eyeWideRight', 'c': 'x_browShowLeft', 'd': 'eyeWideLeft',
                   'v': 'x_vein', 't': 'x_dialTurn'}, 1)

    # ------------------------------------------------------------------- face
    def _build_face(self):
        M, coll, bc, nm = self.M, self.coll, self.body_ctrl, self.name
        M['face_ink'] = L.mat_emit('MM_FaceInk', '#1C0A07', 1.0)
        M['tear_flat'] = L.mat_emit('MM_TearFlat', '#8FDDF5', 0.95)
        M['mouth_flat'] = L.mat_emit('MM_MouthFlat', '#54100F', 1.0)
        M['teeth_flat'] = L.mat_emit('MM_TeethFlat', '#FBF6EC', 0.95)
        M['tongue_flat'] = L.mat_emit('MM_TongueFlat', '#E0563F', 1.0)
        self._recolour()

        # -- eyes / brows
        et, bt = gn.eye_tree(M), gn.brow_tree(M)
        self.eye, self.brow = {}, {}
        for side, sub, sgn, x, tilt, base_px in (('L', 'Right', 1.0, -0.375, -0.045, 0.045),
                                                 ('R', 'Left', -1.0, 0.345, 0.045, -0.030)):
            # sgn: +1 when the inner corner is on this eye's right-hand end
            e, m = self._gn_object(f'{nm}_Eye{side}', et, bc, (x, -0.200, 0.27), (0, tilt, 0))
            self.eye[side] = e
            S = {'bl': f'eyeBlink{sub}', 'sq': f'eyeSquint{sub}', 'wd': f'eyeWide{sub}',
                 'bd': f'browDown{sub}', 'cs': f'cheekSquint{sub}', 'iu': 'browInnerUp',
                 'lt': f'x_lidTilt{sub}', 'es': 'x_eyeSmile'}
            pick = lambda *k: {a: S[a] for a in k}
            self._drv(e, m, 'wide', '1 + 0.12*wd', pick('wd'))
            self._drv(e, m, 'lid', 'min(1, max(0, bl + 0.10*sq + 0.10*bd - 0.05*wd))',
                      pick('bl', 'sq', 'bd', 'wd'))
            self._drv(e, m, 'lidSlope', f'{sgn}*(1-min(1,bl*bl*bl))*(0.10*iu - 0.10*bd + 0.24*lt)',
                      pick('iu', 'bd', 'lt', 'bl'))
            self._drv(e, m, 'lowLid', '0.22*sq + 0.20*cs', pick('sq', 'cs'))
            self._drv(e, m, 'lowCurve', '0.02*sq + 0.075*cs', pick('sq', 'cs'))
            self._drv(e, m, 'lidCurve', '0.075*max(0, 1-h)', {'h': 'x_lidHeavy'})
            self._drv(e, m, 'arc', 'es', pick('es'))
            self._drv(e, m, 'lashDrop', 'min(1, max(0, (bl-0.55)*2.2)) * (1-es)', pick('bl', 'es'))
            self._drv(e, m, 'pupilX', f'{base_px} + {sgn}*0.105*(li-lo) + 0.02*j',
                      {'li': f'eyeLookIn{sub}', 'lo': f'eyeLookOut{sub}', 'j': 'x_pupilJitterX'})
            self._drv(e, m, 'pupilZ', '-0.125 + 0.200*up - 0.130*dn + 0.05*wd + 0.02*j',
                      {'up': f'eyeLookUp{sub}', 'dn': f'eyeLookDown{sub}', 'wd': f'eyeWide{sub}',
                       'j': 'x_pupilJitterZ'})
            for sock, prop in (('pupilScale', 'x_pupilScale'), ('glint', 'x_glint'), ('wet', 'x_wet'),
                               ('lash', 'x_lash'), ('heavyLid', 'x_lidHeavy')):
                self._drv(e, m, sock, 'v', {'v': prop})
            self._set(m, 'notch', 1.0)
            self._set(m, 'line', 0.021)

            b, m = self._gn_object(f'{nm}_Brow{side}', bt, bc, (x, -0.235, 0.0))
            self.brow[side] = b
            B = {'d': f'browDown{sub}', 'o': f'browOuterUp{sub}', 'i': 'browInnerUp',
                 's': f'x_browSlope{sub}', 't': 'x_browThick'}
            self._drv(b, m, 'show', 'v', {'v': f'x_browShow{sub}'})
            self._drv(b, m, 'z', '0.700 + 0.062*o + 0.050*i - 0.190*d', {k: B[k] for k in 'oid'})
            self._drv(b, m, 'slope', f'{sgn}*(0.085*i - 0.105*d - 0.030*o + 0.12*s)',
                      {k: B[k] for k in 'idos'})
            self._drv(b, m, 'arch', '0.045 + 0.035*o - 0.050*d - 0.015*i', {k: B[k] for k in 'odi'})
            self._drv(b, m, 'thick', '0.029*t', {'t': 'x_browThick'})
            self._drv(b, m, 'x', f'{sgn}*(0.035*d + 0.035*o)', {'d': B['d'], 'o': B['o']})
            self._set(m, 'length', 0.185)

        # -- nose (lifts a little with sneers and grins)
        self.nose = L.ellipsoid(f'{nm}_Nose', (-0.005, -0.215, 0.008), (0.056, 0.042, 0.060),
                                M['face_ink'], coll, parent=bc, seg=24, rings=16)
        drive(self.nose, 'location', '0.008 + 0.02*(a+b) + 0.012*(c+d)', self.ctrl,
              {'a': 'noseSneerLeft', 'b': 'noseSneerRight', 'c': 'cheekSquintLeft',
               'd': 'cheekSquintRight'}, 2)

        # -- cheeks
        self.blush = []
        for side, x, sub in (('L', -0.655, 'Right'), ('R', 0.625, 'Left')):
            b = L.ellipsoid(f'{nm}_Blush{side}', (x, -0.176, -0.155), (0.115, 0.012, 0.066),
                            M['blush_flat'], coll, parent=bc, seg=28, rings=12)
            for ax in range(3):
                drive(b, 'scale', 'v*(1+0.12*c)' if ax != 1 else 'min(v,1)', self.ctrl,
                      {'v': 'x_blush', 'c': f'cheekSquint{sub}'} if ax != 1 else {'v': 'x_blush'}, ax)
            drive(b, 'location', '-0.155 + 0.05*c', self.ctrl, {'c': f'cheekSquint{sub}'}, 2)
            self.blush.append(b)

    def _recolour(self):
        M = self.M
        M['blush_flat'] = L.mat_emit('MM_BlushFlat', '#F2602E', 0.95)
        # solid, vivid cartoon surfaces for a character-only demo (no hologram blending)
        for key in ('body', 'side', 'rim', 'glove', 'shoe', 'hi', 'tear'):
            M[key].node_tree.nodes['Principled BSDF'].inputs['Alpha'].default_value = 1.0
            M[key].surface_render_method = 'DITHERED'
        for name, (c0, e0, c1, e1) in RAGE.items():
            mat = bpy.data.materials[name]
            nt = mat.node_tree
            mix = nt.nodes.new('ShaderNodeMix')
            mix.data_type = 'RGBA'
            mix.name = 'RageMix'
            ins = [i for i in mix.inputs if i.type == 'RGBA']
            ins[0].default_value, ins[1].default_value = L.hex_rgba(c0), L.hex_rgba(c1)
            out = next(o for o in mix.outputs if o.type == 'RGBA')
            bs = nt.nodes.get('Principled BSDF')
            if bs:
                nt.links.new(out, bs.inputs['Base Color'])
                nt.links.new(out, bs.inputs['Emission Color'])
                es = bs.inputs['Emission Strength']
                path = 'nodes["Principled BSDF"].inputs["Emission Strength"].default_value'
            else:
                em = nt.nodes['Emission']
                nt.links.new(out, em.inputs['Color'])
                path = 'nodes["Emission"].inputs["Strength"].default_value'
            drive(nt, path, f'{e0} + {e1 - e0:.3f}*r', self.ctrl, {'r': 'x_rage'})
            drive(nt, 'nodes["RageMix"].inputs[0].default_value', 'r', self.ctrl, {'r': 'x_rage'})

    # ------------------------------------------------------------------ mouth
    def _build_mouths(self):
        t = gn.mouth_tree(self.M)
        o, m = self._gn_object(f'{self.name}_Mouth', t, self.body_ctrl, (-0.012, -0.212, -0.330))
        self.mouth = o
        d = lambda n, expr, **v: self._drv(o, m, n, expr, v)
        d('x', '0.14*(l-r) + 0.05*(jl-jr)', l='mouthLeft', r='mouthRight', jl='jawLeft', jr='jawRight')
        d('z', '-0.02*j + 0.03*s - 0.03*w', j='jawOpen', s='mouthShrugUpper', w='mouthRollLower')
        d('width', '0.185 + 0.055*(a+b) + 0.045*(c+d) - 0.105*p - 0.075*f + 0.10*w + 0.02*j',
          a='mouthSmileLeft', b='mouthSmileRight', c='mouthStretchLeft', d='mouthStretchRight',
          p='mouthPucker', f='mouthFunnel', w='x_mouthWidth', j='jawOpen')
        for sock, sub in (('smileL', 'Right'), ('smileR', 'Left')):
            d(sock, '0.012 + 0.125*s - 0.150*f', s=f'mouthSmile{sub}', f=f'mouthFrown{sub}')
        d('tilt', '0.09*t', t='x_mouthTilt')
        d('up', '0.055*(a+b)*0.5 + 0.075*f + 0.045*j*(1-s) + 0.05*p*j', a='mouthUpperUpLeft',
          b='mouthUpperUpRight', f='mouthFunnel', j='jawOpen', s='mouthSmileLeft', p='mouthPucker')
        d('down', '0.360*j + 0.045*(a+b) + 0.060*f', j='jawOpen', a='mouthLowerDownLeft',
          b='mouthLowerDownRight', f='mouthFunnel')
        d('square', '2 + 5*q', q='x_mouthSquare')
        d('wave', '0.036*w', w='x_mouthWave')
        d('wavePhase', 'w', w='x_mouthWavePhase')
        d('teeth', '0.078*t', t='x_teeth')
        d('grit', 'g', g='x_grit')
        d('tongue', 't', t='x_tongue')
        d('dimple', 'min(1.1, 0.8*(a+b)*0.5 + 0.5*(c+e))', a='mouthDimpleLeft', b='mouthDimpleRight',
          c='mouthPressLeft', e='mouthPressRight')
        d('lipLine', 'min(1.2, s)', s='mouthShrugLower')
        self._set(m, 'line', 0.0245)
        self.mouths = {}

    # ------------------------------------------------------------------- arms
    def _build_arms(self):
        M, coll, bc, nm = self.M, self.coll, self.body_ctrl, self.name
        self.hand, self.gloves, self.elbow = {}, {}, {}
        for side, sub, sh in (('L', 'Right', (-0.82, -0.05, -0.16)), ('R', 'Left', (0.82, -0.04, -0.14))):
            h = self.hand[side] = L.new_empty(f'{nm}_Hand{side}', coll, parent=bc, size=0.22)
            el = self.elbow[side] = L.new_empty(f'{nm}_Elbow{side}', coll, parent=bc, size=0.10)
            h.empty_display_type = 'CIRCLE'
            el.empty_display_type = 'CUBE'
            self._cuff_and_gloves(side, h)
            t = gn.limb_tree(f'MM_FaceRig_Arm{side}', sh, (0.0, 0.01, -0.30),
                             [(M['body'], 0.078, 0.0), (M['ink_solid'], 0.100, 0.042)])
            o, m = self._gn_object(f'{nm}_Arm{side}', t, bc, (0, 0, 0))
            self._set(m, 'Tip', h)
            self._set(m, 'Elbow', el)
            for kind, val in (('fist', 0), ('open', 1), ('point', 2)):
                for ax in range(3):
                    drive(self.gloves[side][kind], 'scale', f'1 if abs(g-{val}) < 0.5 else 0', self.ctrl,
                          {'g': f'x_glove{sub}'}, ax)

    # ------------------------------------------------------------------- legs
    def _build_legs(self):
        M, coll, bc, nm = self.M, self.coll, self.body_ctrl, self.name
        self.foot = {}
        for side, hip, sgn in (('L', (-0.27, -0.05, -0.96), -1.0), ('R', (0.20, -0.04, -0.97), 1.0)):
            f = self.foot[side] = L.new_empty(f'{nm}_Foot{side}', coll, parent=self.root, size=0.2)
            self._build_boot(side, f)
            t = gn.limb_tree(f'MM_FaceRig_Leg{side}', hip, (0.0, 0.008, 0.30), [(M['leg'], 0.044, 0.0)],
                             elbow=False, side=sgn, rest_len=0.56)
            # legs hang from the body but end at boots planted on the ground
            o, m = self._gn_object(f'{nm}_Leg{side}', t, bc, (0, 0, 0))
            self._set(m, 'Tip', f)

    # --------------------------------------------------------------------- fx
    def _teardrop(self, name, r, h, mat, parent, loc):
        bm = bmesh.new()
        n, seg = 14, 18
        rings = []
        for i in range(n + 1):
            a = math.pi * i / n
            z = -math.cos(a)
            rad = math.sin(a) * (1.0 if z < 0 else (1 - z) ** 0.55)
            rings.append([bm.verts.new((r * rad * math.cos(2 * math.pi * k / seg),
                                        0.55 * r * rad * math.sin(2 * math.pi * k / seg),
                                        z * r if z < 0 else z * h)) for k in range(seg)])
        for a, b in zip(rings, rings[1:]):
            for k in range(seg):
                bm.faces.new((a[k], a[(k + 1) % seg], b[(k + 1) % seg], b[k]))
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(mat)
        for p in me.polygons:
            p.use_smooth = True
        o = bpy.data.objects.new(name, me)
        self.coll.objects.link(o)
        o.parent = parent
        o.location = loc
        L.add_hull(o, 0.016, self.M['tear_ink'])
        return o

    def _build_fx_extras(self):
        M, coll, bc, nm = self.M, self.coll, self.body_ctrl, self.name
        M['tear_ink'] = L.mat_emit('MM_TearInk', '#1B4A63', 1.0, backface_cull=True)
        # tear beads: swell on the lid, roll over the cheek, shrink off at the chin
        for prop, x, z0, dx in (('x_tearA', -0.47, -0.10, -0.03), ('x_tearB', -0.35, -0.10, 0.00),
                                ('x_tearC', 0.45, -0.10, 0.03), ('x_tearD', 0.33, -0.10, 0.00)):
            o = self._teardrop(f'{nm}_{prop[2:]}', 0.052, 0.120, M['tear_flat'], bc, (x, -0.262, z0))
            drive(o, 'location', f'{z0} - 0.60*max(0,p-0.22)*max(0,p-0.22)*1.64', self.ctrl, {'p': prop}, 2)
            drive(o, 'location', f'{x} + {dx}*p', self.ctrl, {'p': prop}, 0)
            for ax in range(3):
                drive(o, 'scale', 'min(1, p*4.5) * min(1, (1-p)*7)', self.ctrl, {'p': prop}, ax)
        self.sweat = self._teardrop(f'{nm}_Sweat', 0.066, 0.150, M['tear_flat'], bc, (0.80, -0.25, 0.66))
        self.sweat.rotation_euler = (0, -0.25, 0)
        drive(self.sweat, 'location', '0.66 - 0.30*d', self.ctrl, {'d': 'x_sweatDrop'}, 2)
        for ax in range(3):
            drive(self.sweat, 'scale', 'v', self.ctrl, {'v': 'x_sweat'}, ax)

        # manga anger mark: four curved strokes
        M['vein'] = L.mat_emit('MM_Vein', '#3A0304', 1.0)
        self.anger = L.new_empty(f'{nm}_Vein', coll, parent=bc, loc=(0.615, -0.225, 0.625), size=0.08)
        for i in range(4):
            a = i * math.pi / 2
            ca, sa = math.cos(a), math.sin(a)
            pts = [(0.035, 0.135), (0.040, 0.075), (0.075, 0.040), (0.135, 0.035)]
            pts = L.quad_bezier(pts[0], (0.034, 0.034), pts[3], 10)
            L.poly_curve(f'{nm}_Vein{i}', [(x * ca - z * sa, x * sa + z * ca) for x, z in pts], 0.025,
                         M['vein'], coll, parent=self.anger, bevel_res=3)
        for ax in range(3):
            drive(self.anger, 'scale', 'v', self.ctrl, {'v': 'x_vein'}, ax)

        # steam puffs shooting out at both sides of the clock
        M['steam'] = L.mat_principled('MM_Steam', '#FFE9E0', rough=1.0, emission=0.55)
        for sgn in (-1, 1):
            for i, (ox, oz, s, ph) in enumerate(((0.10, 0.02, 0.12, 0.0), (0.26, 0.10, 0.17, 0.06),
                                                 (0.44, 0.22, 0.20, 0.12), (0.30, 0.27, 0.13, 0.15))):
                p = L.ellipsoid(f'{nm}_Steam{"LR"[sgn > 0]}{i}', (0, 0, 0), (1, 0.8, 1), M['steam'], coll,
                                parent=bc, seg=20, rings=12, hull=0.10, hull_mat=M['ink'])
                x0, z0 = 0.93 * sgn, 0.52
                drive(p, 'location', f'{x0} + {sgn * ox:.3f}*(0.35 + 1.5*v)', self.ctrl, {'v': 'x_steam'}, 0)
                drive(p, 'location', f'{z0} + {oz}*(0.3 + 1.7*v)', self.ctrl, {'v': 'x_steam'}, 2)
                for ax in range(3):
                    drive(p, 'scale', f'{s}*max(0, min(1, (v-{ph})*5)) * max(0, min(1, (1-v)*4))',
                          self.ctrl, {'v': 'x_steam'}, ax)

        # soft glow that belongs to the character (orange, red when furious)
        m = bpy.data.materials.new('MM_Glow')
        m.use_nodes = True
        m.surface_render_method = 'BLENDED'
        nt = m.node_tree
        nt.nodes.clear()
        N, K = nt.nodes.new, nt.links.new
        tc, ln, rp = N('ShaderNodeTexCoord'), N('ShaderNodeVectorMath'), N('ShaderNodeMapRange')
        ln.operation = 'LENGTH'
        rp.interpolation_type = 'SMOOTHERSTEP'
        rp.inputs['From Min'].default_value, rp.inputs['From Max'].default_value = 0.80, 2.00
        rp.inputs['To Min'].default_value, rp.inputs['To Max'].default_value = 0.62, 0.0
        em, tr, mx, out = (N('ShaderNodeEmission'), N('ShaderNodeBsdfTransparent'), N('ShaderNodeMixShader'),
                           N('ShaderNodeOutputMaterial'))
        cm = N('ShaderNodeMix')
        cm.data_type, cm.name = 'RGBA', 'RageMix'
        ins = [i for i in cm.inputs if i.type == 'RGBA']
        ins[0].default_value, ins[1].default_value = L.hex_rgba('#D96A14'), L.hex_rgba('#FF1C10')
        K(tc.outputs['Object'], ln.inputs[0])
        K(ln.outputs['Value'], rp.inputs['Value'])
        K(rp.outputs[0], mx.inputs[0])
        K(tr.outputs[0], mx.inputs[1])
        K(em.outputs[0], mx.inputs[2])
        K(next(o for o in cm.outputs if o.type == 'RGBA'), em.inputs['Color'])
        K(mx.outputs[0], out.inputs[0])
        drive(nt, 'nodes["RageMix"].inputs[0].default_value', 'r', self.ctrl, {'r': 'x_rage'})
        drive(nt, 'nodes["Emission"].inputs["Strength"].default_value', '0.8+0.5*r', self.ctrl, {'r': 'x_rage'})
        self.glow = L.plane(f'{nm}_Glow', 4.4, 4.4, m, coll, loc=(0, 0.60, 0))
        follow = self.glow.constraints.new('COPY_LOCATION')
        follow.target, follow.use_offset = bc, True

    # --------------------------------------------------------------- defaults
    def reset_pose(self):
        bc = self.body_ctrl
        bc.location, bc.rotation_euler, bc.scale = (0, 0, 0), (0, 0, 0), (1, 1, 1)
        for ob, (loc, rot) in self.rest().items():
            ob.location, ob.rotation_euler = loc, rot

    def rest(self):
        return {
            self.hand['L']: ((-1.16, -0.10, -0.93), (0, -3.02, 0)),
            self.hand['R']: ((1.16, -0.10, -0.93), (0, 3.02, 0)),
            self.elbow['L']: ((-1.30, -0.05, -0.50), (0, 0, 0)),
            self.elbow['R']: ((1.30, -0.05, -0.50), (0, 0, 0)),
            self.foot['L']: ((-0.27, -0.06, -1.83), (0, 0, -0.55)),
            self.foot['R']: ((0.20, -0.06, -1.83), (0, 0, 0.45)),
        }
