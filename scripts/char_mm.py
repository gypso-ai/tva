"""Procedural rigged cartoon Miss Minutes, modelled after bring her alive.webp."""
import bpy
import bmesh
import math
from mathutils import Vector, Matrix, Euler
import tva_lib as L

_M = {}


def materials():
    if _M:
        return _M
    M = {}
    M['body'] = L.mat_principled('MM_Body', '#E78F17', rough=0.78, emission=0.62)
    M['side'] = L.mat_principled('MM_Side', '#DC8E20', rough=0.80, emission=0.51)
    M['rim'] = L.mat_principled('MM_Rim', '#6A260A', rough=0.8, emission=0.42)
    M['ink'] = L.mat_emit('MM_Ink', '#34110A', 1.0, backface_cull=True)
    M['ink_solid'] = L.mat_principled('MM_InkSolid', '#34110A', rough=0.85, emission=0.4)
    M['ink_glove'] = L.mat_emit('MM_InkGlove', '#1B1230', 1.0, backface_cull=True)
    M['ink_glove_solid'] = L.mat_principled('MM_InkGloveSolid', '#1B1230', rough=0.85, emission=0.35)
    # eye whites and pupils are unlit (emission-only) toon flats: crisp, never blown out
    M['white'] = L.mat_emit('MM_EyeWhite', '#F7F2E7', 0.82)
    M['outline_white'] = L.mat_emit('MM_Outline_White', '#070303', 1.0, backface_cull=True)
    M['glove'] = L.mat_principled('MM_Glove', '#F7F2E9', rough=0.7, emission=0.40)
    M['pupil'] = L.mat_emit('MM_Pupil', '#0C0A1C', 2.0)
    M['teeth'] = L.mat_principled('MM_Teeth', '#FFF8EA', rough=0.6, emission=0.60)
    M['mouth'] = L.mat_principled('MM_Mouth', '#5A120E', rough=0.85, emission=0.30)
    M['tongue'] = L.mat_principled('MM_Tongue', '#D4523B', rough=0.8, emission=0.39)
    M['leg'] = L.mat_principled('MM_Leg', '#110E24', rough=0.8, emission=0.20)
    M['shoe'] = L.mat_principled('MM_Shoe', '#EA9218', rough=0.74, emission=0.56)
    M['sole'] = L.mat_principled('MM_Sole', '#5A1D08', rough=0.85, emission=0.30)
    M['hi'] = L.mat_principled('MM_Hi', '#FFC552', rough=0.7, emission=0.54)
    M['blush'] = L.mat_principled('MM_Blush', '#FF7B48', rough=0.9, emission=0.48)
    M['tear'] = L.mat_principled('MM_Tear', '#8FE4FF', rough=0.25, emission=0.75)
    M['holo'] = L.mat_emit('MM_Holo', '#6FE9FF', 1.4, backface_cull=True)
    M['red_fx'] = L.mat_principled('MM_RedFX', '#F03A2E', rough=0.6, emission=0.9)
    # subtle hologram translucency: smooth blended alpha on the lit surface materials
    for k, a in (('body', 0.88), ('side', 0.88), ('rim', 0.80), ('glove', 0.92),
                 ('shoe', 0.90), ('hi', 0.90), ('blush', 0.90),
                 ('tear', 0.85), ('tongue', 0.95)):
        m = M[k]
        nt = m.node_tree
        nt.nodes['Principled BSDF'].inputs['Alpha'].default_value = a
        try:
            m.surface_render_method = 'BLENDED'
        except Exception:
            pass
        try:
            m.use_transparent_shadow = False
        except Exception:
            pass
    _M.update(M)
    return M


def cyl_z(name, radius, depth, mat, coll, parent=None, loc=(0, 0, 0), bevel=0.0,
          seg=32, hull=None, hull_mat=None, rot=(0, 0, 0)):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg,
                          radius1=radius, radius2=radius, depth=depth)
    if bevel > 0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=3, affect='EDGES',
                        profile=0.5, clamp_overlap=True)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    for p in me.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    ob.location = loc
    ob.rotation_euler = rot
    if hull:
        L.add_hull(ob, hull, hull_mat)
    return ob


def profiled_mesh(name, profile_yz, half_widths, mat, coll, parent=None, loc=(0, 0, 0),
                  bevel=0.0, bevel_segments=3, hull=None, hull_mat=None, rot=(0, 0, 0)):
    """Extrude a (y,z) profile along X; half_widths is either a float or callable f(y)."""
    n = len(profile_yz)
    fw = half_widths if callable(half_widths) else (lambda y: half_widths)
    verts = [(-fw(y), y, z) for y, z in profile_yz] + [(fw(y), y, z) for y, z in profile_yz]
    faces = [tuple(range(n)), tuple(range(n, 2 * n))[::-1]]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    ob = L.mesh_object(name, verts, faces, mat, coll, parent=parent, loc=loc, smooth=True, rot=rot)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data)
    bm.free()
    if bevel > 0:
        mod = ob.modifiers.new('SoftBevel', 'BEVEL')
        mod.width = bevel
        mod.segments = bevel_segments
        mod.limit_method = 'ANGLE'
        mod.angle_limit = math.radians(35)
        mod.harden_normals = False
    if hull:
        L.add_hull(ob, hull, hull_mat)
    return ob


