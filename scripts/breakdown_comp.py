"""2D side of the tech-breakdown film: transitions, layer stack, overlays, graphs, sound.

python breakdown_comp.py ELEMENTS_DIR OUT_DIR [FRAMES] [-j N]      needs numpy, pillow, opencv-python, ffmpeg

ELEMENTS_DIR comes from breakdown_render.py.  Every number, curve, marker and formula on screen
is read from data exported by Blender; nothing is mocked up.
"""
import json
import math
import os
import subprocess
import sys
import wave
from functools import lru_cache
from multiprocessing import Pool

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import emotions as EM                                                   # noqa: E402

E, OUT = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
CLIPS = os.path.abspath(os.path.join(HERE, '..', 'renders', 'frames'))
W, H, FPS, TOTAL = 1920, 1080, 24, 1440
FONTS = os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts')
FONT = {'cn': 'msyhbd.ttc', 'cnr': 'msyh.ttc', 'en': 'bahnschrift.ttf', 'mono': 'consola.ttf', 'monob': 'consolab.ttf'}


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


ORANGE, CYAN, CREAM, GREY, RED = map(rgb, ('#FF9A2E', '#58E6FF', '#FFE9C9', '#9A8878', '#FF4A3A'))
DARK = rgb('#14100E')
BEAUTY_BG = rgb('#24130B')


@lru_cache(None)
def data(name):
    return json.load(open(os.path.join(E, name), encoding='utf-8'))


# ---------------------------------------------------------------------------
# drawing helpers (canvas = uint8 RGB array)
# ---------------------------------------------------------------------------
def ease(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def out_expo(t):
    t = min(1.0, max(0.0, t))
    return 1 - 2 ** (-10 * t) if t < 1 else 1.0


@lru_cache(64)
def solid(col, grid=0):
    c = np.empty((H, W, 3), np.uint8)
    c[:] = col
    if grid:
        g = tuple(min(255, v + grid) for v in col)
        for x in range(0, W, 60):
            cv2.line(c, (x, 0), (x, H), g, 1)
        for y in range(0, H, 60):
            cv2.line(c, (0, y), (W, y), g, 1)
    return c


@lru_cache(24)
def load(path):
    im = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if im is None:
        raise FileNotFoundError(path)
    if im.shape[2] == 4:
        return cv2.cvtColor(im, cv2.COLOR_BGRA2RGBA)
    return cv2.cvtColor(im, cv2.COLOR_BGR2RGB)


def el(tag, f):
    return load(os.path.join(E, tag, f'{f:04d}.png'))


def over(c, im, x=0, y=0, a=1.0):
    """alpha-composite RGBA `im` at x, y (clipped)."""
    x, y = int(round(x)), int(round(y))
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + im.shape[1]), min(H, y + im.shape[0])
    if x0 >= x1 or y0 >= y1 or a <= 0:
        return c
    s = im[y0 - y:y1 - y, x0 - x:x1 - x]
    d = c[y0:y1, x0:x1]
    al = s[..., 3:4].astype(np.float32) * (a / 255.0)
    d[:] = (d + (s[..., :3].astype(np.float32) - d) * al + 0.5).astype(np.uint8)
    return c


@lru_cache(4096)
def glyphs(s, size, col, font, track=0):
    f = ImageFont.truetype(os.path.join(FONTS, FONT[font]), size)
    if track:
        w = int(sum(f.getlength(ch) + track for ch in s)) + 8
    else:
        w = int(f.getlength(s)) + 8
    im = Image.new('RGBA', (w, int(size * 1.6)), (*col, 0))
    d = ImageDraw.Draw(im)
    if track:
        x = 2
        for ch in s:
            d.text((x, size * 0.15), ch, font=f, fill=(*col, 255))
            x += f.getlength(ch) + track
    else:
        d.text((2, size * 0.15), s, font=f, fill=(*col, 255))
    return np.asarray(im).copy()


def text(c, s, x, y, size=30, col=CREAM, font='cn', a=1.0, anchor='l', track=0):
    g = glyphs(s, size, col, font, track)
    x -= {'l': 0, 'm': g.shape[1] / 2, 'r': g.shape[1]}[anchor]
    over(c, g, x, y, a)
    return g.shape[1]


def box(c, x0, y0, x1, y1, col, a=1.0):
    x0, y0, x1, y1 = (int(round(v)) for v in (max(0, x0), max(0, y0), min(W, x1), min(H, y1)))
    if x1 > x0 and y1 > y0:
        r = c[y0:y1, x0:x1].astype(np.float32)
        c[y0:y1, x0:x1] = (r + (np.array(col, np.float32) - r) * a + 0.5).astype(np.uint8)


def seg(c, p, q, col, w=1):
    cv2.line(c, tuple(int(round(v * 16)) for v in p), tuple(int(round(v * 16)) for v in q), col, w, cv2.LINE_AA, 4)


def dot(c, p, r, col, w=-1):
    cv2.circle(c, tuple(int(round(v * 16)) for v in p), int(r * 16), col, w, cv2.LINE_AA, 4)


def frame_box(c, x0, y0, x1, y1, col, w=2):
    cv2.rectangle(c, (int(x0), int(y0)), (int(x1), int(y1)), col, w, cv2.LINE_AA)


