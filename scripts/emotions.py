"""The eight expressions of emotional.png, acted with the whole body.

Face channels are MediaPipe blendshape names (Left/Right = the character's own left/right,
so `Left` is the screen-right eye).  Limb channels use screen sides: `L.` = screen left.

Each clip is LENGTH frames, starts and ends on the neutral pose, and only stores keys at
the real pose changes, so it stays easy to retime in the Graph Editor.

Three layers per emotion:
  face   FACS action units (see the comment on each clip)
  limbs  weight shifts, steps and hand gestures; the body leads, hands and feet arrive later
  dial   the clock itself: tilt, coin spin (root.rz) and hour marks (x_dialTurn / x_dialPulse)
"""
from math import pi

LENGTH = 108

EASE = {                       # name -> (interpolation, easing)
    'inout': ('SINE', 'EASE_IN_OUT'), 'soft': ('CUBIC', 'EASE_IN_OUT'), 'out': ('CUBIC', 'EASE_OUT'),
    'in': ('QUAD', 'EASE_IN'), 'pop': ('BACK', 'EASE_OUT'), 'spring': ('ELASTIC', 'EASE_OUT'),
    'lin': ('LINEAR', 'AUTO'), 'hold': ('CONSTANT', 'AUTO'),
}

# transform channels; their rest values are read from the rig in build.py
XFORM = [p + a for p, axes in (('root.', 'x rz'), ('body.', 'x y z rx ry rz sx sy sz'),
                               ('L.', 'x y z rx ry rz'), ('R.', 'x y z rx ry rz'), ('Le.', 'x y z'),
                               ('Re.', 'x y z'), ('Lf.', 'x y z rx ry rz'), ('Rf.', 'x y z rx ry rz'))
         for a in axes.split()]


class Clip:
    def __init__(self, name, label, rest, peak):
        self.name, self.label, self.peak = name, label, peak
        self.rest = dict(rest)
        self.cur = dict(rest)
        self.keys = {k: [[0, v, 'lin']] for k, v in rest.items()}

    def to(self, f0, f1, ease='inout', _=None, **ch):
        """Move channels from wherever they are at f0 to new values at f1, then hold."""
        ch.update(_ or {})
        for k, v in ch.items():
            ks = self.keys[k]
            assert ks[-1][0] <= f0, (self.name, k, 'overlaps', ks[-1][0], f0)
            if ks[-1][0] == f0:
                ks[-1][2] = ease
            else:
                ks.append([f0, self.cur[k], ease])
            ks.append([f1, float(v), 'lin'])
            self.cur[k] = float(v)

    def osc(self, k, f0, f1, amp, period, sign=1, decay=1.0):
        """Sine wobble around the current value; returns to it at the end."""
        base, f = self.cur[k], f0
        n = max(2, int(round((f1 - f0) / (period / 2.0))))
        h = (f1 - f0) / n
        for i in range(n):
            tgt = base if i == n - 1 else base + sign * amp * (decay ** i)
            self.to(f, f + h, 'inout', {k: tgt})
            sign, f = -sign, f + h

    def blink(self, f, shut=2, hold=1, opn=3, amt=1.0):
        l, r = self.cur['eyeBlinkLeft'], self.cur['eyeBlinkRight']
        self.to(f, f + shut, 'in', eyeBlinkLeft=amt, eyeBlinkRight=amt)
        self.to(f + shut + hold, f + shut + hold + opn, 'out', eyeBlinkLeft=l, eyeBlinkRight=r)

    def gaze(self, f0, f1, x, z, ease='out'):
        """x: -1 screen left .. +1 screen right; z: -1 down .. +1 up."""
        r, l, u, d = max(x, 0), max(-x, 0), max(z, 0), max(-z, 0)
        self.to(f0, f1, ease, eyeLookOutLeft=r, eyeLookInRight=r, eyeLookInLeft=l, eyeLookOutRight=l,
                eyeLookUpLeft=u, eyeLookUpRight=u, eyeLookDownLeft=d, eyeLookDownRight=d)

    # -- hands ---------------------------------------------------------------
    def arm(self, f0, f1, side, elbow, hand, ry, ease='pop', rx=0.0, rz=0.0, lag=0):
        """The elbow leads; `lag` lets the hand arrive later (overlap)."""
        e, h = side + 'e.', side + '.'
        self.to(f0, f1, ease, {e + 'x': elbow[0], e + 'y': elbow[1], e + 'z': elbow[2]})
        self.to(f0 + lag, f1 + lag, ease, {h + 'x': hand[0], h + 'y': hand[1], h + 'z': hand[2],
                                           h + 'rx': rx, h + 'ry': ry, h + 'rz': rz})

    def glove(self, f, side, kind):
        k = 'x_gloveRight' if side == 'L' else 'x_gloveLeft'
        self.to(f, f + 1, 'hold', {k: {'fist': 0, 'open': 1, 'point': 2}[kind]})

    # -- body ----------------------------------------------------------------
    def body(self, f0, f1, ease='inout', **kw):
        self.to(f0, f1, ease, {'body.' + k: v for k, v in kw.items()})

    def squash(self, f0, f1, s, ease='inout', **kw):
        """s < 1 squashes, > 1 stretches; keeps volume."""
        w = 1.0 + (1.0 - s) * 0.65
        self.body(f0, f1, ease, sz=s, sx=w, sy=w, **kw)

    def coin(self, f0, f1, turns=1, ease='soft'):
        """Spin the whole clock like a coin, then silently unwind (same picture)."""
        self.to(f0, f1, ease, {'root.rz': 2 * pi * turns})
        self.to(f1, f1 + 1, 'hold', {'root.rz': 0.0})

    # -- feet: offsets from the planted rest pose; rx < 0 lifts the toe, rx > 0 the heel ----
    def foot(self, f0, f1, side, ease='inout', **kw):
        p = side + 'f.'
        self.to(f0, f1, ease, {p + k: self.rest[p + k] + v for k, v in kw.items()})

    def feet(self, f0, f1, z, ease='inout'):
        self.foot(f0, f1, 'L', ease, z=z)
        self.foot(f0, f1, 'R', ease, z=z)

    def step(self, f0, f1, side, h=0.10, **kw):
        """Lift, travel, plant."""
        m = (f0 + f1) / 2.0
        p = side + 'f.'
        mid = {k: (self.cur[p + k] - self.rest[p + k] + v) / 2.0 for k, v in kw.items()}
        end = {'z': 0.0, 'rx': 0.0, 'ry': 0.0, **kw}
        self.foot(f0, m, side, 'out', **{**mid, 'z': h, 'rx': 0.30})
        if 'ry' not in kw:
            end.pop('ry')
        self.foot(m, f1, side, 'in', **end)

    def tap(self, f, side, amp=0.42, dn=3, up=2):
        base = self.cur[side + 'f.rx'] - self.rest[side + 'f.rx']
        self.foot(f, f + dn, side, 'out', rx=base - amp)
        self.foot(f + dn, f + dn + up, side, 'in', rx=base)

    # -- dial ----------------------------------------------------------------
    def dial(self, f0, f1, hours, ease='soft'):
        self.to(f0, f1, ease, x_dialTurn=self.cur['x_dialTurn'] + hours)

    def tick(self, f, hours=1, n=3):
        """One mechanical clock tick."""
        self.dial(f, f + n, hours, 'pop')

    def unwind(self, f):
        """Any multiple of 3 hours looks identical to 0, so reset without a visible move."""
        assert abs(self.cur['x_dialTurn'] % 3) < 1e-6, (self.name, self.cur['x_dialTurn'])
        self.to(f, f + 1, 'hold', x_dialTurn=0.0)

    def home(self, f0=95, f1=LENGTH - 1, ease='soft', skip=()):
        """Everything that is not neutral returns to neutral."""
        for k, v in self.rest.items():
            if k in skip or abs(self.cur[k] - v) < 1e-6:
                continue
            s = max(f0, self.keys[k][-1][0])
            if k.startswith('x_glove'):
                m = int((s + f1) / 2)
                self.to(m, m + 1, 'hold', {k: v})
            else:
                self.to(s, f1, ease, {k: v})


