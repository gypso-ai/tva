"""Tiny expression -> Geometry Nodes compiler, plus the three face-feature node groups.

`V` wraps a float socket (or a python constant) and overloads arithmetic, so the shape
maths below reads like ordinary formulas while producing a live node tree.
All shapes are authored in the XZ plane (x = screen right, z = up, -y = toward camera).
"""
import bpy
import math

PI = math.pi


class V:
    def __init__(self, T, s):
        self.T, self.s = T, s

    def _op(self, op, *args):
        n = self.T.t.nodes.new('ShaderNodeMath')
        n.operation = op
        for i, a in enumerate((self,) + args):
            a = a.s if isinstance(a, V) else a
            if isinstance(a, (int, float)):
                n.inputs[i].default_value = float(a)
            else:
                self.T.t.links.new(a, n.inputs[i])
        return V(self.T, n.outputs[0])

    def __add__(self, o): return self._op('ADD', o)
    __radd__ = __add__
    def __mul__(self, o): return self._op('MULTIPLY', o)
    __rmul__ = __mul__
    def __sub__(self, o): return self._op('SUBTRACT', o)
    def __rsub__(self, o): return V(self.T, float(o))._op('SUBTRACT', self)
    def __truediv__(self, o): return self._op('DIVIDE', o)
    def __neg__(self): return self._op('MULTIPLY', -1.0)
    def __pow__(self, o): return self._op('POWER', o)
    def min(self, o): return self._op('MINIMUM', o)
    def max(self, o): return self._op('MAXIMUM', o)
    def abs(self): return self._op('ABSOLUTE')
    def sin(self): return self._op('SINE')
    def cos(self): return self._op('COSINE')
    def sqrt0(self): return self.max(0.0)._op('SQRT')
    def gt(self, o): return self._op('GREATER_THAN', o)
    def lt(self, o): return self._op('LESS_THAN', o)
    def mix(self, o, f): return self + (o - self) * f       # self at f=0, o at f=1
    def clamp(self, lo, hi): return self.max(lo).min(hi)


