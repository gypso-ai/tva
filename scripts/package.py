"""python package.py  ->  videos, stills and the comparison sheet from renders/frames (needs Pillow + ffmpeg)."""
import os
import shutil
import subprocess
from PIL import Image, ImageDraw, ImageFont
import emotions as EM

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
R = os.path.join(ROOT, 'renders')
FR = os.path.join(R, 'frames')
N, FPS = EM.LENGTH, 24
X264 = ['-c:v', 'libx264', '-preset', 'slow', '-crf', '15', '-pix_fmt', 'yuv420p', '-movflags', '+faststart']


def ff(*a):
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', *a], check=True)


def font(sz):
    for f in ('bahnschrift.ttf', 'arialbd.ttf'):
        try:
            return ImageFont.truetype(os.path.join(os.environ['WINDIR'], 'Fonts', f), sz)
        except OSError:
            pass
    return ImageFont.load_default(sz)


def label(im, text, sz, y, col):
    ImageDraw.Draw(im).text((im.width / 2, y), text, font=font(sz), fill=col, anchor='mm')


os.makedirs(os.path.join(R, 'clips'), exist_ok=True)
os.makedirs(os.path.join(R, 'stills'), exist_ok=True)

# clean clips (each one loops) and the full reel
seq = os.path.join(FR, 'f_%04d.png')
ff('-framerate', str(FPS), '-i', seq, *X264, os.path.join(R, 'emotions_reel.mp4'))
for i, (name, lab, _, peak) in enumerate(EM.EMOTIONS):
    ff('-framerate', str(FPS), '-start_number', str(1 + i * N), '-i', seq, '-frames:v', str(N), *X264,
       os.path.join(R, 'clips', f'{i + 1:02d}_{name}.mp4'))
    shutil.copy(os.path.join(FR, f'f_{1 + i * N + peak:04d}.png'),
                os.path.join(R, 'stills', f'{i + 1:02d}_{name}.png'))

# 4 x 2 board: all eight acting at once, laid out like emotional.png
tmp = os.path.join(R, '_grid')
shutil.rmtree(tmp, ignore_errors=True)
os.makedirs(tmp)
C, H, G = 474, 530, 6
W_, H_ = 4 * C + 4 * G, 2 * H + 2 * G


def board(frame_of):
    W = Image.new('RGB', (W_, H_), '#120906')
    for i, (name, lab, _, peak) in enumerate(EM.EMOTIONS):
        src = Image.open(os.path.join(FR, f'f_{1 + i * N + frame_of(peak):04d}.png')).convert('RGB')
        cell = Image.new('RGB', (C, H), src.getpixel((4, 4)))
        cell.paste(src.resize((C, C), Image.LANCZOS), (0, 0))
        label(cell, lab, 34, C + 22, '#FF5A4A' if name == 'angry' else '#F6D9A8')
        W.paste(cell, (G // 2 + i % 4 * (C + G), G // 2 + i // 4 * (H + G)))
    return W


for f in range(N):
    board(lambda p: f).save(os.path.join(tmp, f'g_{f:03d}.png'), compress_level=1)
ff('-stream_loop', '1', '-framerate', str(FPS), '-i', os.path.join(tmp, 'g_%03d.png'), *X264,
   os.path.join(R, 'emotions_board.mp4'))
shutil.rmtree(tmp)

# still sheet with the reference strip on top
sheet = board(lambda p: p)
ref = Image.open(os.path.join(ROOT, 'reference', 'emotional.png')).convert('RGB')
ref = ref.resize((W_, round(ref.height * W_ / ref.width)), Image.LANCZOS)
out = Image.new('RGB', (W_, ref.height + H_), '#120906')
out.paste(ref, (0, 0))
out.paste(sheet, (0, ref.height))
out.save(os.path.join(R, 'emotions_sheet.png'))
print('done')