def two(n, v):
    """Both sides at once: two('mouthSmile', 1)."""
    return {n + 'Left': v, n + 'Right': v}


# ---------------------------------------------------------------------------
def happy(c):
    """AU6 + 12 + 25/26.  Body: open palms and heel-dig from the TVA poster, then a toe-bounce."""
    c.to(0, 6, 'inout', two('eyeBlink', 0.55))
    c.squash(0, 6, 0.91, z=-0.10)
    c.body(0, 6, rz=0.12, ry=-0.05)
    c.arm(0, 6, 'L', (-1.24, -0.12, -0.60), (-0.95, -0.24, -0.86), -2.70, 'inout')
    c.arm(0, 6, 'R', (1.24, -0.12, -0.60), (0.95, -0.24, -0.86), 2.70, 'inout')
    # beat 1: "ta-da!"
    c.to(6, 12, 'pop', {**two('eyeBlink', 0.0), **two('eyeWide', 0.35)})
    c.to(7, 14, 'pop', {**two('mouthSmile', 1.0), **two('mouthDimple', 1.0)}, jawOpen=0.55, x_teeth=1.25)
    c.to(9, 17, 'out', two('cheekSquint', 0.50), x_blush=1.0)
    c.squash(6, 11, 1.07, 'out', z=0.10)
    c.squash(11, 18, 1.0, 'inout', z=-0.02)
    c.body(6, 16, 'pop', ry=0.10, rz=-0.10, x=-0.07)
    c.glove(8, 'L', 'open')
    c.glove(8, 'R', 'open')
    c.arm(6, 16, 'L', (-1.34, -0.05, -0.36), (-1.46, -0.14, 0.24), -0.80, lag=1)
    c.arm(7, 17, 'R', (1.34, -0.05, -0.36), (1.46, -0.14, 0.24), 0.80, lag=1)
    c.step(8, 16, 'R', 0.16, x=0.20, y=-0.18, rx=-0.55, rz=0.30)
    c.to(7, 12, 'pop', x_dialPulse=1.0)
    c.to(12, 20, 'inout', x_dialPulse=0.0)
    c.dial(7, 22, 3, 'out')
    # weight rolls to the other hip, other heel digs in, arms trade height
    c.squash(24, 28, 0.96, z=-0.07)
    c.squash(28, 35, 1.0, 'pop', z=-0.02)
    c.body(24, 35, 'soft', ry=-0.10, rz=0.12, x=0.09)
    c.step(23, 29, 'R', 0.10, x=0.02, y=0.0, rz=0.0)
    c.step(27, 34, 'L', 0.14, x=-0.18, y=-0.18, rx=-0.55, rz=-0.30)
    c.arm(24, 34, 'L', (-1.36, -0.05, -0.08), (-1.44, -0.14, 0.52), -0.42, 'soft', lag=1)
    c.arm(24, 34, 'R', (1.32, -0.05, -0.50), (1.52, -0.14, 0.00), 1.05, 'soft', lag=1)
    c.blink(27)
    c.osc('L.ry', 35, 44, 0.24, 9)
    c.osc('R.ry', 35, 44, 0.24, 9)
    # beat 2: giggle -- ^ ^, one hand flies to the cheek, she bounces on her toes
    c.step(42, 47, 'L', 0.08, x=0.0, y=0.0, rz=0.0)
    c.arm(45, 53, 'R', (1.38, -0.22, -0.40), (0.92, -0.42, -0.10), -0.30, 'out', lag=1)
    c.arm(45, 54, 'L', (-1.36, -0.05, -0.48), (-1.46, -0.12, -0.52), -1.95, 'out', lag=1)
    c.body(44, 50, 'soft', x=0.0, rz=-0.16)
    c.to(45, 49, 'out', x_eyeSmile=1.0, x_blush=1.2)
    for i, f in enumerate((47, 57, 67)):
        c.squash(f, f + 3, 0.94, z=-0.08)
        c.squash(f + 3, f + 6, 1.04, 'out', z=0.12)
        for s in 'LR':
            c.foot(f + 2, f + 5, s, 'out', z=0.05, rx=0.42)
            c.foot(f + 6, f + 9, s, 'in', z=0.0, rx=0.0)
        c.squash(f + 6, f + 9, 1.0, 'in', z=-0.01)
        c.body(f, f + 9, ry=(0.09, -0.05, 0.09)[i])
        c.to(f + 1, f + 5, 'inout', jawOpen=0.88)
        c.to(f + 5, f + 9, 'inout', jawOpen=0.66)
        c.tick(f + 2, 1, 4)
    c.osc('L.ry', 55, 77, 0.34, 10)
    c.osc('R.ry', 55, 77, 0.16, 6)
    c.to(77, 82, 'out', x_eyeSmile=0.0, jawOpen=0.55, x_blush=1.0)
    # cheeky back-kick and a small wave to finish
    c.arm(78, 85, 'R', (1.38, -0.08, -0.12), (1.46, -0.16, 0.46), 0.22, 'out')
    c.foot(79, 85, 'L', 'out', x=-0.16, y=0.12, z=0.24, rx=0.95, ry=0.30)
    c.body(78, 85, 'soft', ry=0.08, rz=-0.08)
    c.osc('R.ry', 85, 95, 0.34, 5)
    c.foot(91, 97, 'L', 'in', x=0.0, y=0.0, z=0.0, rx=0.0, ry=0.0)
    c.unwind(96)
    c.home()