class Tree:
    def __init__(self, name):
        self.t = bpy.data.node_groups.new(name, 'GeometryNodeTree')
        self.t.is_modifier = True
        self.t.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
        self.gin = self.t.nodes.new('NodeGroupInput')
        self.gout = self.t.nodes.new('NodeGroupOutput')
        self.parts = []

    def inp(self, name, default=0.0):
        s = self.t.interface.new_socket(name, in_out='INPUT', socket_type='NodeSocketFloat')
        s.default_value = default
        return V(self, self.gin.outputs[name])

    def obj_input(self, name):
        self.t.interface.new_socket(name, in_out='INPUT', socket_type='NodeSocketObject')
        return self.gin.outputs[name]

    def node(self, typ, **props):
        n = self.t.nodes.new(typ)
        for k, v in props.items():
            setattr(n, k, v)
        return n

    def c(self, x): return V(self, float(x))

    def index(self): return V(self, self.node('GeometryNodeInputIndex').outputs[0])

    def xyz(self, x, y, z):
        n = self.node('ShaderNodeCombineXYZ')
        for i, a in enumerate((x, y, z)):
            a = a.s if isinstance(a, V) else a
            if isinstance(a, (int, float)):
                n.inputs[i].default_value = float(a)
            else:
                self.t.links.new(a, n.inputs[i])
        return n.outputs[0]

    def sep(self, vec):
        n = self.node('ShaderNodeSeparateXYZ')
        self.t.links.new(vec, n.inputs[0])
        return [V(self, o) for o in n.outputs]

    def setpos(self, geo, vec):
        n = self.node('GeometryNodeSetPosition')
        self.t.links.new(geo, n.inputs['Geometry'])
        self.t.links.new(vec, n.inputs['Position'])
        return n.outputs[0]

    def emit(self, geo, mat, smooth=False):
        if smooth:
            s = self.node('GeometryNodeSetShadeSmooth')
            self.t.links.new(geo, s.inputs[0])
            geo = s.outputs[0]
        m = self.node('GeometryNodeSetMaterial')
        self.t.links.new(geo, m.inputs['Geometry'])
        m.inputs['Material'].default_value = mat
        self.parts.append(m.outputs[0])

    # -- primitives -------------------------------------------------------
    def strip(self, n, fn):
        """n columns x 2 rows filled band. fn(s in 0..1, row in 0|1) -> (x, y, z)."""
        g = self.node('GeometryNodeMeshGrid')
        g.inputs['Size X'].default_value = 1.0
        g.inputs['Size Y'].default_value = 1.0
        g.inputs['Vertices X'].default_value = n
        g.inputs['Vertices Y'].default_value = 2
        px, py, _ = self.sep(self.node('GeometryNodeInputPosition').outputs[0])
        return self.setpos(g.outputs[0], self.xyz(*fn(px + 0.5, py + 0.5)))

    def polygon(self, n, fn):
        """Filled n-gon fan; fn(angle 0..2pi, index) -> (x, y, z)."""
        g = self.node('GeometryNodeMeshCircle', fill_type='NGON')
        g.inputs['Vertices'].default_value = n
        i = self.index()
        return self.setpos(g.outputs[0], self.xyz(*fn(i * (2 * PI / n), i)))

    def tube(self, n, fn, radius, prof=10):
        """Inked stroke with round caps; fn(s in 0..1)->(x,y,z); radius(s) -> V."""
        ln = self.node('GeometryNodeCurvePrimitiveLine')
        ln.inputs['End'].default_value = (1, 0, 0)
        rs = self.node('GeometryNodeResampleCurve')
        rs.inputs['Count'].default_value = n
        self.t.links.new(ln.outputs[0], rs.inputs[0])
        s = self.index() / float(n - 1)
        pos = self.setpos(rs.outputs[0], self.xyz(*fn(s)))
        rad = self.node('GeometryNodeSetCurveRadius')
        self.t.links.new(pos, rad.inputs['Curve'])
        r = radius(s) if callable(radius) else radius
        r = r if isinstance(r, V) else self.c(r)
        if isinstance(r.s, float):
            rad.inputs['Radius'].default_value = r.s
        else:
            self.t.links.new(r.s, rad.inputs['Radius'])
        circ = self.node('GeometryNodeCurvePrimitiveCircle')
        circ.inputs['Resolution'].default_value = prof
        circ.inputs['Radius'].default_value = 1.0
        cm = self.node('GeometryNodeCurveToMesh')
        self.t.links.new(rad.outputs[0], cm.inputs['Curve'])
        self.t.links.new(circ.outputs[0], cm.inputs['Profile Curve'])
        cm.inputs['Fill Caps'].default_value = True
        # Blender >= 5.0 takes the profile scale explicitly instead of from curve radius
        if 'Scale' in cm.inputs:
            ra = self.node('GeometryNodeInputRadius')
            self.t.links.new(ra.outputs[0], cm.inputs['Scale'])
        out = [cm.outputs[0]]
        for e in (0.0, 1.0):
            out.append(self.ball(fn(self.c(e)), radius(self.c(e)) if callable(radius) else radius))
        return out

    def ball(self, p, r):
        sp = self.node('GeometryNodeMeshUVSphere')
        sp.inputs['Segments'].default_value = 12
        sp.inputs['Rings'].default_value = 8
        r = r if isinstance(r, V) else self.c(r)
        x, y, z = self.sep(self.node('GeometryNodeInputPosition').outputs[0])
        return self.setpos(sp.outputs[0], self.xyz(x * r + p[0], y * r + p[1], z * r + p[2]))

    def finish(self):
        j = self.node('GeometryNodeJoinGeometry')
        for p in self.parts:
            self.t.links.new(p, j.inputs[0])
        self.t.links.new(j.outputs[0], self.gout.inputs[0])
        return self.t


# ---------------------------------------------------------------------------
# EYE
# ---------------------------------------------------------------------------
RX, CZ, HT, HB = 0.215, -0.22, 0.535, 0.130      # half width, equator, dome height, base depth