def wipe(a, b, p, col, slant=0.34, flip=False):
    """b replaces a behind a slanted moving edge with a bright line."""
    if p <= 0:
        return a
    if p >= 1:
        return b
    span = W + slant * H
    X = -slant * H / 2 + span * p - 0
    pts = [(X + slant * H / 2, 0), (X - slant * H / 2, H)]
    poly = np.array([[-W, 0], pts[0], pts[1], [-W, H]], np.float32)
    if flip:
        poly[:, 0] = W - poly[:, 0]
        pts = [(W - x, y) for x, y in pts]
    m = np.zeros((H, W), np.uint8)
    cv2.fillPoly(m, [np.round(poly * 16).astype(np.int32)], 255, cv2.LINE_AA, 4)
    m = m[..., None].astype(np.float32) / 255
    c = (a * (1 - m) + b * m + 0.5).astype(np.uint8)
    g = np.zeros((H // 4, W // 4, 3), np.uint8)
    cv2.line(g, *(tuple(int(v / 4) for v in q) for q in pts), col, 5)
    g = cv2.resize(cv2.GaussianBlur(g, (0, 0), 7), (W, H))
    c = cv2.add(c, g)
    seg(c, *pts, (255, 255, 255), 3)
    return c


def hud(c, t, n, title, sub, light=False):
    """section header + running time code; t = frame inside the section"""
    col = rgb('#0E2A2C') if light else CREAM
    acc = rgb('#0E2A2C') if light else ORANGE
    k = out_expo(t / 14)
    text(c, f'{n:02d}', 70, 46, 58, acc, 'en', k)
    text(c, title, 160 - 40 * (1 - k), 44, 38, col, 'cn', k)
    text(c, sub, 162 - 60 * (1 - k), 98, 19, acc, 'en', k, track=3)
    g = render_frame.now
    text(c, 'MISS MINUTES / TECH BREAKDOWN', W - 70, 52, 19, col, 'en', 0.75, 'r', track=2)
    text(c, f'{g // FPS:02d}:{g % FPS:02d}   F{g:04d}', W - 70, 80, 19, acc, 'mono', 0.9, 'r')
    box(c, 70, H - 34, W - 70, H - 32, col, 0.25)
    box(c, 70, H - 35, 70 + (W - 140) * g / (TOTAL - 1), H - 31, acc, 1)
    return c


# ---------------------------------------------------------------------------
# A  opening: wireframe is scanned into the finished picture
# ---------------------------------------------------------------------------
def sec_open(t):
    f = t + 1
    a_t, b_t = solid(rgb('#07131A'), 8).copy(), solid(BEAUTY_BG).copy()
    p = ease((t - 26) / 30)
    k = out_expo((t - 4) / 20)
    for c, col in ((a_t, rgb('#1B5366')), (b_t, rgb('#E07A1C'))):
        text(c, 'MISS MINUTES', W / 2, 20 - 60 * (1 - k), 250, col, 'en', k, 'm')
    if p < 1:
        over(a_t, el('pass_wire', min(f, 60)))
    if p > 0:
        over(b_t, el('pass_beauty', f))
    c = wipe(a_t, b_t, p, CYAN, 0.0)
    k = out_expo((t - 50) / 14)
    box(c, 90, 868, 90 + 380 * k, 872, ORANGE, 1)
    text(c, '角色技术解析', 88, 884, 60, CREAM, 'cn', k)
    text(c, 'CHARACTER TECH BREAKDOWN', 92, 976, 20, ORANGE, 'en', k, track=3)
    if t < 6:
        c = (c * (t / 6.0)).astype(np.uint8)
    return c


# ---------------------------------------------------------------------------
# B  render layers: wipes, then the stack opens in space
# ---------------------------------------------------------------------------
PASSES = [('wire', '线框', 'WIREFRAME', '#07131A', '120,000 个三角面'),
          ('clay', '白模', 'CLAY', '#2A2725', '统一材质，只看体积和灯光'),
          ('normal', '法线', 'NORMAL', '#1B1B2E', '表面朝向编码成颜色'),
          ('depth', '深度', 'DEPTH', '#050505', '离镜头越近越亮'),
          ('id', '材质 ID', 'MATERIAL ID', '#0F0F18', '每种材质一个颜色'),
          ('line', '线稿', 'LINE ART', '#120C0A', '反转外壳描边 + 几何节点墨线'),
          ('flat', '平涂', 'FLAT COLOR', '#3A2A1C', '去掉光照，只留固有色'),
          ('beauty', '成片', 'BEAUTY', '#24130B', 'EEVEE 实时渲染')]


def pass_frame(i, f):
    return over(solid(rgb(PASSES[i][3])).copy(), el('pass_' + PASSES[i][0], f))


def sec_layers(t):
    f = 217 + t
    if t < 192:
        i = min(7, t // 24)
        c = None
        for k in range(1, 8):                                    # inside a wipe?
            p = (t - (24 * k - 5)) / 10.0
            if 0 < p < 1:
                c = wipe(pass_frame(k - 1, f), pass_frame(k, f), ease(p), ORANGE, 0.34, k % 2 == 0)
                i = k if p > 0.5 else k - 1
        if c is None:
            c = pass_frame(i, f)
        u = t - 24 * i
        k = out_expo((u + (5 if i else 0)) / 12)
        text(c, PASSES[i][1], 70, 820, 92, CREAM, 'cn', k)
        text(c, PASSES[i][2], 76, 796, 24, ORANGE, 'en', k, track=5)
        text(c, PASSES[i][4], 76, 956, 26, CREAM, 'cnr', k * 0.85)
        for j, p_ in enumerate(PASSES):
            on = j == i
            y = 330 + j * 54
            box(c, W - 78, y, W - 70, y + 34, ORANGE if on else GREY, 1 if on else 0.35)
            text(c, p_[1], W - 96, y - 5, 27 if on else 23, CREAM if on else GREY, 'cn', 1, 'r')
        return hud(c, t, 1, '渲染图层', 'RENDER LAYERS')

    # the stack: eight live layers in one perspective space
    u = t - 192
    op = ease((u - 2) / 26) * (1 - ease((u - 74) / 20))
    yaw = math.radians(-52 * op - 6 * op * math.sin(u * 0.05))
    pit = math.radians(13 * op)
    gap, zoom = 0.40 * op, 1 - 0.47 * op
    c = solid(rgb('#14100E'), 6).copy()
    cw, ch = 1.24, 1.0                                             # card size; screen height = 1.0
    crop = int(H * 0.5 * cw)
    order = range(8)
    foc = 5.0
    tags = []
    for i in order:
        name, cn, en, bg, _ = PASSES[i]
        src = el(f'pass_{name}_s', f)
        x0 = (src.shape[1] - crop) // 2
        im = src[:, x0:x0 + crop].copy()
        al = im[..., 3:4].astype(np.float32) / 255
        ba = 1.0 if op < 0.02 else (0.34 if i < 7 else 1 - 0.66 * min(1, op * 3))
        tot = al + (1 - al) * ba
        im[..., :3] = ((im[..., :3] * al + np.array(rgb(bg), np.float32) * (1 - al) * ba) / np.maximum(tot, 1e-3))
        im[..., 3:4] = tot * 255
        if op > 0.02:
            cv2.rectangle(im, (1, 1), (im.shape[1] - 2, im.shape[0] - 2),
                          (*(ORANGE if i == 7 else CREAM), int(230 * min(1, op * 4))), 2)
        z = (3.5 - i) * gap
        quad = []
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            X, Y, Z = sx * cw / 2, sy * ch / 2, z
            X, Z = X * math.cos(yaw) - Z * math.sin(yaw), X * math.sin(yaw) + Z * math.cos(yaw)
            Y, Z = Y * math.cos(pit) - Z * math.sin(pit), Y * math.sin(pit) + Z * math.cos(pit)
            s = foc / (foc + Z) * zoom
            quad.append((W / 2 + X * s * H + 55 * op, H / 2 + Y * s * H - 48 * op))
        q = np.array(quad, np.float32)
        h_, w_ = im.shape[:2]
        M = cv2.getPerspectiveTransform(np.array([(0, 0), (w_, 0), (w_, h_), (0, h_)], np.float32), q)
        over(c, cv2.warpPerspective(im, M, (W, H), flags=cv2.INTER_LINEAR))
        if op > 0.5:
            tags.append((cn, (q[2][0] + q[3][0]) / 2, (q[2][1] + q[3][1]) / 2, i))
    for cn, x, y, i in tags:
        text(c, cn, x, y + 12, 26, ORANGE if i == 7 else CREAM, 'cn', (op - 0.5) * 2, 'm')
    text(c, '同一帧，八个图层', W - 70, 890, 46, CREAM, 'cn', op, 'r')
    text(c, 'EIGHT LIVE PASSES OF THE SAME FRAME', W - 70, 960, 19, ORANGE, 'en', op, 'r', track=3)
    return hud(c, 99, 1, '渲染图层', 'RENDER LAYERS')


# ---------------------------------------------------------------------------
# C  exploded view
# ---------------------------------------------------------------------------
TOP = {'rim': '表盘底座', 'body': '钟体', 'ring': '描边环', 'white': '眼白', 'pupil': '瞳孔', 'glint': '扇形高光',
       'ink': '眼线 + 睫毛'}
BOT = {'sole': '鞋底', 'boot': '靴面', 'tick': '刻度 ×12', 'mouth': '口腔', 'teeth': '牙齿', 'lip': '唇线'}


def sec_explode(t):
    teal = solid(rgb('#3C7F80'), 10)
    lab = data('explode_labels.json')
    p = ease((t - 76) / 24)
    b = over(teal.copy(), el('explode_beauty', t))
    if p < 1:
        a = over(solid(rgb('#07191C'), 9).copy(), el('explode_wire', min(t, 110)))
        c = wipe(a, b, p, CYAN, 0.2)
    else:
        c = b
    light = p > 0.5
    k = ease((t - 104) / 14) * (1 - ease((t - 184) / 10))
    ink = rgb('#0E2A2C')
    if k > 0:
        pos = lab[str(t)]
        for group, y, sgn in ((TOP, 176, 1), (BOT, 968, -1)):
            keys = sorted((g for g in group if g in pos), key=lambda g: pos[g][0])
            xs = [pos[g][0] * W for g in keys]
            slots = np.linspace(420 if sgn > 0 else 880, 1500 if sgn > 0 else 1580, len(keys))
            for j, (g, sx) in enumerate(zip(keys, slots)):
                q = out_expo((t - 104 - j * 3) / 16) * (1 - ease((t - 184) / 10))
                if q <= 0:
                    continue
                px, py = pos[g][0] * W, pos[g][1] * H
                y0 = y + (44 if sgn > 0 else -6)
                knee = (sx, y0 + sgn * 46)
                end = (knee[0] + (px - knee[0]) * q, knee[1] + (py - knee[1]) * q)
                seg(c, (sx, y0), knee, CREAM, 2)
                seg(c, knee, end, CREAM, 2)
                dot(c, end, 6, ORANGE)
                dot(c, end, 6, ink, 2)
                text(c, group[g], sx, y, 27, CREAM, 'cn', q, 'm')
    n = lab['parts'] - 2                                          # two hidden eyebrows are not shown
    q = out_expo((t - 20) / 20)
    cnt = int(n * ease((t - 14) / 60))
    text(c, f'{cnt}', 70, 780, 120, ORANGE if not light else CREAM, 'en', q)
    text(c, '个独立零件', 78, 914, 30, CREAM, 'cn', q)
    return hud(c, t, 2, '爆炸结构', 'EXPLODED VIEW')


# ---------------------------------------------------------------------------
# D  virtual camera
# ---------------------------------------------------------------------------
def sec_camera(t):
    info = data('orbit.json')[str(t)]
    c = over(solid(BEAUTY_BG).copy(), el('orbit_main', t))
    for x in (W / 3, 2 * W / 3):
        box(c, x, 150, x + 1, H - 60, CREAM, 0.13)
    for y in (H / 3, 2 * H / 3):
        box(c, 70, y, W - 70, y + 1, CREAM, 0.13)
    for sx, sy in ((-1, -1), (1, -1)):                             # safe-frame corners
        x, y = W / 2 + sx * 640, H / 2 + sy * 370
        seg(c, (x, y), (x - sx * 40, y), CREAM, 2)
        seg(c, (x, y), (x, y - sy * 40), CREAM, 2)
    # outside view of the same camera
    pw, ph = 600, 338
    x0, y0 = W - 70 - pw, H - 70 - ph
    k = out_expo((t - 6) / 16)
    x0 += (1 - k) * 700
    box(c, x0, y0, x0 + pw, y0 + ph, rgb('#0B0908'), 0.94)
    src = el('orbit_witness', t)
    u0, v0, u1, v1 = (0.19, 0.18, 0.93, 0.92) if t < 128 else (0.10, 0.16, 0.92, 0.98)
    hh, ww = src.shape[:2]
    w = cv2.resize(src[int(v0 * hh):int(v1 * hh), int(u0 * ww):int(u1 * ww)], (pw, ph), interpolation=cv2.INTER_AREA)
    over(c, w, x0, y0)
    frame_box(c, x0, y0, x0 + pw, y0 + ph, CYAN, 2)
    text(c, '机位与运动轨迹', x0 + 14, y0 + 8, 22, CYAN, 'cn')
    # read-outs
    rows = [('焦距', f"{info['lens']:.0f} mm", (info['lens'] - 20) / 160),
            ('机距', f"{info['dist']:.1f} m", info['dist'] / 17),
            ('方位角', f"{info['az']:+.0f}°", (info['az'] + 90) / 180),
            ('俯仰角', f"{info['el']:+.0f}°", (info['el'] + 45) / 90)]
    dy = 0 if t < 128 else -400                                    # keep clear of the big fist
    box(c, 46, 548 + dy, 46 + 410 * k, 960 + dy, rgb('#0E0B0A'), 0.66)
    for j, (n, v, u) in enumerate(rows):
        y = 688 + dy + j * 62
        text(c, n, 70, y - 2, 24, GREY, 'cn', k)
        text(c, v, 330, y - 6, 30, CREAM, 'monob', k, 'r')
        box(c, 72, y + 42, 330, y + 45, CREAM, 0.2)
        dot(c, (72 + 258 * min(1, max(0, u)), y + 43), 7, ORANGE)
    if t < 128:
        q = out_expo((t - 10) / 14)
        text(c, '慢动作环绕', 70, 560, 46, CREAM, 'cn', q)
        text(c, '1/11 速，表演继续，镜头绕行 150°', 72, 630, 21, ORANGE, 'cn', q)
    else:
        q = out_expo((t - 130) / 14)
        text(c, '滑动变焦', 70, 560 + dy, 46, CREAM, 'cn', q)
        text(c, '边后退边推焦：主体不变，透视在变', 72, 630 + dy, 21, ORANGE, 'cn', q)
        if t < 132:
            c = cv2.add(c, np.full_like(c, int(110 * (132 - t) / 4)))
    return hud(c, t, 3, '虚拟摄影机', 'VIRTUAL CAMERA')


# ---------------------------------------------------------------------------
# E  one parameter at a time
# ---------------------------------------------------------------------------
PARAMS = [('眨眼', 'eyeBlink', 'eyeBlinkLeft', 'MM_EyeR:lid', '眼睑曲线实时裁切眼白和瞳孔', 0, 1),
          ('眼睑倾角', 'x_lidTilt', 'x_lidTiltLeft', 'MM_EyeR:lidSlope', '负值是怒，正值是哀', -0.6, 0.6),
          ('眉毛', 'browDown', 'browDownLeft', 'MM_BrowR:slope', '下压与上扬由同一条曲线完成', 0, 1),
          ('瞳孔', 'x_pupilScale', 'x_pupilScale', 'MM_EyeR:pupilZ', '大小、视线、高光各自独立', 0.55, 1.45),
          ('嘴角', 'mouthSmile', 'mouthSmileLeft', 'MM_Mouth:smileR', '左右嘴角可以分开控制', 0, 1.12),
          ('张嘴', 'jawOpen', 'jawOpen', 'MM_Mouth:down', '牙齿和舌头始终留在嘴里', 0, 1),
          ('咬牙', 'x_mouthSquare', 'x_mouthSquare', 'MM_Mouth:square', '椭圆渐变成方形嘴', 0, 1),
          ('表盘', 'x_dialTurn', 'x_dialTurn', 'MM_Tick_12:rotation_euler', '刻度绕表盘飞转一圈', 0, 12)]


def formula(key):
    import re
    e = data('data.json')['exprs'][key]
    s = re.sub(r'\b[a-z]{1,2}\b', lambda m: e['vars'].get(m.group(), m.group()), e['expr'])
    s = s.replace('Left', '').replace('1.0*', '')
    name = {'rotation_euler': 'tick.rotation'}.get(key.split(':')[1], key.split(':')[1])
    s = f'{name} = {s}'
    lines, cur = [], ''
    for tok in re.split(r'(?<=[ *(])', s):
        if len(cur) + len(tok) > 40:
            lines.append(cur)
            cur = '    '
        cur += tok
    return lines + [cur]


def sec_params(t):
    i, u = min(7, t // 24), t % 24
    vals = data('slider.json')
    cn, short, ch, key, note, lo, hi = PARAMS[i]
    cx = 634
    a, b = solid(BEAUTY_BG).copy(), solid(rgb('#07191C'), 9).copy()
    over(a, el('slider_beauty', t))
    over(b, el('slider_wire', t))
    c = a
    c[:, cx:] = b[:, cx:]
    box(c, 1120, 0, W, H, rgb('#0E0B0A'), 0.86)
    box(c, cx - 1, 140, cx + 2, H - 60, CYAN, 0.9)
    k = out_expo((u + 1) / 8)
    x = 1180
    text(c, cn, x - 20 * (1 - k), 190, 84, CREAM, 'cn', k)
    text(c, short, x + 2, 312, 34, ORANGE, 'monob', k)
    # slider
    v = lambda f: vals[str(f)].get(ch, 1.0 if ch == 'x_pupilScale' else 0.0)
    val = v(t)
    n = (val - lo) / (hi - lo)
    n = min(1, max(0, n))
    y = 410
    box(c, x, y, x + 660, y + 8, CREAM, 0.18)
    z = (0 - lo) / (hi - lo) if lo < 0 else 0
    box(c, x + 660 * min(z, n), y, x + 660 * max(z, n), y + 8, ORANGE)
    dot(c, (x + 660 * n, y + 4), 15, CREAM)
    dot(c, (x + 660 * n, y + 4), 8, ORANGE)
    text(c, f'{val:.2f}', x + 660, y - 62, 34, CREAM, 'monob', 1, 'r')
    # response over the last frames
    gx, gy, gw, gh = x, 470, 660, 130
    box(c, gx, gy, gx + gw, gy + gh, CREAM, 0.05)
    pts = [(gx + gw * j / 23, gy + gh - 12 - (gh - 24) * min(1, max(0, (v(24 * i + j) - lo) / (hi - lo))))
           for j in range(u + 1)]
    for p, q in zip(pts, pts[1:]):
        seg(c, p, q, CYAN, 3)
    dot(c, pts[-1], 6, CREAM)
    text(c, '驱动公式', x, 640, 24, GREY, 'cn')
    for j, l in enumerate(formula(key)[:5]):
        text(c, l, x, 680 + j * 36, 25, CYAN, 'mono', k)
    text(c, note, x, 890, 30, CREAM, 'cn', k)
    for j in range(8):
        box(c, x + j * 84, 960, x + j * 84 + 72, 966, ORANGE if j <= i else CREAM, 1 if j <= i else 0.2)
    text(c, '成片', cx - 24, 170, 24, CREAM, 'cn', 0.9, 'r')
    text(c, '几何节点网格', cx + 22, 170, 24, CYAN, 'cn', 0.9)
    s = data('data.json')['stats']
    text(c, f"{s['gn_nodes']:,} 个几何节点  ·  {s['drivers']} 个驱动", x, 990, 22, GREY, 'cn')
    return hud(c, t, 4, '参数驱动', 'PROCEDURAL FACE RIG')


# ---------------------------------------------------------------------------
# F  performance data
# ---------------------------------------------------------------------------
ACTS = [(0, 6, '开心', ORANGE), (3, 28, '愤怒', RED), (4, 26, '含泪', rgb('#8FDDF5')), (7, 12, '困惑', rgb('#FFD166'))]
TRAIL = {'HandL': ORANGE, 'HandR': CYAN, 'FootL': rgb('#B388FF'), 'FootR': rgb('#80ED99')}
SKIP = ('x_glove', 'x_mouthWavePhase', 'x_dialTurn', 'x_browShow', 'x_lash')


@lru_cache(None)
def active(e, off):
    """channels that move most in this excerpt; matching left/right pairs are merged"""
    v = data('data.json')['values']
    a = 108 * e + off
    out = []
    for n, s in v.items():
        w = s[a:a + 72]
        r = max(w) - min(w)
        if r < 0.05 or n.startswith(SKIP):
            continue
        if n.endswith('Right') and n[:-5] + 'Left' in v and \
                max(abs(p - q) for p, q in zip(w, v[n[:-5] + 'Left'][a:a + 72])) < 0.02:
            continue
        both = n.endswith('Left') and max(abs(p - q) for p, q in zip(w, v[n[:-4] + 'Right'][a:a + 72])) < 0.02
        out.append((r, n, (n[:-4] + ' L·R') if both else n))
    out.sort(reverse=True)
    return out[:13]


def curve(p, n=5):
    """Catmull-Rom through the exported per-frame positions"""
    out = []
    for i in range(len(p) - 1):
        a, b, c, d = (p[min(len(p) - 1, max(0, i + k))] for k in (-1, 0, 1, 2))
        for j in range(n):
            u = j / n
            out.append(tuple(0.5 * (2 * b[k] + (c[k] - a[k]) * u + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * u * u
                                    + (3 * b[k] - a[k] - 3 * c[k] + d[k]) * u ** 3) for k in (0, 1)))
    return out + [p[-1]]


def sec_data(t):
    i, u = min(3, t // 72), t % 72
    e, off, cn, col = ACTS[i]
    idx = 108 * e + off + u                                         # zero-based frame of the film
    d = data('data.json')
    c = solid(BEAUTY_BG).copy()
    c[:, 40:1120] = load(os.path.join(CLIPS, f'f_{idx + 1:04d}.png'))[..., :3]
    P = lambda n, f: (40 + d['screen'][n][f][0] * 1080, d['screen'][n][f][1] * 1080)
    start = 108 * e
    for n, tc in TRAIL.items():                                     # motion arcs
        pts = [P(n, f) for f in range(max(start, idx - 16), idx + 1)]
        fine = curve(pts)
        for w0, dark in ((5, True), (0, False)):                    # dark casing keeps arcs readable on her body
            for j, (p, q) in enumerate(zip(fine, fine[1:])):
                s = (j + 1) / len(fine)
                seg(c, p, q, (40, 18, 8) if dark else tuple(int(b + (a - b) * (0.35 + 0.65 * s)) for a, b in
                                                            zip(tc, BEAUTY_BG)), w0 + 2 + int(5 * s))
        dot(c, pts[-1], 13, tc, 2)
        dot(c, pts[-1], 4, tc)
    for a, b, h in (('ElbowL', 'HandL', 'HandL'), ('ElbowR', 'HandR', 'HandR')):
        x, y = P(a, idx)
        frame_box(c, x - 7, y - 7, x + 7, y + 7, TRAIL[h], 2)
    bx, by = P('BodyCtrl', idx)
    r = d['body'][idx][4]
    seg(c, (bx - 250 * math.cos(r), by - 250 * math.sin(r)), (bx + 250 * math.cos(r), by + 250 * math.sin(r)),
        (150, 110, 80), 1)
    # panel
    x0 = 1160
    box(c, x0 - 30, 140, W - 50, H - 60, rgb('#0E0B0A'), 0.72)
    k = out_expo((u + 2) / 10)
    text(c, cn, x0, 150, 62, col, 'cn', k)
    text(c, EM.EMOTIONS[e][1], x0 + 170, 178, 34, CREAM, 'en', k, track=3)
    text(c, f'帧 {idx + 1}', W - 70, 184, 26, GREY, 'cn', 1, 'r')
    ch = active(e, off)
    for j, (rng, n, lab) in enumerate(ch):
        s = d['values'][n]
        w = s[108 * e + off:108 * e + off + 72]
        lo, hi = min(0, min(w)), max(1, max(w))
        v = s[idx]
        y = 250 + j * 34
        text(c, lab, x0, y, 21, CREAM, 'mono', 0.95)
        bx0, bw = x0 + 290, 300
        zx = bx0 + bw * (0 - lo) / (hi - lo)
        vx = bx0 + bw * (v - lo) / (hi - lo)
        box(c, bx0, y + 10, bx0 + bw, y + 20, CREAM, 0.10)
        box(c, min(zx, vx), y + 8, max(zx, vx) + 1, y + 22, col)
        text(c, f'{v:+.2f}', W - 70, y, 21, CREAM, 'mono', 1, 'r')
    # function curves with play head
    gx, gy, gw, gh = x0, 730, W - 70 - x0, 230
    box(c, gx, gy, gx + gw, gy + gh, CREAM, 0.05)
    for q in range(1, 6):
        box(c, gx + gw * q / 6, gy, gx + gw * q / 6 + 1, gy + gh, CREAM, 0.08)
    pal = [ORANGE, CYAN, RED, rgb('#B388FF'), rgb('#80ED99'), rgb('#FFD166')]
    for j, (rng, n, lab) in enumerate(ch[:6]):
        s = d['values'][n][108 * e + off:108 * e + off + 72]
        lo, hi = min(s), max(s)
        pts = [(gx + gw * m / 71, gy + gh - 16 - (gh - 32) * (v - lo) / (hi - lo)) for m, v in enumerate(s)]
        for m, (p, q) in enumerate(zip(pts, pts[1:])):
            on = m < u
            seg(c, p, q, pal[j] if on else tuple(int(v * 0.42 + 14) for v in pal[j]), 3 if on else 1)
        dot(c, pts[u], 6, pal[j])
    px = gx + gw * u / 71
    box(c, px, gy - 8, px + 2, gy + gh + 8, CREAM)
    text(c, '动画曲线（各自归一化）', gx, gy + gh + 10, 21, GREY, 'cn')
    text(c, '手脚运动轨迹取最近 16 帧', 70, 985, 22, GREY, 'cn')
    if u < 3 and i:
        c = cv2.add(c, np.full_like(c, 70 - 22 * u))
    return hud(c, t, 5, '表情数据', 'LIVE PERFORMANCE DATA')


# ---------------------------------------------------------------------------
# G  finale
# ---------------------------------------------------------------------------
CN = ['开心', '怀疑', '兴奋', '愤怒', '含泪', '冷漠', '无聊', '困惑']


@lru_cache(4)
def board(j):
    cw, chh = 280, 330
    b = np.zeros((2 * chh, 4 * cw, 3), np.uint8)
    b[:] = DARK
    for i in range(8):
        im = load(os.path.join(CLIPS, f'f_{1 + 108 * i + j:04d}.png'))[..., :3]
        b[i // 4 * chh:i // 4 * chh + cw - 6, i % 4 * cw:i % 4 * cw + cw - 6] = \
            cv2.resize(im, (cw - 6, cw - 6), interpolation=cv2.INTER_AREA)
    return b


def sec_end(t):
    if t < 48:                                                       # one expression per quarter beat
        i, u = t // 6, t % 6
        f = 1 + 108 * i + EM.EMOTIONS[i][3] - 3 + u
        c = solid(BEAUTY_BG).copy()
        im = load(os.path.join(CLIPS, f'f_{f:04d}.png'))[..., :3]
        z = 1.16 - 0.02 * u
        s = int(1080 * z)
        im = cv2.resize(im, (s, s), interpolation=cv2.INTER_LINEAR)
        o = (s - 1080) // 2
        c[:, 420:1500] = im[o:o + 1080, o:o + 1080]
        col = RED if i == 3 else ORANGE
        text(c, CN[i], 70, 420, 150, CREAM, 'cn')
        text(c, EM.EMOTIONS[i][1], W - 70, 470, 66, col, 'en', 1, 'r', track=3)
        if u == 0:
            c = cv2.add(c, np.full_like(c, 60))
        return c
    u = t - 48
    c = solid(DARK, 6).copy()
    b = board((u + 16) % 108)
    k = out_expo(u / 18)
    x, y = int(70 - 300 * (1 - k)), 210
    x_ = max(0, x)
    c[y:y + b.shape[0], x_:x + b.shape[1]] = b[:, x_ - x:]
    for i in range(8):
        text(c, CN[i], x + 280 * (i % 4) + 137, y + 330 * (i // 4) + 278, 24, RED if i == 3 else CREAM, 'cn', k, 'm')
    s = data('data.json')['stats']
    rows = [(s['tris'], '个三角面'), (s['gn_nodes'], '个几何节点'), (s['channels'], '个控制通道'),
            (s['drivers'], '个驱动'), (s['keys'], '个关键帧'), (s['frames'], '帧动画')]
    for j, (n, lab) in enumerate(rows):
        q = out_expo((u - 6 - j * 4) / 20)
        text(c, f'{int(n * q):,}', 1590, 200 + j * 108, 74, ORANGE, 'en', min(1, q * 2), 'r')
        text(c, lab, 1612, 232 + j * 108, 30, CREAM, 'cn', min(1, q * 2))
    text(c, 'MISS MINUTES', 70, 66, 74, CREAM, 'en', k, track=4)
    text(c, 'Blender 5.3  ·  EEVEE  ·  Geometry Nodes', 74, 158, 24, ORANGE, 'en', k, track=1)
    text(c, '非官方爱好者学习作品。Miss Minutes 角色版权归漫威影业 / 迪士尼所有。', 70, 960, 24, GREY, 'cnr', k)
    if u > 82:
        c = (c * max(0.0, (95 - u) / 13.0)).astype(np.uint8)
    return c


SECTIONS = [(0, sec_open), (96, sec_layers), (384, sec_explode), (624, sec_camera), (816, sec_params),
            (1008, sec_data), (1296, sec_end)]


def render_frame(g):
    render_frame.now = g
    s, fn = [x for x in SECTIONS if x[0] <= g][-1]
    c = fn(g - s)
    if s and g - s < 4:                                              # shutter-like cut between chapters
        h = int(H / 2 * (1 - (g - s + 1) / 5.0) ** 2)
        c[:h], c[H - h:] = 0, 0
    cv2.imwrite(os.path.join(OUT, 'comp', f'{g:04d}.png'), c[..., ::-1], [cv2.IMWRITE_PNG_COMPRESSION, 1])
    return g


# ---------------------------------------------------------------------------
# sound: a clockwork groove at 120 bpm (1 beat = 12 frames), synthesised here
# ---------------------------------------------------------------------------
def soundtrack(path):
    sr = 48000
    n = int(sr * TOTAL / FPS)
    rng = np.random.default_rng(7)
    dry, wet = np.zeros((n, 2)), np.zeros((n, 2))

    def put(buf, sec, s, pan=0.0, vol=1.0):
        i = int(sec * sr)
        s = s[:max(0, n - i)] * vol
        buf[i:i + len(s), 0] += s * min(1, 1 - pan)
        buf[i:i + len(s), 1] += s * min(1, 1 + pan)

    tt = lambda d: np.arange(int(d * sr)) / sr
    note = lambda m: 440 * 2 ** ((m - 69) / 12)

    def click(f):
        t = tt(0.06)
        return np.sin(2 * np.pi * f * t) * np.exp(-t * 95) + 0.35 * rng.standard_normal(len(t)) * np.exp(-t * 420)

    def kick():
        t = tt(0.32)
        return np.sin(2 * np.pi * (46 * t + 9.5 * (1 - np.exp(-t * 26)))) * np.exp(-t * 9)

    def hat(d=0.05):
        t = tt(d * 3)
        return np.diff(rng.standard_normal(len(t) + 1)) * np.exp(-t / d * 2.2)

    def pluck(m, d=0.35):
        t = tt(d)
        f = note(m)
        return sum(np.sin(2 * np.pi * f * h * t) * np.exp(-t * (7 + 5 * h)) / h for h in (1, 2, 3, 4))

    def bass(m, d=0.24):
        t = tt(d)
        f = note(m)
        return np.tanh(1.6 * sum(np.sin(2 * np.pi * f * h * t) / h for h in (1, 2, 3))) * np.exp(-t * 6) \
            * np.minimum(1, t * 300)

    def whoosh(d=0.5, up=True):
        k = int(d * sr)
        x = np.fft.rfft(rng.standard_normal(k))
        fr = np.fft.rfftfreq(k, 1 / sr)
        s = np.zeros(k)
        for c0, a, b in ((700, 0.0, 0.5), (1800, 0.25, 0.75), (4200, 0.5, 1.0)):
            y = np.fft.irfft(x * np.exp(-((np.log(fr + 1) - np.log(c0)) / 0.35) ** 2), k)
            p = np.linspace(0, 1, k)
            s += y * np.exp(-((p - (a + b) / 2) / 0.22) ** 2)
        s = s if up else s[::-1]
        return s / (np.abs(s).max() + 1e-9)

    def boom():
        t = tt(1.4)
        return np.sin(2 * np.pi * (38 * t + 5 * (1 - np.exp(-t * 12)))) * np.exp(-t * 3.2) \
            + 0.25 * rng.standard_normal(len(t)) * np.exp(-t * 14)

    beats = int(TOTAL / 12)
    prog = [(57, (57, 60, 64, 69)), (53, (53, 57, 60, 65)), (55, (55, 59, 62, 67)), (52, (52, 56, 59, 64))]
    for b in range(beats):
        s = b * 0.5
        calm = 44 <= b < 52 or b < 4 or b >= beats - 3             # breathing room
        put(dry, s, click(2350 if b % 2 == 0 else 1750), -0.35 if b % 2 == 0 else 0.35, 0.30)
        root, chord = prog[(b // 8) % 4]
        if not calm:
            put(dry, s, kick(), 0, 0.80)
            put(dry, s + 0.25, hat(), 0.25, 0.10)
            put(dry, s + 0.125, hat(0.025), -0.3, 0.05)
            put(dry, s + 0.375, hat(0.025), -0.3, 0.05)
            for j, st in enumerate((0, 12, 0, 7)):
                put(dry, s + j * 0.125, bass(root - 24 + st, 0.14), 0, 0.20)
        for j in range(4):
            m = chord[(b * 4 + j * 3) % 4] + (12 if (b + j) % 3 else 24)
            put(wet, s + j * 0.125, pluck(m), 0.5 * math.sin(b * 1.7 + j), 0.055 if calm else 0.085)
    for b in range(0, beats, 8):                                    # warm pad, one chord per four seconds
        t = tt(4.3)
        env = np.minimum(1, t / 0.6) * np.minimum(1, (4.3 - t) / 0.6)
        for i, m in enumerate(prog[(b // 8) % 4][1]):
            put(wet, b * 0.5, sum(np.sin(2 * np.pi * note(m) * (1 + dt) * t) for dt in (-0.002, 0.0021)) * env,
                (-1) ** i * 0.4, 0.028)
    for g0, _ in SECTIONS[1:]:
        put(wet, g0 / FPS, boom(), 0, 0.60)
        put(wet, g0 / FPS - 0.5, whoosh(), 0, 0.22)
    put(wet, 26 / FPS, whoosh(1.2), 0, 0.20)
    for k in range(1, 8):
        put(wet, (96 + 24 * k - 7) / FPS, whoosh(0.45), 0.5 * (-1) ** k, 0.24)
    for g0, d in ((288 + 2, 1.0), (288 + 74, 0.8), (384 + 20, 1.6), (384 + 76, 0.9), (384 + 192, 1.0), (752 - 8, 0.5)):
        put(wet, g0 / FPS, whoosh(d), 0, 0.20)
    for i in range(8):
        put(dry, (816 + 24 * i) / FPS, pluck(81 + (0, 3, 7, 10, 12, 15, 19, 24)[i], 0.6), 0, 0.12)
        put(dry, (1296 + 6 * i) / FPS, kick(), 0, 0.5)
        put(dry, (1296 + 6 * i) / FPS, click(2600), 0.4 * (-1) ** i, 0.35)
    # small stereo room
    for d, g in ((0.031, 0.34), (0.047, 0.27), (0.083, 0.20), (0.127, 0.15), (0.193, 0.10), (0.271, 0.07)):
        k = int(d * sr)
        dry[k:] += wet[:-k, ::-1] * g
    x = dry + wet
    fade = np.minimum(1, np.minimum(np.arange(n) / (0.05 * sr), (n - np.arange(n)) / (1.2 * sr)))[:, None]
    x = np.tanh(x * 1.15 * fade)
    x *= 0.80 / np.abs(x).max()
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((x * 32767).astype('<i2').tobytes())


if __name__ == '__main__':
    os.makedirs(os.path.join(OUT, 'comp'), exist_ok=True)
    args = sys.argv[3:]
    jobs = 4
    if '-j' in args:
        jobs = int(args[args.index('-j') + 1])
        args = args[:args.index('-j')]
    fr = range(TOTAL)
    if args:
        fr = [int(v) for v in args[0].split(',')]
    with Pool(jobs) as p:
        for n, g in enumerate(p.imap(render_frame, fr, chunksize=6)):
            if n % 240 == 0:
                print('frame', g, flush=True)
    if not args:
        soundtrack(os.path.join(OUT, 'breakdown.wav'))
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-framerate', str(FPS), '-i',
                        os.path.join(OUT, 'comp', '%04d.png'), '-i', os.path.join(OUT, 'breakdown.wav'),
                        '-c:v', 'libx264', '-preset', 'slow', '-crf', '15', '-pix_fmt', 'yuv420p',
                        '-c:a', 'aac', '-b:a', '256k', '-movflags', '+faststart',
                        os.path.join(OUT, 'tech_breakdown.mp4')], check=True)
        print('film done')