def suspicious(c):
    """AU4 (one side) + 2 (other) + 7 + 14.  Body: turned shoulder, creeping step, wagging finger."""
    c.blink(2)
    c.to(6, 13, 'pop', x_browShowLeft=1, x_browShowRight=1, browDownRight=0.85, x_browSlopeRight=-0.25,
         browOuterUpLeft=0.85, x_browThick=1.25)
    c.to(8, 15, 'out', eyeBlinkRight=0.36, x_lidTiltRight=-0.22, eyeSquintRight=0.75,
         eyeBlinkLeft=0.20, eyeSquintLeft=0.55, x_lidHeavy=0.8, x_lash=0.55, x_pupilScale=0.86)
    c.to(9, 17, 'out', mouthSmileRight=0.0, mouthSmileLeft=0.22, mouthFrownRight=0.12,
         mouthLeft=0.35, x_mouthTilt=0.22, x_mouthWidth=-0.15, mouthPressLeft=0.75)
    # recoil, turn the shoulder, eyes stay: side-eye
    c.body(5, 11, 'out', rx=-0.10, x=-0.06)
    c.body(5, 18, 'soft', rz=-0.42, ry=0.05)
    c.body(11, 20, 'soft', rx=0.05, x=-0.03)
    c.gaze(10, 16, 0.75, 0.10)
    c.step(8, 15, 'L', 0.09, x=-0.10, rz=-0.25)
    c.glove(12, 'L', 'point')
    c.arm(6, 18, 'L', (-1.24, -0.20, -0.72), (-0.36, -0.46, -0.84), 0.30, 'soft', lag=1)
    c.arm(6, 18, 'R', (1.36, -0.05, -0.45), (0.98, -0.16, -0.70), -2.30, 'soft', lag=1)
    for f in (21, 28):
        c.osc('L.ry', f, f + 6, 0.16, 6)
    c.tap(21, 'R', 0.38)
    c.tap(27, 'R', 0.38)
    # slow scan: the dial creeps along with the eyes, one mark at a time
    c.gaze(32, 42, -0.85, 0.0, 'inout')
    c.body(33, 46, 'soft', rz=0.10, ry=-0.03)
    for f in (33, 38, 43):
        c.tick(f, -1, 4)
    # snap back
    c.gaze(54, 57, 1.0, 0.10)
    c.to(55, 60, 'pop', browOuterUpLeft=1.15, browDownRight=1.05, eyeBlinkRight=0.44)
    c.body(54, 60, 'pop', rz=-0.44, ry=0.06)
    c.tick(55, 3, 5)
    # creep in, low and close, and wag a finger
    c.step(61, 68, 'R', 0.16, x=0.06, y=-0.42, rz=-0.25)
    c.step(68, 75, 'L', 0.14, x=-0.10, y=-0.36, rz=-0.10)
    c.squash(61, 75, 0.965, 'soft', rx=0.16, y=-0.62, z=-0.07, ry=0.10)
    c.body(62, 74, 'soft', rz=-0.26)
    c.to(64, 74, 'soft', eyeSquintLeft=0.95, eyeSquintRight=1.0, eyeBlinkLeft=0.27, x_mouthTilt=0.36)
    c.glove(65, 'R', 'point')
    c.arm(62, 71, 'R', (1.36, -0.20, -0.62), (1.10, -0.55, -0.16), 0.0, 'pop')
    c.osc('R.ry', 72, 92, 0.32, 7)
    c.osc('body.ry', 75, 91, 0.025, 7)
    c.step(94, 100, 'R', 0.09, x=0.0, y=0.0, rz=0.0)
    c.step(97, 103, 'L', 0.09, x=0.0, y=0.0, rz=0.0)
    c.home(93)