def eye_tree(M):
    T = Tree('MM_FaceRig_Eye')
    wide = T.inp('wide', 1.0)          # height multiplier of the dome
    lid = T.inp('lid')                 # 0 open .. 1 shut
    lslope = T.inp('lidSlope')         # + = right end higher
    lcurve = T.inp('lidCurve')
    low = T.inp('lowLid')              # 0 .. 1 lower lid / cheek push
    loslope = T.inp('lowSlope')
    locurve = T.inp('lowCurve')
    arc = T.inp('arc')                 # 1 = joyful closed "^" eye
    px, pz = T.inp('pupilX'), T.inp('pupilZ')
    ps = T.inp('pupilScale', 1.0)
    notch = T.inp('notch', 1.0)        # signature pie-cut highlight
    glint = T.inp('glint', 0.0)        # extra wet sparkle
    wet = T.inp('wet', 0.0)            # tear pool on the lower lid
    lash = T.inp('lash', 1.0)
    lash_dir = T.inp('lashDrop', 0.0)
    lw = T.inp('line', 0.021)
    heavy = T.inp('heavyLid', 0.0)     # extra weight on the upper lid line

    H = wide * HT
    tot = H + HB
    low_edge = low * tot + (CZ - HB - 0.03)
    k = ((low_edge - CZ) / H).clamp(0.0, 0.93)
    xl = (1.0 - k ** (2.0 / 0.88)).sqrt0() * RX       # where the dome meets the lower lid

    def bounds(x):
        t = (x / RX).clamp(-1.0, 1.0)
        q = 1.0 - t * t
        s = q.sqrt0()
        dome = s ** 0.88 * H + CZ
        base = CZ - s * HB
        lidl = (CZ + 0.05) + H - lid * (tot + 0.05) + lslope * t + lcurve * q
        lowl = low_edge + loslope * t + locurve * q
        bot = base.max(lowl).min(dome.max(base))
        top = dome.min(lidl).max(bot)
        az = q * 0.24 - 0.21
        return bot.mix(az, arc), top.mix(az, arc)

    ux = lambda s: ((s - 0.5) * PI).sin()                  # cosine spacing -> round corners

    def white(s, row):
        x = ux(s) * xl
        b, t = bounds(x)
        return x, 0.0, b.mix(t, row)
    T.emit(T.strip(56, white), M['white'])

    def inside(x, z, y):
        x = x.max(-(xl * 0.985)).min(xl * 0.985)
        b, t = bounds(x)
        return x, y, z.max(b).min(t)

    ps = ps * (1.0 - (arc * 1.6).min(1.0))             # nothing may peek out of a ^ eye
    prx, prz = ps * 0.112, ps * 0.195
    T.emit(T.polygon(72, lambda a, i: inside(a.cos() * prx + px, a.sin() * prz + pz, -0.006)),
           M['pupil'])

    # pie-cut: apex near the pupil centre, arc opening through its upper right edge
    NP = 14

    def pie(a, i):
        phi = (i - 1.0) * (math.radians(40) / (NP - 2)) + math.radians(45)
        r = i.gt(0.5) * notch * 1.12
        return inside(phi.cos() * r * prx + px + ps * 0.006, phi.sin() * r * prz + pz + ps * 0.028, -0.010)
    T.emit(T.polygon(NP, pie), M['white'])
    T.emit(T.polygon(20, lambda a, i: inside(a.cos() * glint * ps * 0.034 + px - ps * 0.040,
                                             a.sin() * glint * ps * 0.046 + pz - ps * 0.085, -0.012)),
           M['white'])
    T.emit(T.polygon(16, lambda a, i: inside(a.cos() * glint * ps * 0.017 + px + ps * 0.042,
                                             a.sin() * glint * ps * 0.024 + pz - ps * 0.118, -0.012)),
           M['white'])

    # tear pool hugging the lower lid
    def pool(s, row):
        x = ux(s) * xl * 0.985
        b, t = bounds(x)
        q = 1.0 - (x / RX) * (x / RX)
        return x, -0.015, b + ((t - b).min(wet * (q * 0.055 + 0.050)) * row)
    T.emit(T.strip(40, pool), M['tear_flat'])

    # ink
    def lower(s):
        x = ux(s) * xl
        return x, -0.014, bounds(x)[0]

    def upper(s):
        x = ux(s) * xl
        return x, -0.016, bounds(x)[1]
    for g in T.tube(56, lower, lw):
        T.emit(g, M['face_ink'])
    for g in T.tube(56, upper, lambda s: lw + heavy * 0.012 * (1.0 - ux(s).abs() ** 6.0) + arc * 0.008):
        T.emit(g, M['face_ink'])

    # lashes ride on the upper lid
    for tx, dx, dz in ((-0.58, -0.052, 0.074), (-0.12, -0.014, 0.090), (0.36, 0.044, 0.078)):
        x = xl * tx
        z = bounds(x)[1]
        dzz = lash * dz * (1.0 - lash_dir * 1.7)
        for g in T.tube(5, lambda s, x=x, z=z, dx=dx, dzz=dzz:
                        (x + s * lash * dx, -0.012, z + s * dzz),
                        lambda s: lash.min(1.0) * (0.0155 - s * 0.005), prof=8):
            T.emit(g, M['face_ink'])
    return T.finish()