def dome_ellipsoid(name, loc, radii, bottom_ratio, mat, coll, parent=None, rot=(0, 0, 0),
                   seg=36, rings=22, hull=None, hull_mat=None):
    """A sphere whose lower hemisphere is squashed into a shallow rounded base.

    Gives the 'half-ellipse' dome look of the reference eyes: a tall rounded top
    with a nearly flat, softly rounded bottom.
    """
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=rings, radius=1.0)
    for v in bm.verts:
        if v.co.z < 0.0:
            v.co.z *= bottom_ratio
    bmesh.ops.scale(bm, vec=Vector(radii), verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if mat is not None:
        me.materials.append(mat)
    for p in me.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    ob.location = loc
    ob.rotation_euler = rot
    if hull:
        L.add_hull(ob, hull, hull_mat)
    return ob


def crescent_pts(ro, ri, ox, oz, n=22):
    """2D crescent polygon: outer circle (radius ro at origin) minus inner circle
    (radius ri at (ox, oz)).  Thick side is opposite the offset direction."""
    d = math.hypot(ox, oz)
    a = (ro * ro - ri * ri + d * d) / (2.0 * d)
    h = math.sqrt(max(0.0, ro * ro - a * a))
    ux, uz = ox / d, oz / d
    px, pz = a * ux, a * uz
    c1 = (px - h * uz, pz + h * ux)
    c2 = (px + h * uz, pz - h * ux)
    a1, a2 = math.atan2(c1[1], c1[0]), math.atan2(c2[1], c2[0])

    def pick(cx, cz, r, t0, t1, test):
        best = None
        for sgn in (1.0, -1.0):
            tt = t1
            if sgn > 0:
                while tt < t0:
                    tt += 2 * math.pi
            else:
                while tt > t0:
                    tt -= 2 * math.pi
            pts = [(cx + r * math.cos(t0 + (tt - t0) * i / n), cz + r * math.sin(t0 + (tt - t0) * i / n))
                   for i in range(n + 1)]
            if test(pts[n // 2]):
                return pts
            best = pts
        return best

    outer = pick(0.0, 0.0, ro, a1, a2, lambda m: math.hypot(m[0] - ox, m[1] - oz) > ri)
    b1, b2 = math.atan2(c1[1] - oz, c1[0] - ox), math.atan2(c2[1] - oz, c2[0] - ox)
    inner = pick(ox, oz, ri, b2, b1, lambda m: math.hypot(m[0], m[1]) < ro)
    return outer + inner[1:-1]


class MissMinutes:
    def __init__(self, coll, root_loc=(0, 0, 0), name='MM', scale=1.0):
        self.coll = coll
        self.name = name
        self.M = materials()
        M = self.M
        self.objs = []

        self.root = L.new_empty(f'{name}_Root', coll, loc=root_loc, size=0.4)
        self.root.scale = (scale, scale, scale)
        self.body_ctrl = L.new_empty(f'{name}_BodyCtrl', coll, parent=self.root, size=0.4)

        self._build_body()
        self._build_face()
        self._build_mouths()
        self._build_arms()
        self._build_legs()
        self._build_fx_extras()
        self.reset_pose()

    # ------------------------------------------------------------------ body
    def _build_body(self):
        M, coll, bc = self.M, self.coll, self.body_ctrl
        nm = self.name
        # dark plate peeking out behind the body (right/bottom rim)
        self.rim = L.disk_y(f'{nm}_Rim', 1.045, 0.47, 0.115, M['rim'], coll, parent=bc,
                            loc=(0.028, 0.075, -0.016))
        # thick clock body: front face stays at y=-0.175, extra depth extends backwards
        body = L.disk_y(f'{nm}_Body', 1.0, 0.46, 0.12, M['body'], coll, parent=bc,
                        loc=(0, 0.055, 0))
        me = body.data
        # slots: 0 body face, 1 ink ring (inner face outline), 2 side wall strip
        me.materials.append(M['ink_solid'])
        me.materials.append(M['side'])
        for p in me.polygons:
            ny = abs(p.normal.y)
            if ny >= 0.95:
                continue                 # flat front/back cap -> body colour
            elif ny >= 0.70:
                p.material_index = 1     # inner bevel ring -> ink line
            else:
                p.material_index = 2     # outer bevel + cylinder wall -> side strip
        # three ink slots so the flipped hull maps slots 0/1/2 all onto ink
        for _ in range(3):
            me.materials.append(M['ink'])
        L.add_hull(body, 0.034, M['ink'])
        self.body = body
        self.objs += [self.rim, self.body]

        # clock ticks (12 thick, rest thin), each a rounded capsule in front of body
        self.ticks = []
        tick_y = -0.186
        for h in range(1, 13):
            ang = math.radians(h * 30.0)  # clockwise from +Z
            sx, cz = math.sin(ang), math.cos(ang)
            if h in (12, 3, 6, 9):
                rc, half, r = 0.745, 0.100, 0.036
            else:
                rc, half, r = 0.832, 0.062, 0.021
            p1 = (sx * (rc - half), cz * (rc - half))
            p2 = (sx * (rc + half), cz * (rc + half))
            t = L.capsule_2d(f'{nm}_Tick_{h}', p1, p2, r, M['ink_solid'], coll, parent=bc,
                             loc=(0, tick_y, 0), depth=0.045)
            self.ticks.append(t)

    # ------------------------------------------------------------------ face
    def _build_face(self):
        M, coll, bc, nm = self.M, self.coll, self.body_ctrl, self.name
        self.eye = {}
        self.pupil = {}
        self.lid = {}
        self.brow = {}
        self.arc = {}

        eyes = {
            'L': dict(pos=(-0.42, -0.225, 0.27), rx=0.215, rz=0.315, tilt=-0.06,
                      pupil=(0.072, -0.170)),
            'R': dict(pos=(0.345, -0.225, 0.27), rx=0.218, rz=0.320, tilt=0.065,
                      pupil=(-0.042, -0.170)),
        }
        for side, d in eyes.items():
            e = L.new_empty(f'{nm}_Eye{side}', coll, parent=bc, loc=d['pos'],
                            rot=(0, d['tilt'], 0), size=0.15)
            self.eye[side] = e
            # half-ellipse (dome) eye white with a black ink rim hugging it directly:
            # a slightly larger black dome sits just behind the white dome, so the
            # outline is in constant contact with the white eye (no gap).
            OL = 0.038
            dome_ellipsoid(f'{nm}_EyeInk{side}', (0, 0.008, -0.22),
                           (d['rx'] + OL, 0.044, 0.535 + OL), 0.2729,
                           M['outline_white'], coll, parent=e, seg=40, rings=24)
            white = dome_ellipsoid(f'{nm}_EyeWhite{side}', (0, 0, -0.22),
                                   (d['rx'], 0.058, 0.535), 0.224,
                                   M['white'], coll, parent=e, seg=40, rings=24)
            # pupil controller
            p = L.new_empty(f'{nm}_Pupil{side}', coll, parent=e,
                            loc=(d['pupil'][0], -0.060, d['pupil'][1]), size=0.08)
            self.pupil[side] = p
            # pupil is a tall dome too: rounded top, flat-bottomed at the eye's base
            dome_ellipsoid(f'{nm}_PupilMesh{side}', (0, 0, -0.10),
                           (0.126, 0.036, 0.30), 0.20,
                           M['pupil'], coll, parent=p, seg=36, rings=22)
            # white fan-shaped notch glint on the upper-right of the pupil:
            # a narrow circular sector with its apex near the pupil centre whose
            # arc opens through the pupil edge into the eye white behind.
            ax, az = 0.000, 0.080
            fan = []
            for k in range(13):
                phi = math.radians(86.0 - (86.0 - 60.0) * k / 12.0)
                bx = 0.126 * math.cos(phi)
                bz = -0.10 + 0.30 * math.sin(phi)
                dx, dz = bx, bz + 0.10
                dl = math.hypot(dx, dz) or 1.0
                fan.append((bx + dx / dl * 0.024, bz + dz / dl * 0.024))
            L.prism_y(f'{nm}_Glint{side}', [(ax, az)] + fan, M['white'], coll, parent=p,
                      loc=(0.0, -0.040, 0.0), depth=0.016, smooth=False)

            # eyelashes (three short strokes along the top arch, clear of the clock ticks)
            lash_sets = {
                'L': [((-0.120, 0.232), (-0.170, 0.305)), ((-0.028, 0.300), (-0.045, 0.388)),
                      ((0.068, 0.268), (0.112, 0.345))],
                'R': [((-0.122, 0.235), (-0.172, 0.308)), ((-0.025, 0.302), (-0.040, 0.390)),
                      ((0.062, 0.270), (0.108, 0.347))],
            }
            for i, (a, b) in enumerate(lash_sets[side]):
                L.capsule_2d(f'{nm}_Lash{side}{i}', a, b, 0.016, M['ink_solid'], coll, parent=e,
                             loc=(0, -0.022, 0), depth=0.03)

            # upper eyelid (slides down over the eye for squints / half-lids)
            lid = L.new_empty(f'{nm}_Lid{side}', coll, parent=e, loc=(0, -0.102, 0.76), size=0.1)
            self.lid[side] = lid
            L.ellipsoid(f'{nm}_LidMesh{side}', (0, 0, 0), (d['rx'] * 1.15, 0.032, d['rz'] * 0.80),
                        M['body'], coll, parent=lid, hull=0.023, hull_mat=M['ink'], seg=28, rings=16)

            # optional eyebrow (hidden by default, matches webp when scale=0)
            brow = L.new_empty(f'{nm}_Brow{side}', coll, parent=bc, loc=(d['pos'][0], -0.295, 0.70),
                               size=0.08)
            self.brow[side] = brow
            pts = L.quad_bezier((-0.19, 0.0), (0.0, 0.055), (0.19, 0.0), 10)
            L.poly_curve(f'{nm}_BrowMesh{side}', pts, 0.030, M['ink_solid'], coll, parent=brow,
                         bevel_res=3)
            brow.scale = (0, 0, 0)

            # closed happy-eye arc (^) toggled on for smiling/closed-eye poses
            arc = L.new_empty(f'{nm}_EyeArc{side}', coll, parent=bc,
                              loc=(d['pos'][0], -0.238, d['pos'][2] - 0.02), size=0.1)
            self.arc[side] = arc
            apts = L.quad_bezier((-0.18, -0.025), (0.0, 0.15), (0.18, -0.025), 14)
            L.poly_curve(f'{nm}_EyeArcMesh{side}', apts, 0.034, M['ink_solid'], coll, parent=arc,
                         bevel_res=3)
            arc.scale = (0, 0, 0)

        # nose
        self.nose = L.ellipsoid(f'{nm}_Nose', (-0.005, -0.238, 0.008), (0.060, 0.042, 0.064),
                                M['ink_solid'], coll, parent=bc, seg=24, rings=16)

        # cheek blush (hidden by default)
        self.blush = []
        for side, x in (('L', -0.62), ('R', 0.52)):
            b = L.ellipsoid(f'{nm}_Blush{side}', (x, -0.205, -0.17), (0.105, 0.03, 0.058),
                            M['blush'], coll, parent=bc, seg=20, rings=12)
            b.scale = (0, 0, 0)
            self.blush.append(b)

        self.mouth_ctrl = L.new_empty(f'{nm}_MouthCtrl', coll, parent=bc,
                                      loc=(-0.025, -0.175, -0.335), size=0.1)

    # ---------------------------------------------------------------- mouths
    def _mouth_env(self, kind):
        e = L.new_empty(f'{self.name}_Mouth_{kind}', self.coll, parent=self.mouth_ctrl, size=0.06)
        e.scale = (0, 0, 0)
        return e

    def _add_fill(self, parent, name, pts, mat, y=-0.018, depth=0.018):
        return L.prism_y(f'{self.name}_{name}', pts, mat, self.coll, parent=parent,
                         loc=(0, y, 0), depth=depth, smooth=True)

    def _add_ink_line(self, parent, name, pts, radius=0.026, y=-0.060, cyclic=False):
        return L.poly_curve(f'{self.name}_{name}', pts, radius, self.M['ink_solid'], self.coll,
                            parent=parent, loc=(0, y, 0), cyclic=cyclic, bevel_res=4)

    def _open_mouth(self, kind, w, corner_z, top_mid_z, bot_mid_z, teeth_frac=0.5,
                    tongue=False, teeth_margin=0.86, jagged_teeth=0, line_r=0.026):
        e = self._mouth_env(kind)
        n = 18
        xs = [-w + 2 * w * i / n for i in range(n + 1)]
        z_top = lambda x: corner_z + (top_mid_z - corner_z) * (1 - (x / w) ** 2)
        z_bot = lambda x: corner_z + (bot_mid_z - corner_z) * (1 - (x / w) ** 2)
        top = [(x, z_top(x)) for x in xs]
        bot = [(x, z_bot(x)) for x in xs[::-1]]
        self._add_fill(e, f'{kind}_Fill', top + bot, self.M['mouth'])
        if tongue:
            # tongue hugging the bottom of the mouth
            tz = z_bot(0) + abs(bot_mid_z - corner_z) * 0.26
            self._add_fill(e, f'{kind}_Tongue', L.circle_pts(w * 0.46, abs(bot_mid_z - corner_z) * 0.22,
                                                             24, 0, tz), self.M['tongue'], y=-0.036,
                           depth=0.012)
        if teeth_frac > 0:
            tx = [-teeth_margin * w + 2 * teeth_margin * w * i / 16 for i in range(17)]
            top_t = [(x, z_top(x)) for x in tx]
            if jagged_teeth:
                lower = []
                for i in range(len(tx)):
                    amp = (abs(z_top(tx[i]) - z_bot(tx[i])) * teeth_frac)
                    low_z = z_top(tx[i]) - amp * (1.0 if i % 2 else 0.45)
                    lower.append((tx[i], low_z))
            else:
                lower = [(x, z_top(x) - teeth_frac * (z_top(x) - z_bot(x))) for x in tx[::-1]]
            self._add_fill(e, f'{kind}_Teeth', top_t + lower, self.M['teeth'], y=-0.036, depth=0.012)
            if not jagged_teeth:
                line = [(x, z_top(x) - teeth_frac * (z_top(x) - z_bot(x))) for x in tx]
                self._add_ink_line(e, f'{kind}_TeethLine', line, radius=0.010, y=-0.052)
                for k in (-0.42, 0.0, 0.42):
                    xk = k * teeth_margin * w
                    zt, zb = z_top(xk), z_top(xk) - teeth_frac * (z_top(xk) - z_bot(xk))
                    self._add_ink_line(e, f'{kind}_ToothLine{k}', [(xk, zt), (xk, zb)],
                                       radius=0.007, y=-0.053)
        self._add_ink_line(e, f'{kind}_Border', top + bot[1:-1], radius=line_r, cyclic=True)
        return e

    def _line_mouth(self, kind, pts, radius=0.027, extra=None):
        e = self._mouth_env(kind)
        self._add_ink_line(e, f'{kind}_Line', pts, radius=radius)
        if extra:
            self._add_ink_line(e, f'{kind}_Line2', extra, radius=radius * 0.8)
        return e

    def _build_mouths(self):
        M = self.M
        self.mouths = {}
        # default friendly open smile with a strip of teeth (matches webp)
        self.mouths['smile'] = self._open_mouth('smile', w=0.258, corner_z=0.058, top_mid_z=0.004,
                                                bot_mid_z=-0.102, teeth_frac=0.66)
        # bigger grins
        self.mouths['grin'] = self._open_mouth('grin', w=0.295, corner_z=0.085, top_mid_z=0.015,
                                              bot_mid_z=-0.165, teeth_frac=0.48, tongue=True)
        self.mouths['laugh'] = self._open_mouth('laugh', w=0.275, corner_z=0.075, top_mid_z=0.015,
                                               bot_mid_z=-0.205, teeth_frac=0.38, tongue=True)
        self.mouths['grit'] = self._open_mouth('grit', w=0.235, corner_z=0.010, top_mid_z=0.045,
                                              bot_mid_z=-0.115, teeth_frac=0.92,
                                              teeth_margin=0.98, line_r=0.028)
        self.mouths['evil'] = self._open_mouth('evil', w=0.31, corner_z=0.08, top_mid_z=0.02,
                                              bot_mid_z=-0.16, teeth_frac=0.44, tongue=True,
                                              teeth_margin=0.95, jagged_teeth=9)
        self.mouths['open'] = self._open_mouth('open', w=0.20, corner_z=0.055, top_mid_z=0.015,
                                              bot_mid_z=-0.135, teeth_frac=0.0, tongue=True)
        # closed / line mouths
        self.mouths['smirk'] = self._line_mouth(
            'smirk', L.quad_bezier((-0.22, -0.035), (0.02, -0.075), (0.25, 0.055), 16),
            radius=0.028, extra=[(0.10, -0.085), (0.20, -0.050)])
        self.mouths['flat'] = self._line_mouth(
            'flat', L.quad_bezier((-0.14, 0.0), (0.0, -0.018), (0.14, -0.004), 10), radius=0.027)
        self.mouths['small_smile'] = self._line_mouth(
            'small_smile', L.quad_bezier((-0.17, 0.025), (0.0, -0.060), (0.17, 0.025), 14),
            radius=0.027)
        self.mouths['frown'] = self._line_mouth(
            'frown', L.quad_bezier((-0.19, -0.060), (0.0, 0.030), (0.19, -0.060), 14), radius=0.028)
        self.mouths['wavy'] = self._line_mouth(
            'wavy', [(-0.20 + 0.40 * i / 16, 0.028 * math.sin(i / 16 * math.pi * 3.0) - 0.01)
                     for i in range(17)], radius=0.025)
        self.mouths['pout'] = self._line_mouth(
            'pout', L.quad_bezier((-0.075, 0.0), (0.0, -0.03), (0.075, 0.0), 8), radius=0.028,
            extra=[(-0.06, -0.055), (0.06, -0.055)])
        # little round "o"
        e = self._mouth_env('o')
        self._add_fill(e, 'o_Fill', L.circle_pts(0.082, 0.105, 30, 0, -0.045), M['mouth'])
        self._add_fill(e, 'o_Inner', L.circle_pts(0.046, 0.060, 24, 0, -0.048), M['tongue'],
                       y=-0.032, depth=0.012)
        self._add_ink_line(e, 'o_Border', L.circle_pts(0.082, 0.105, 30, 0, -0.045), radius=0.026,
                           cyclic=True)
        self.mouths['o'] = e
        # tall scream mouth with teeth + tongue
        e = self._mouth_env('scream')
        self._add_fill(e, 'scream_Fill', L.circle_pts(0.17, 0.235, 36, 0, -0.095), M['mouth'])
        teeth_pts = [(-0.13, 0.02), (0.13, 0.02), (0.105, -0.060), (0.0, -0.080),
                     (-0.105, -0.060)]
        self._add_fill(e, 'scream_Teeth', L.quad_bezier((-0.13, -0.03), (0.0, -0.075), (0.13, -0.03), 12)
                       + [(0.13, 0.025), (-0.13, 0.025)], M['teeth'], y=-0.036, depth=0.012)
        self._add_fill(e, 'scream_Tongue', L.circle_pts(0.10, 0.065, 26, 0, -0.245), M['tongue'],
                       y=-0.036, depth=0.012)
        self._add_ink_line(e, 'scream_Border', L.circle_pts(0.17, 0.235, 36, 0, -0.095), radius=0.030,
                           cyclic=True)
        self.mouths['scream'] = e

    # ------------------------------------------------------------------ hands
    def _cuff_and_gloves(self, side, hand_ctrl):
        M, coll, nm = self.M, self.coll, f'{self.name}_{side}'
        # striped cuff (orange + two ink bands)
        c = cyl_z(f'{nm}_Cuff', 0.100, 0.20, M['body'], coll, parent=hand_ctrl,
                  loc=(0, 0.02, -0.24), bevel=0.022, hull=0.022, hull_mat=M['ink'])
        for i, zz in enumerate((-0.195, -0.275)):
            cyl_z(f'{nm}_CuffBand{i}', 0.108, 0.026, M['ink_solid'], coll, parent=hand_ctrl,
                  loc=(0, 0.02, zz), bevel=0.008, seg=28)

        self.gloves[side] = {}
        hull = 0.024
        im = M['ink_glove']
        gm = M['glove']

        def G(kind):
            g = L.new_empty(f'{nm}_Glove_{kind}', coll, parent=hand_ctrl, size=0.08)
            self.gloves[side][kind] = g
            return g

        def E(g, tag, loc, radii, mat=gm, rot=(0, 0, 0), hull_on=True, seg=24, rings=14):
            return L.ellipsoid(f'{nm}_{g.name.split("_")[-1]}_{tag}', loc, radii, mat, coll,
                               parent=g, rot=rot, hull=(hull if hull_on else None), hull_mat=im,
                               seg=seg, rings=rings)

        # ---- pointing glove (index raised, other fingers folded) -------------
        g = G('point')
        E(g, 'Palm', (0.0, 0.0, -0.025), (0.160, 0.100, 0.165))
        E(g, 'Index', (0.005, -0.018, 0.195), (0.062, 0.082, 0.190), rot=(0, 0.06, 0))
        # curled fingers (left of the index finger)
        E(g, 'Curl1', (-0.098, -0.058, 0.060), (0.078, 0.070, 0.066), rot=(0, -0.18, 0))
        E(g, 'Curl2', (-0.082, -0.075, -0.020), (0.082, 0.072, 0.062), rot=(0, 0.08, 0))
        E(g, 'Thumb', (0.090, -0.080, 0.010), (0.062, 0.066, 0.118), rot=(0, -0.55, 0))
        E(g, 'ThumbTip', (0.030, -0.095, 0.060), (0.060, 0.060, 0.055), rot=(0, -0.10, 0))

        # ---- open glove (waving, presenting, jazz hands) ---------------------
        g = G('open')
        E(g, 'Palm', (0.0, 0.0, -0.045), (0.160, 0.098, 0.155))
        fingers = [
            ('Index', (-0.118, -0.010, 0.230), (0.050, 0.075, 0.165), -0.20),
            ('Middle', (-0.042, -0.008, 0.270), (0.052, 0.078, 0.190), -0.07),
            ('Ring', (0.038, -0.008, 0.262), (0.050, 0.075, 0.180), 0.07),
            ('Pinky', (0.112, -0.006, 0.215), (0.044, 0.070, 0.145), 0.22),
        ]
        for tag, loc, rad, ry in fingers:
            E(g, tag, loc, rad, rot=(0, ry, 0))
        E(g, 'Thumb', (0.185, -0.020, 0.020), (0.055, 0.072, 0.120), rot=(0, 1.02, 0))

        # ---- fist / relaxed glove (hand on hip, holding props) ---------------
        g = G('fist')
        E(g, 'Palm', (0.0, 0.0, -0.030), (0.165, 0.105, 0.170))
        E(g, 'F1', (-0.055, -0.068, 0.075), (0.105, 0.074, 0.066), rot=(0, -0.06, 0))
        E(g, 'F2', (0.070, -0.070, 0.058), (0.080, 0.072, 0.062), rot=(0, 0.14, 0))
        E(g, 'Thumb', (-0.085, -0.088, -0.010), (0.062, 0.064, 0.110), rot=(0, 0.48, 0))

    # ------------------------------------------------------------------- arms
    def _build_arms(self):
        M, coll, bc, nm = self.M, self.coll, self.body_ctrl, self.name
        self.arm_curves = {}
        self.hand = {}
        self.gloves = {}
        for side in ('L', 'R'):
            if side == 'L':
                sh, el, wr = (-0.82, -0.05, -0.16), (-1.36, -0.055, -0.42), (-1.31, -0.06, -0.15)
            else:
                sh, el, wr = (0.82, -0.04, -0.14), (1.32, -0.045, -0.43), (1.08, -0.06, -0.55)
            h0 = Vector(sh) + (Vector(el) - Vector(sh)) * 0.78
            h1 = Vector(wr) + (Vector(el) - Vector(wr)) * 0.78
            fill = L.bezier_two_point_curve(f'{nm}_Arm{side}_Fill', sh, wr, h0, h1, 0.078,
                                            M['body'], coll, parent=bc)
            ink = L.bezier_two_point_curve(f'{nm}_Arm{side}_Ink', sh, wr, h0, h1, 0.100,
                                           M['ink_solid'], coll, parent=bc, loc=(0, 0.042, 0))
            self.arm_curves[side] = {'fill': fill, 'ink': ink}
            self.hand[side] = L.new_empty(f'{nm}_Hand{side}', coll, parent=bc, size=0.15)
            self._cuff_and_gloves(side, self.hand[side])

    def set_arm(self, side, shoulder, elbow, hand_pos, hand_rot, glove=None):
        """Pose an arm. hand_rot is Euler XYZ in radians; wrist sits at cuff bottom."""
        R = Euler(hand_rot, 'XYZ').to_matrix()
        hp = Vector(hand_pos)
        wrist = hp + R @ Vector((0.0, 0.01, -0.30))
        sh = Vector(shoulder)
        el = Vector(elbow)
        h0 = sh + (el - sh) * 0.78
        h1 = wrist + (el - wrist) * 0.78
        for key in ('fill', 'ink'):
            cu = self.arm_curves[side][key].data
            b0, b1 = cu.splines[0].bezier_points[0], cu.splines[0].bezier_points[1]
            b0.co = sh
            b0.handle_right = h0
            b0.handle_left = sh - (h0 - sh)
            b1.co = wrist
            b1.handle_left = h1
            b1.handle_right = wrist + (wrist - h1)
        hc = self.hand[side]
        hc.location = hp
        hc.rotation_euler = hand_rot
        if glove is not None:
            self.set_glove(side, glove)

    def set_glove(self, side, kind):
        for k, g in self.gloves[side].items():
            g.scale = (1, 1, 1) if k == kind else (0, 0, 0)

    # ------------------------------------------------------------------- legs
    def _build_boot(self, side, foot_ctrl):
        M, coll, nm = self.M, self.coll, f'{self.name}_{side}'
        # profile in (y, z), toe toward -Y, floor at z=0
        prof = [(-0.270, 0.058), (-0.330, 0.100), (-0.332, 0.155), (-0.285, 0.205),
                (-0.205, 0.238), (-0.110, 0.250), (-0.092, 0.282), (-0.040, 0.298),
                (0.070, 0.296), (0.115, 0.255), (0.145, 0.195), (0.172, 0.128),
                (0.180, 0.080), (0.142, 0.058)]
        fw = lambda y: 0.088 + 0.032 * min(1.0, max(0.0, (y + 0.332) / 0.30))
        upper = profiled_mesh(f'{nm}_BootUpper', prof, fw, M['shoe'], coll, parent=foot_ctrl,
                              bevel=0.050, bevel_segments=4, hull=0.032, hull_mat=M['ink'])
        # puffy ankle collar that the leg enters
        cyl_z(f'{nm}_BootCollar', 0.102, 0.095, M['shoe'], coll, parent=foot_ctrl,
              loc=(0, 0.008, 0.300), bevel=0.040, seg=32, hull=0.030, hull_mat=M['ink'])
        sole_prof = [(0.198, 0.0), (-0.315, 0.0), (-0.356, 0.022), (-0.352, 0.056),
                     (-0.308, 0.074), (0.162, 0.074), (0.200, 0.042)]
        sole = profiled_mesh(f'{nm}_BootSole', sole_prof, 0.122, M['sole'], coll, parent=foot_ctrl,
                             bevel=0.018, bevel_segments=2, hull=0.020, hull_mat=M['ink'])
        # toe highlight
        hi = L.ellipsoid(f'{nm}_BootHi', (0.0, -0.225, 0.232), (0.058, 0.078, 0.020),
                         M['hi'], coll, parent=foot_ctrl, rot=(-0.60, 0, 0), seg=20, rings=12)

    def _build_legs(self):
        M, coll, bc, nm = self.M, self.coll, self.body_ctrl, self.name
        self.leg_curves = {}
        self.foot = {}
        for side in ('L', 'R'):
            c = L.bezier_two_point_curve(f'{nm}_Leg{side}', (0, 0, 0), (0, 0, -1), (0, 0, -0.3),
                                         (0, 0, -0.7), 0.044, M['leg'], coll, parent=bc)
            self.leg_curves[side] = c
            self.foot[side] = L.new_empty(f'{nm}_Foot{side}', coll, parent=bc, size=0.15)
            self._build_boot(side, self.foot[side])

    def set_leg(self, side, hip, ankle, bend=(0.0, 0.0), foot_loc=None, foot_rot=None):
        h = Vector(hip)
        a = Vector(ankle)
        mid = (h + a) * 0.5
        h0 = h + (a - h) * 0.42 + Vector((bend[0], 0, bend[1]))
        h1 = a + (h - a) * 0.42 + Vector((bend[0], 0, bend[1]))
        cu = self.leg_curves[side].data
        b0, b1 = cu.splines[0].bezier_points[0], cu.splines[0].bezier_points[1]
        b0.co = h
        b0.handle_right = h0
        b0.handle_left = h - (h0 - h)
        b1.co = a
        b1.handle_left = h1
        b1.handle_right = a + (a - h1)
        if foot_loc is not None:
            self.foot[side].location = foot_loc
        if foot_rot is not None:
            self.foot[side].rotation_euler = foot_rot

    # ------------------------------------------------------------- FX extras
    def _build_fx_extras(self):
        M, coll, bc, nm = self.M, self.coll, self.body_ctrl, self.name
        # tears (two droplets under each eye, animated via tear_ctrl)
        self.tear = L.new_empty(f'{nm}_TearCtrl', coll, parent=bc, size=0.08)
        for i, (x, z, s) in enumerate([(-0.46, 0.04, 0.9), (-0.34, 0.02, 0.65),
                                       (0.31, 0.04, 0.9), (0.43, 0.02, 0.65)]):
            d = L.ellipsoid(f'{nm}_Tear{i}', (x, -0.285, z), (0.036 * s, 0.022, 0.068 * s),
                            M['tear'], coll, parent=self.tear, seg=18, rings=12)
        self.tear.scale = (0, 0, 0)
        # sweat drop (puzzled)
        self.sweat = L.ellipsoid(f'{nm}_Sweat', (0.78, -0.24, 0.62), (0.060, 0.035, 0.105),
                                 M['tear'], coll, parent=bc, rot=(0, 0.35, 0), seg=20, rings=12)
        self.sweat.scale = (0, 0, 0)
        # anger mark (four little arcs) on the upper-right of the body
        self.anger = L.new_empty(f'{nm}_AngerCtrl', coll, parent=bc, loc=(0.60, -0.235, 0.66),
                                 size=0.08)
        for i in range(4):
            a0 = i * math.pi / 2 + 0.5
            pts = [(0.075 * math.cos(a0 + t * 1.1) - 0.045 * math.cos(a0),
                    0.075 * math.sin(a0 + t * 1.1) - 0.045 * math.sin(a0)) for t in (0, 0.5, 1.0)]
            L.poly_curve(f'{nm}_AngerMark{i}', pts, 0.020, M['red_fx'] if 'red_fx' in M else M['tongue'],
                         coll, parent=self.anger, bevel_res=2)
        self.anger.scale = (0, 0, 0)

        # X eyes (for ERROR)
        self.xeyes = []
        for i, (x, z) in enumerate([(-0.42, 0.30), (0.345, 0.30)]):
            xe = L.new_empty(f'{nm}_XEye{i}', coll, parent=bc, loc=(x, -0.325, z), size=0.1)
            for k, (a, b) in enumerate([((-0.15, -0.20), (0.15, 0.20)), ((-0.15, 0.20), (0.15, -0.20))]):
                L.capsule_2d(f'{nm}_XEye{i}_{k}', a, b, 0.045, M['red_fx'], coll, parent=xe,
                             loc=(0, 0, 0), depth=0.035)
            xe.scale = (0, 0, 0)
            self.xeyes.append(xe)

    # ------------------------------------------------------------------ poses
    def reset_pose(self):
        self.body_ctrl.location = (0, 0, 0)
        self.body_ctrl.rotation_euler = (0, 0, 0)
        self.body_ctrl.scale = (1, 1, 1)
        for side, d in (('L', dict(pos=(-0.42, -0.225, 0.27), px=0.072, pz=-0.170)),
                        ('R', dict(pos=(0.345, -0.225, 0.27), px=-0.042, pz=-0.170))):
            e = self.eye[side]
            e.location = d['pos']
            e.scale = (1, 1, 1)
            e.rotation_euler = (0, -0.06 if side == 'L' else 0.065, 0)
            p = self.pupil[side]
            p.location = (d['px'], -0.060, d['pz'])
            p.scale = (1, 1, 1)
            p.rotation_euler = (0, 0, 0)
            self.lid[side].location = (0, -0.102, 0.84)
            self.lid[side].scale = (0, 0, 0)
            self.brow[side].scale = (0, 0, 0)
            self.brow[side].rotation_euler = (0, 0, 0)
            self.arc[side].scale = (0, 0, 0)
        self.nose.scale = (1, 1, 1)
        for b in self.blush:
            b.scale = (0, 0, 0)
        self.show_mouth('smile')
        self.tear.scale = (0, 0, 0)
        self.tear.location = (0, 0, 0)
        self.sweat.scale = (0, 0, 0)
        self.anger.scale = (0, 0, 0)
        for xe in self.xeyes:
            xe.scale = (0, 0, 0)

        # webp hero pose: pointing up with the left hand, right hand on hip
        self.set_arm('L', (-0.82, -0.05, -0.16), (-1.36, -0.055, -0.42),
                     (-1.29, -0.10, 0.13), (0, -0.10, 0), 'point')
        self.set_arm('R', (0.82, -0.04, -0.14), (1.32, -0.045, -0.43),
                     (0.875, -0.12, -0.72), (0, -2.30, 0), 'fist')
        self.set_leg('L', (-0.30, -0.05, -0.985), (-0.19, -0.08, -1.58),
                     foot_loc=(-0.215, -0.06, -1.83), foot_rot=(0, 0, -1.12))
        self.set_leg('R', (0.105, -0.04, -0.99), (0.07, -0.10, -1.57),
                     foot_loc=(0.085, -0.06, -1.83), foot_rot=(0, 0, -0.22))

    def show_mouth(self, kind):
        for k, e in self.mouths.items():
            e.scale = (1, 1, 1) if k == kind else (0, 0, 0)

    def set_eyes(self, open_l=1.0, open_r=1.0, lid_l=0.0, lid_r=0.0, px=0.0, pz=0.0,
                 pupil_scale=1.0, arc=False, brow=None, brow_rot_l=0.0, brow_rot_r=0.0,
                 brow_z_l=0.70, brow_z_r=0.70):
        """open_*: vertical eye scale; lid_*: 0..1 upper-lid closure; px/pz pupil offset."""
        for side, op, lid, dx, tilt, bx in (('L', open_l, lid_l, px + 0.02 * px, -0.06, -0.42),
                                            ('R', open_r, lid_r, px + 0.02 * px, 0.065, 0.345)):
            e = self.eye[side]
            zscale = max(0.04, op * (1.0 - 0.92 * lid))
            e.scale = (0, 0, 0) if arc else (1, 1, zscale)
            e.location = (e.location[0], e.location[1], 0.27)
            self.lid[side].location = (0, -0.102, 0.84)
            self.lid[side].scale = (0, 0, 0)
            self.arc[side].scale = (1, 1, 1) if arc else (0, 0, 0)
            base_px = 0.072 if side == 'L' else -0.042
            self.pupil[side].location = (base_px + dx, -0.060, -0.170 + pz)
            self.pupil[side].scale = (pupil_scale, 1, pupil_scale)
            self.pupil[side].rotation_euler = (0, 0, 0)
            if brow:
                b = self.brow[side]
                b.scale = (1, 1, 1)
                b.rotation_euler = (0, brow_rot_l if side == 'L' else brow_rot_r, 0)
                b.location = (bx, -0.295, brow_z_l if side == 'L' else brow_z_r)
            else:
                self.brow[side].scale = (0, 0, 0)

    def set_blush(self, on=True):
        for b in self.blush:
            b.scale = (1, 1, 1) if on else (0, 0, 0)


    # extra fx setters
    def set_tears(self, on=True, drop=0.0, alpha=1.0):
        self.tear.scale = (1, 1, 1) if on else (0, 0, 0)
        self.tear.location = (0, 0, -0.42 * drop)

    def set_sweat(self, s=1.0):
        self.sweat.scale = (s, s, s) if s > 0.01 else (0, 0, 0)

    def set_anger(self, s=1.0, rot=0.0):
        self.anger.scale = (s, s, s) if s > 0.01 else (0, 0, 0)
        self.anger.rotation_euler = (0, rot, 0)

    def set_xeyes(self, on=True):
        for xe in self.xeyes:
            xe.scale = (1, 1, 1) if on else (0, 0, 0)