def excited(c):
    """AU1+2 + 5 + 6 + 12 + 27.  Body: star jump, coin spin, running on the spot, star jump."""
    c.to(0, 6, 'inout', {**two('eyeBlink', 1.0), **two('eyeSquint', 0.8)}, mouthPucker=0.5)
    c.squash(0, 7, 0.82, z=-0.20)
    c.arm(0, 7, 'L', (-1.24, 0.05, -0.62), (-1.06, 0.10, -0.96), -2.60, 'soft')
    c.arm(0, 7, 'R', (1.24, 0.05, -0.62), (1.06, 0.10, -0.96), 2.60, 'soft')
    c.glove(8, 'L', 'open')
    c.glove(8, 'R', 'open')
    c.to(7, 11, 'pop', {**two('eyeBlink', 0.0), **two('eyeSquint', 0.0), **two('eyeWide', 1.0),
                        **two('x_browShow', 1.0), **two('browOuterUp', 1.0)}, browInnerUp=0.75,
         x_browThick=1.15, x_glint=1.25, x_pupilScale=1.10, x_lash=1.15)
    c.to(7, 12, 'pop', {**two('mouthSmile', 1.0), **two('mouthDimple', 0.7), **two('mouthUpperUp', 0.4)},
         mouthPucker=0.0, jawOpen=1.0, x_tongue=1.1, x_teeth=1.05, x_blush=1.0)

    def star(f, h):
        """legs and arms fly apart, dial marks burst outward"""
        c.squash(f, f + 5, 1.07, 'out', z=h)
        for s, d in (('L', -1), ('R', 1)):
            c.foot(f, f + 5, s, 'out', x=0.34 * d, z=h + 0.06, ry=-0.50 * d)
            c.foot(f + 5, f + 9, s, 'in', x=0.0, z=0.0, ry=0.0)
        c.squash(f + 5, f + 10, 0.88, 'in', z=-0.12)
        c.to(f, f + 4, 'pop', x_dialPulse=1.3)
        c.to(f + 5, f + 10, 'inout', x_dialPulse=0.0)

    c.arm(7, 13, 'L', (-1.32, -0.05, 0.26), (-1.46, -0.12, 0.74), -0.50)
    c.arm(7, 13, 'R', (1.32, -0.05, 0.26), (1.46, -0.12, 0.74), 0.50)
    star(7, 0.34)
    c.dial(7, 22, 6, 'out')
    c.osc('L.ry', 14, 20, 0.30, 6)
    c.osc('R.ry', 14, 20, 0.30, 6, sign=-1)
    # coin spin: arms tuck for speed, open again to brake
    c.arm(19, 24, 'L', (-1.18, -0.10, -0.62), (-0.88, -0.36, -0.52), -0.10, 'soft', lag=1)
    c.arm(19, 24, 'R', (1.18, -0.10, -0.62), (0.88, -0.36, -0.52), 0.10, 'soft', lag=1)
    c.squash(23, 29, 1.09, 'out', z=0.30)
    c.feet(23, 29, 0.30, 'out')
    c.coin(22, 37, 1)
    c.squash(30, 36, 0.90, 'in', z=-0.10)
    c.feet(30, 35, 0.0, 'in')
    c.arm(32, 38, 'L', (-1.36, -0.05, -0.02), (-1.56, -0.12, 0.40), -0.75)
    c.arm(32, 38, 'R', (1.36, -0.05, -0.02), (1.56, -0.12, 0.40), 0.75)
    c.squash(36, 41, 1.0, 'pop', z=0.0)
    c.osc('body.ry', 37, 46, 0.08, 6, decay=0.6)
    # can't-contain-it: fists under the chin, feet running on the spot
    c.glove(46, 'L', 'fist')
    c.glove(46, 'R', 'fist')
    c.arm(45, 51, 'L', (-1.22, -0.25, -0.66), (-0.52, -0.46, -0.70), 0.30, 'out')
    c.arm(45, 51, 'R', (1.22, -0.25, -0.66), (0.52, -0.46, -0.70), -0.30, 'out')
    c.to(46, 51, 'out', two('cheekSquint', 0.35), jawOpen=0.62, x_glint=1.5, x_pupilScale=1.25)
    c.squash(46, 51, 0.96, z=-0.04)
    for i in range(6):
        f, s = 49 + i * 4, 'LR'[i % 2]
        c.foot(f, f + 2, s, 'out', z=0.17, rx=0.60)
        c.foot(f + 2, f + 4, s, 'in', z=0.0, rx=0.0)
        c.body(f, f + 4, ry=0.055 * (1 if s == 'L' else -1), x=0.035 * (1 if s == 'L' else -1))
    c.osc('L.z', 51, 73, 0.045, 4)
    c.osc('R.z', 51, 73, 0.045, 4, sign=-1)
    c.dial(49, 73, 12, 'lin')
    c.to(68, 74, 'in', two('cheekSquint', 0.0), x_glint=1.25, x_pupilScale=1.1)
    # final star jump
    c.squash(73, 77, 0.83, z=-0.19, ry=0.0, x=0.0)
    c.glove(78, 'L', 'open')
    c.glove(78, 'R', 'open')
    c.arm(76, 82, 'L', (-1.30, -0.05, 0.32), (-1.38, -0.12, 0.84), -0.30)
    c.arm(76, 82, 'R', (1.30, -0.05, 0.32), (1.38, -0.12, 0.84), 0.30)
    c.to(76, 80, 'pop', jawOpen=1.08)
    star(77, 0.36)
    c.dial(77, 92, 6, 'out')
    c.squash(87, 93, 1.0, 'pop', z=0.0)
    c.osc('L.ry', 82, 95, 0.32, 6)
    c.osc('R.ry', 82, 95, 0.32, 6, sign=-1)
    c.blink(96)
    c.unwind(94)
    c.home(95)