# ---------------------------------------------------------------------------
# BROW
# ---------------------------------------------------------------------------
def brow_tree(M):
    T = Tree('MM_FaceRig_Brow')
    show = T.inp('show')
    z, slope, arch = T.inp('z'), T.inp('slope'), T.inp('arch', 0.05)
    x0 = T.inp('x')
    thick = T.inp('thick', 0.030)
    ln = T.inp('length', 0.20)
    peak = T.inp('peak', 0.0)      # shifts arch toward the outer / inner end

    def f(s):
        t = s * 2.0 - 1.0
        q = 1.0 - t * t
        return t * ln * show + x0, 0.0, z + slope * t + arch * q * (1.0 + peak * t)
    for g in T.tube(26, f, lambda s: show * thick * ((1.0 - (s * 2.0 - 1.0) ** 2.0) * 0.45 + 0.55)):
        T.emit(g, M['face_ink'])
    return T.finish()


# ---------------------------------------------------------------------------
# MOUTH
# ---------------------------------------------------------------------------
def mouth_tree(M):
    T = Tree('MM_FaceRig_Mouth')
    x0, z0 = T.inp('x'), T.inp('z')
    w = T.inp('width', 0.2)
    sl, sr = T.inp('smileL'), T.inp('smileR')       # corner lift (screen left / right)
    tilt = T.inp('tilt')
    up, dn = T.inp('up'), T.inp('down')
    sq = T.inp('square', 2.0)
    wave, wph = T.inp('wave'), T.inp('wavePhase')
    teeth = T.inp('teeth')
    grit = T.inp('grit')
    tongue = T.inp('tongue')
    lw = T.inp('line', 0.026)
    dimple = T.inp('dimple')
    lip = T.inp('lipLine')

    def mid(t):
        sm = sl.mix(sr, (t + 1.0) * 0.5)
        return z0 + sm * (t * t - 0.35) + tilt * t + ((t * 7.6 + wph).sin()) * wave

    def bounds(t):
        p = (1.0 - t.abs() ** sq).sqrt0()
        m = mid(t)
        return m - dn * p, m + up * p

    ut = lambda s: ((s - 0.5) * PI).sin()

    def fill(s, row):
        t = ut(s)
        b, a = bounds(t)
        return t * w + x0, 0.0, b.mix(a, row)
    T.emit(T.strip(56, fill), M['mouth_flat'])

    def teeth_f(s, row):
        t = ut(s) * 0.985
        b, a = bounds(t)
        return t * w + x0, -0.008, a.mix(b.max(a - teeth), 1.0 - row)
    T.emit(T.strip(56, teeth_f), M['teeth_flat'])

    def tongue_f(a, i):
        gap = ((up + dn) * 12.0).min(1.0)              # vanishes when the lips close
        t = (a.cos() * gap * 0.62 + 0.04).clamp(-1.0, 1.0)
        b, u = bounds(t)
        b0, u0 = bounds(T.c(0.0) + 0.04)
        z = b0 + a.sin() * tongue * (u0 - b0) * 0.42 + (u0 - b0) * 0.06
        return t * w + x0, -0.005, z.max(b).min(u)
    T.emit(T.polygon(48, tongue_f), M['tongue_flat'])

    # clenched-teeth lines
    def midline(s):
        t = (s * 2.0 - 1.0) * 0.97
        b, a = bounds(t)
        return t * w + x0, -0.010, (a + b) * 0.5
    for g in T.tube(30, midline, grit * 0.010, prof=6):
        T.emit(g, M['face_ink'])
    for tt in (-0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75):
        b, a = bounds(T.c(0.0) + tt)
        for g in T.tube(3, lambda s, b=b, a=a, tt=tt: (w * tt + x0, -0.010, b.mix(a, s)),
                        grit * 0.0085, prof=6):
            T.emit(g, M['face_ink'])

    # lip strokes
    for k in (0, 1):
        def lipf(s, k=k):
            t = ut(s)
            return t * w + x0, -0.014, bounds(t)[k]
        for g in T.tube(56, lipf, lw):
            T.emit(g, M['face_ink'])

    # dimples (happy cheeks) and the little pout crease below the lip
    for sgn in (-1.0, 1.0):
        zc = mid(T.c(0.0) + sgn)
        for g in T.tube(9, lambda s, zc=zc, sgn=sgn:
                        (w * sgn + x0 + ((s - 0.5) * (s - 0.5) * -0.14 + 0.030) * sgn * dimple, -0.014,
                         zc + (s - 0.42) * 0.115 * dimple), dimple * 0.018, prof=8):
            T.emit(g, M['face_ink'])
    b0 = bounds(T.c(0.0) + 0.0)[0]
    for g in T.tube(11, lambda s: ((s - 0.5) * 0.15 * lip + x0, -0.014,
                                   b0 - 0.085 + (s - 0.5) * (s - 0.5) * -0.12), lip * 0.016, prof=8):
        T.emit(g, M['face_ink'])
    return T.finish()