def angry(c):
    """AU4 + 5/7 + 10 + 15 + 23, then clenched teeth.  Body: stomps, pumping fists, pointing at you."""
    c.to(2, 14, 'soft', {**two('browDown', 0.75), **two('x_browShow', 1.0)}, x_browThick=1.5, x_lash=0.0)
    c.to(4, 16, 'soft', {**two('eyeBlink', 0.20), **two('x_lidTilt', -0.42), **two('mouthSmile', 0.0),
                         **two('mouthFrown', 0.85)}, x_pupilScale=0.78, x_lidHeavy=1.0)
    c.to(6, 30, 'in', x_rage=1.0)
    # she winds up like a spring: sinks, feet plant wide, fists rise, marks start to rattle
    c.body(4, 26, 'soft', rx=0.10, z=-0.09)
    c.step(8, 14, 'L', 0.10, x=-0.12)
    c.step(14, 20, 'R', 0.10, x=0.14)
    c.arm(6, 20, 'L', (-1.40, -0.05, -0.66), (-1.30, -0.20, -0.22), -0.22, 'soft')
    c.arm(6, 20, 'R', (1.40, -0.05, -0.66), (1.30, -0.20, -0.22), 0.22, 'soft')
    c.osc('body.x', 14, 30, 0.012, 4)
    c.osc('x_dialTurn', 14, 30, 0.10, 4)
    # boil over
    c.to(30, 34, 'pop', {**two('browDown', 1.12), **two('eyeBlink', 0.27), **two('x_lidTilt', -0.60),
                         **two('eyeSquint', 0.5), **two('noseSneer', 1.0)}, x_browThick=1.85, x_pupilScale=0.62)
    c.to(30, 34, 'pop', {**two('mouthStretch', 1.0), **two('mouthFrown', 0.62), **two('mouthUpperUp', 0.9)},
         jawOpen=0.36, x_mouthSquare=1.0, x_grit=1.0, x_teeth=3.0, x_tongue=0.0)
    c.to(31, 40, 'spring', x_vein=1.15)
    c.to(30, 34, 'pop', x_dialPulse=1.3)
    c.to(34, 64, 'inout', x_dialPulse=0.5)
    c.squash(30, 34, 1.07, 'out', z=0.07, rx=0.02)
    c.squash(34, 38, 0.98, z=-0.05, rx=0.14)
    c.osc('x_dialTurn', 31, 63, 0.28, 3)
    c.to(32, 54, 'lin', x_steam=1.0)
    c.to(54, 55, 'hold', x_steam=0.0)
    # fists hammer the air while the feet stomp left - right - left
    c.arm(30, 34, 'L', (-1.44, -0.05, -0.36), (-1.36, -0.24, 0.16), -0.10)
    c.arm(30, 34, 'R', (1.44, -0.05, -0.36), (1.36, -0.24, 0.16), 0.10)
    for i, s in enumerate('RLR'):
        f, d = 37 + i * 8, (1 if s == 'R' else -1)
        o = 'L' if s == 'R' else 'R'
        c.foot(f, f + 4, s, 'out', z=0.27, rx=-0.15)
        c.body(f, f + 4, 'out', ry=-0.13 * d, x=-0.06 * d)
        c.to(f, f + 4, 'out', {s + '.z': 0.22, o + '.z': -0.10})
        c.foot(f + 4, f + 6, s, 'in', z=0.0, rx=0.0)
        c.squash(f + 4, f + 6, 0.90, 'in', z=-0.13)
        c.body(f + 4, f + 6, 'in', ry=0.04 * d)
        c.to(f + 4, f + 6, 'in', {s + '.z': -0.18})
        c.squash(f + 6, f + 8, 0.99, 'out', z=-0.05)
    # jaw locks into the hard frown; she leans in and points straight at you
    c.to(64, 69, 'soft', {**two('mouthStretch', 0.25), **two('mouthFrown', 1.15), **two('mouthUpperUp', 0.0)},
         jawOpen=0.0, x_grit=0.0, x_teeth=1.0, mouthShrugLower=0.9)
    c.to(69, 70, 'lin', x_mouthSquare=0.0)
    c.body(63, 70, 'pop', rx=0.17, y=-0.45, rz=0.20, ry=-0.04, x=0.0)
    c.arm(62, 70, 'R', (1.36, -0.05, -0.40), (0.98, -0.14, -0.70), -2.30, 'soft')
    c.glove(65, 'L', 'point')
    c.arm(62, 69, 'L', (-1.40, -0.30, -0.40), (-1.14, -0.70, -0.02), 0.28, 'pop', rx=0.42)
    for f in (72, 79, 86):
        c.to(f, f + 2, 'out', {'L.y': -1.00, 'L.z': -0.16, 'L.rx': 0.75})
        c.to(f + 2, f + 5, 'inout', {'L.y': -0.70, 'L.z': -0.02, 'L.rx': 0.42})
    for f in (71, 77, 83):
        c.tap(f, 'R', 0.36)
    c.to(66, 88, 'lin', x_steam=1.0)
    c.to(88, 89, 'hold', x_steam=0.0)
    for f in (44, 56, 70, 80):
        c.osc('x_vein', f, f + 8, 0.28, 8)
    c.osc('body.x', 71, 91, 0.010, 4)
    c.osc('x_dialTurn', 66, 90, 0.10, 4)
    c.to(91, 104, 'inout', x_rage=0.0)
    c.to(90, 97, 'in', x_vein=0.0)
    c.step(93, 99, 'L', 0.06, x=0.0)
    c.step(97, 103, 'R', 0.06, x=0.0)
    c.home(92)


def tearful(c):
    """AU1 + 4 + 15 + 17.  Body: folds in on itself, pigeon toes, wipes an eye with the wrist."""
    c.to(2, 16, 'soft', {**two('x_browShow', 1.0), **two('x_lidTilt', 0.42), **two('eyeBlink', 0.20),
                         **two('x_browSlope', 0.45), **two('browDown', 0.22)}, browInnerUp=1.0,
         x_browThick=1.15, x_lash=0.6)
    c.to(4, 20, 'soft', {**two('mouthSmile', 0.0), **two('mouthFrown', 0.80)}, mouthShrugLower=0.8,
         x_mouthWidth=-0.10)
    c.to(6, 28, 'inout', x_wet=1.0, x_glint=1.25, x_pupilScale=1.22)
    c.body(4, 22, 'soft', rx=0.10, ry=-0.07, rz=0.14)
    c.squash(4, 22, 0.955, 'soft', z=-0.10)
    c.gaze(8, 18, 0.0, 0.22, 'inout')
    # toes turn inward, one after the other; the marks sag as if the clock lost its strength
    c.step(8, 15, 'L', 0.05, x=0.03, rz=1.00)
    c.step(14, 21, 'R', 0.05, x=-0.02, rz=-0.95)
    c.dial(8, 40, -0.35, 'inout')
    c.to(8, 30, 'inout', x_dialPulse=-0.8)
    c.arm(6, 20, 'L', (-1.16, -0.25, -0.86), (-0.235, -0.46, -0.88), 0.55, 'soft', lag=1)
    c.arm(7, 21, 'R', (1.16, -0.25, -0.86), (0.235, -0.48, -0.86), -0.55, 'soft', lag=1)
    c.to(18, 24, 'inout', x_mouthWave=0.30)
    c.to(18, 92, 'lin', x_mouthWavePhase=15.0)
    c.osc('x_pupilJitterX', 20, 92, 0.35, 5)
    c.osc('x_pupilJitterZ', 20, 92, 0.25, 7)
    for ch, f0, f1 in (('x_tearA', 22, 50), ('x_tearC', 30, 58), ('x_tearB', 44, 70), ('x_tearD', 48, 66),
                       ('x_tearA', 62, 90), ('x_tearB', 74, 98)):
        c.to(f0, f1, 'lin', {ch: 1.0})
        c.to(f1, f1 + 1, 'hold', {ch: 0.0})
    # two sobs: the chest jerks up, shoulders and fists with it, then a long trembling release
    for f, a in ((32, 0.8), (48, 1.0)):
        c.squash(f, f + 3, 1.035, 'out', z=0.05)
        c.body(f, f + 3, 'out', rx=0.02)
        c.to(f, f + 3, 'out', {**two('mouthStretch', 0.45 * a), **two('mouthFrown', 1.0)}, jawOpen=0.34 * a,
             x_teeth=0.0)
        c.to(f, f + 4, 'out', two('eyeBlink', 0.52))
        lz, rz = c.cur['L.z'], c.cur['R.z']
        c.to(f, f + 3, 'out', {'L.z': lz + 0.09, 'R.z': rz + 0.09})
        c.squash(f + 3, f + 12, 0.94, z=-0.12)
        c.body(f + 3, f + 12, rx=0.13)
        c.to(f + 4, f + 12, 'inout', {**two('mouthStretch', 0.0), **two('mouthFrown', 0.85)}, jawOpen=0.0)
        c.to(f + 5, f + 13, 'inout', two('eyeBlink', 0.20))
        c.to(f + 3, f + 12, 'inout', {'L.z': lz, 'R.z': rz})
    # wipe the eye with the back of the glove, the head presses into it
    c.arm(62, 70, 'R', (1.40, -0.30, -0.28), (0.36, -0.54, 0.17), -0.80, 'soft', lag=1)
    c.to(66, 71, 'soft', eyeBlinkLeft=1.0)
    c.body(63, 72, 'soft', ry=0.10, rz=-0.04)
    for f in (72, 80):
        c.to(f, f + 4, 'inout', {'R.x': 0.52, 'R.z': 0.10})
        c.to(f + 4, f + 8, 'inout', {'R.x': 0.36, 'R.z': 0.18})
        c.osc('body.ry', f, f + 8, 0.03, 8)
    c.to(80, 92, 'inout', x_wet=0.35)
    c.to(88, 94, 'inout', eyeBlinkLeft=0.20)
    # shaky breath
    c.squash(84, 92, 1.0, z=-0.03)
    c.step(93, 99, 'L', 0.05, x=0.0, rz=0.0)
    c.step(98, 104, 'R', 0.05, x=0.0, rz=0.0)
    c.home(94)