# ---------------------------------------------------------------------------
# LIMBS (rubber-hose arm / leg that follow control empties)
# ---------------------------------------------------------------------------
def limb_tree(name, root, tip_local, mats, elbow=True, side=1.0, rest_len=0.55):
    """mats: [(material, radius, y offset)]. root = shoulder / hip in body space."""
    T = Tree(name)
    tip_o = T.obj_input('Tip')
    el_o = T.obj_input('Elbow') if elbow else None

    def info(sock):
        n = T.node('GeometryNodeObjectInfo', transform_space='RELATIVE')
        T.t.links.new(sock, n.inputs['Object'])
        return n
    ti = info(tip_o)
    tp = T.node('FunctionNodeTransformPoint')
    tp.inputs['Vector'].default_value = tip_local
    T.t.links.new(ti.outputs['Transform'], tp.inputs['Transform'])
    tip = T.sep(tp.outputs[0])
    if elbow:
        el = T.sep(info(el_o).outputs['Location'])
        h0 = [r + (e - r) * 0.78 for e, r in zip(el, root)]
        h1 = [w + (e - w) * 0.78 for e, w in zip(el, tip)]
    else:
        d = [w - r for w, r in zip(tip, root)]
        ln = (d[0] * d[0] + d[1] * d[1] + d[2] * d[2]).sqrt0()
        slack = (rest_len - ln).max(0.0) * 1.5
        h0 = [r + dd * 0.42 for r, dd in zip(root, d)]
        h1 = [w - dd * 0.42 for w, dd in zip(tip, d)]
        h0[0] = h0[0] + slack * side
        h1[0] = h1[0] + slack * side
        h0[1] = h0[1] - slack * 0.6
    for mat, rad, dy in mats:
        def bez(s):
            u = 1.0 - s
            out = []
            for k in range(3):
                p = u * u * u * root[k] + u * u * s * 3.0 * h0[k] + u * s * s * 3.0 * h1[k] + s * s * s * tip[k]
                out.append(p + dy if k == 1 else p)
            return tuple(out)
        for g in T.tube(30, bez, rad, prof=16):
            T.emit(g, mat, smooth=True)
    return T.finish()