def deadpan(c):
    """AU43 (half) only.  Body: dead still; one limp "really?" hand.  Only the clock keeps ticking."""
    c.to(5, 14, 'lin', {**two('eyeBlink', 0.50), **two('eyeSquint', 0.55)}, x_lidHeavy=1.1, x_lash=0.0)
    c.to(7, 14, 'lin', {**two('mouthSmile', 0.0), **two('mouthFrown', 0.075)}, x_mouthWidth=0.05)
    c.to(5, 14, 'inout', x_pupilScale=0.95)
    c.gaze(5, 14, 0.0, 0.12)
    c.body(4, 14, 'soft', z=-0.03)
    # arms lose all tension and swing out
    for s, d in (('L', -1), ('R', 1)):
        c.arm(4, 12, s, (1.24 * d, -0.05, -0.58), (1.06 * d, -0.10, -1.00), 3.10 * d, 'in')
        c.osc(s + '.ry', 12, 30, 0.14, 9, sign=d, decay=0.55)
    # the second hand is the only thing alive
    for f in (12, 24, 36, 48, 60, 72, 84, 96):
        c.tick(f, 1, 3)
    # one hand rises, palm up ... "really?" ... and drops like a sandbag
    c.glove(33, 'R', 'open')
    c.arm(31, 40, 'R', (1.30, -0.20, -0.62), (1.42, -0.36, -0.28), 1.25, 'soft', lag=1)
    c.body(32, 41, 'soft', ry=0.03)
    c.to(43, 50, 'inout', two('eyeBlink', 1.0))
    c.to(54, 62, 'inout', two('eyeBlink', 0.50))
    c.arm(62, 67, 'R', (1.24, -0.05, -0.58), (1.06, -0.10, -1.00), 3.10, 'in')
    c.glove(66, 'R', 'fist')
    c.osc('R.ry', 67, 91, 0.30, 8, decay=0.6)
    c.body(65, 69, 'in', ry=0.0, z=-0.045)
    c.body(69, 74, 'pop', z=-0.03)
    c.gaze(72, 74, 0.95, 0.12)
    c.gaze(86, 88, 0.0, 0.12)
    c.dial(100, 103, 1, 'pop')
    c.unwind(104)
    c.home(97)


def bored(c):
    """AU43 + 15 (slight) + 64.  Body: slouch, crossed ankle, pendulum arm, a sigh that empties her."""
    c.to(3, 18, 'soft', {**two('eyeBlink', 0.60), **two('x_lidTilt', 0.12), **two('eyeSquint', 0.35)},
         x_lidHeavy=1.0, x_lash=0.35)
    c.to(5, 18, 'soft', two('mouthSmile', 0.0), mouthFrownRight=0.42, mouthFrownLeft=0.08,
         x_mouthWidth=-0.40, mouthRight=0.25, x_mouthTilt=0.10)
    c.body(4, 20, 'soft', ry=0.20, rz=0.16, rx=0.05, x=0.10)
    c.squash(4, 20, 0.95, 'soft', z=-0.12)
    c.arm(4, 18, 'R', (1.42, -0.28, -0.95), (0.80, -0.44, -0.30), -0.30, 'soft', lag=1)
    c.arm(4, 18, 'L', (-1.18, -0.05, -0.62), (-1.10, -0.10, -1.02), -3.05, 'soft')
    c.step(8, 18, 'L', 0.12, x=0.20, y=-0.26, rx=0.50, rz=0.35)
    # the free arm swings like a pendulum, slower and slower
    c.osc('L.ry', 18, 58, 0.42, 13, decay=0.92)
    c.osc('L.x', 19, 59, 0.09, 13, sign=1, decay=0.92)
    c.gaze(8, 18, -0.55, -0.25, 'inout')
    # eye-roll; the hour marks roll around with it
    c.to(28, 34, 'inout', two('eyeBlink', 0.36))
    c.gaze(28, 34, -0.90, 0.35, 'inout')
    c.gaze(34, 41, 0.0, 1.0, 'lin')
    c.gaze(41, 48, 0.90, 0.45, 'lin')
    c.gaze(48, 55, 0.45, -0.30, 'inout')
    c.dial(28, 56, 6, 'inout')
    c.to(47, 55, 'inout', two('eyeBlink', 0.64))
    c.body(30, 46, 'inout', ry=0.12)
    c.body(46, 57, 'inout', ry=0.20)
    # sigh: fill up ... and deflate until the knees give
    c.squash(57, 65, 1.04, 'soft', z=0.0)
    c.to(57, 65, 'inout', two('eyeBlink', 0.72))
    c.to(65, 69, 'out', mouthPucker=0.75, mouthFunnel=0.45, jawOpen=0.18, x_teeth=0.0, x_tongue=0.0)
    c.squash(66, 82, 0.89, 'soft', z=-0.23)
    c.body(66, 82, 'soft', ry=0.27, x=0.14)
    c.arm(66, 80, 'L', (-1.12, -0.10, -0.74), (-1.00, -0.16, -1.10), -2.85, 'soft')
    c.to(66, 82, 'soft', x_dialPulse=-1.0)
    c.dial(66, 84, -3, 'inout')
    c.to(80, 86, 'inout', mouthPucker=0.0, mouthFunnel=0.0, jawOpen=0.0)
    c.to(74, 86, 'inout', two('eyeBlink', 0.76))
    # fingers drum on the cheek, toe taps
    for f in (22, 40, 86):
        c.osc('R.ry', f, f + 8, 0.10, 4)
    for f in (84, 89):
        c.tap(f, 'L', 0.35)
    c.step(95, 103, 'L', 0.08, x=0.0, y=0.0, rz=0.0)
    c.unwind(97)
    c.home(95)


def puzzled(c):
    """AU1+2 (one side) + 4 (other) + 18 + 63.  Body: scratches her head, then a full shrug."""
    c.blink(1)
    c.to(6, 13, 'pop', x_browShowLeft=1, x_browShowRight=1, browOuterUpRight=1.0, browDownLeft=0.55,
         browInnerUp=0.35, x_browThick=1.15, x_browSlopeLeft=0.35)
    c.to(7, 14, 'out', eyeWideRight=0.55, eyeBlinkLeft=0.17, eyeSquintLeft=0.35, x_pupilScale=0.84, x_lash=0.7)
    c.gaze(8, 14, -0.75, 0.90)
    c.to(8, 16, 'out', {**two('mouthSmile', 0.0), **two('mouthFrown', 0.15)}, x_mouthWave=0.95,
         x_mouthWavePhase=1.2, x_mouthWidth=-0.30, mouthRight=0.35, x_mouthTilt=0.25)
    c.body(6, 17, 'pop', ry=-0.19, rz=0.16, x=-0.05)
    # scratch the top of the dial; free foot turns in and wiggles
    c.glove(11, 'R', 'point')
    c.arm(7, 18, 'R', (1.62, -0.12, 0.14), (1.02, -0.32, 0.50), -0.85, 'soft', lag=1)
    c.arm(6, 18, 'L', (-1.34, -0.05, -0.45), (-0.96, -0.16, -0.72), 2.30, 'soft')
    c.step(9, 17, 'R', 0.09, x=0.14, rx=0.45, rz=-0.80)
    for f in (20, 27, 34):
        c.osc('R.ry', f, f + 6, 0.20, 3)
        c.osc('R.x', f, f + 6, 0.035, 3)
    c.osc('Rf.rz', 22, 40, 0.30, 9)
    # gears turning: marks run forward, stop, run back
    c.dial(16, 28, 3, 'soft')
    c.dial(31, 42, -3, 'soft')
    # try the other side
    c.blink(46)
    c.to(48, 56, 'pop', browOuterUpRight=0.0, browDownLeft=0.0, browOuterUpLeft=1.05, browDownRight=0.55,
         x_browSlopeLeft=0.0, x_browSlopeRight=0.35)
    c.to(52, 58, 'out', eyeWideRight=0.0, eyeWideLeft=0.60, eyeSquintLeft=0.0, eyeSquintRight=0.35)
    c.to(53, 58, 'out', eyeBlinkLeft=0.0, eyeBlinkRight=0.17)
    c.gaze(48, 55, 0.75, 0.90)
    c.body(47, 58, 'pop', ry=0.16, rz=-0.14, x=0.05)
    c.step(46, 53, 'R', 0.08, x=0.0, rz=0.0)
    c.to(50, 58, 'inout', mouthRight=0.0, mouthLeft=0.25, x_mouthTilt=-0.25, x_mouthWavePhase=4.0)
    c.arm(47, 58, 'R', (1.30, -0.14, -0.66), (1.10, -0.36, -0.62), 0.40, 'soft')
    c.dial(48, 60, 3, 'soft')
    # ... no idea: shoulders up, palms out, heels leave the floor
    c.glove(63, 'L', 'open')
    c.glove(63, 'R', 'open')
    c.squash(60, 64, 0.95, z=-0.08)
    c.squash(64, 71, 1.03, 'pop', z=0.07)
    c.body(62, 71, 'pop', ry=0.07, rz=0.0, rx=-0.04, x=0.0)
    c.arm(62, 71, 'L', (-1.36, -0.14, -0.62), (-1.62, -0.30, -0.10), -1.00, lag=1)
    c.arm(62, 71, 'R', (1.36, -0.14, -0.62), (1.62, -0.30, -0.10), 1.00, lag=1)
    for s, d in (('L', -1), ('R', 1)):
        c.foot(64, 70, s, 'out', z=0.05, rx=0.42, rz=0.25 * d)
    c.gaze(66, 70, 0.0, 0.25)
    c.to(64, 70, 'pop', browOuterUpRight=0.95, browDownRight=0.0, browInnerUp=0.8, x_browSlopeRight=0.0)
    c.to(64, 70, 'out', eyeBlinkRight=0.0, eyeSquintRight=0.0, eyeWideRight=0.45, eyeWideLeft=0.45)
    c.to(64, 70, 'inout', mouthLeft=0.0, x_mouthTilt=0.0)
    c.osc('L.z', 73, 91, 0.05, 9)
    c.osc('R.z', 73, 91, 0.05, 9)
    c.to(62, 67, 'pop', x_sweat=0.95)
    c.to(67, 90, 'in', x_sweatDrop=1.0)
    c.to(86, 91, 'in', x_sweat=0.0)
    for s in 'LR':
        c.foot(88, 94, s, 'inout', z=0.0, rx=0.0, rz=0.0)
    c.squash(88, 95, 0.97, 'soft', z=-0.05)
    c.unwind(97)
    c.home(95)


# (name, label, function, frame of the most readable pose)
EMOTIONS = [
    ('happy', 'HAPPY', happy, 20), ('suspicious', 'SUSPICIOUS', suspicious, 80),
    ('excited', 'EXCITED', excited, 12), ('angry', 'ANGRY', angry, 41),
    ('tearful', 'TEARFUL', tearful, 44), ('deadpan', 'DEADPAN', deadpan, 41),
    ('bored', 'BORED', bored, 24), ('puzzled', 'PUZZLED', puzzled, 23),
]
