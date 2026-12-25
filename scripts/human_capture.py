"""Step 1 (normal Python, needs `pip install mediapipe`):
read a real human face with Google's MediaPipe Face Landmarker and save its 52 blendshape scores.

    python human_capture.py face_landmarker.task INPUT(.jpg/.png/.mp4) out.json

Model file: https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task
"""
import json
import sys
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

model, src, out = sys.argv[1:4]
video = src.lower().endswith(('.mp4', '.mov', '.avi', '.webm', '.mkv'))
with open(model, 'rb') as fh:                         # buffer: works with non-ASCII paths too
    base = BaseOptions(model_asset_buffer=fh.read())
opts = vision.FaceLandmarkerOptions(
    base_options=base, output_face_blendshapes=True, num_faces=1,
    running_mode=vision.RunningMode.VIDEO if video else vision.RunningMode.IMAGE)


def scores(res):
    return {c.category_name: round(float(c.score), 4) for c in res.face_blendshapes[0]} \
        if res.face_blendshapes else None


frames, fps = [], 24.0
with vision.FaceLandmarker.create_from_options(opts) as lm:
    if video:
        import cv2
        cap = cv2.VideoCapture(src)
        fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        i = 0
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            img = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
            frames.append(scores(lm.detect_for_video(img, int(i * 1000 / fps))))
            i += 1
    else:
        frames.append(scores(lm.detect(mp.Image.create_from_file(src))))
found = sum(f is not None for f in frames)
if not found:
    sys.exit('no face found in ' + src)
with open(out, 'w', encoding='utf-8') as fh:
    json.dump({'fps': fps, 'frames': frames}, fh)
print(f'{found}/{len(frames)} frames with a face -> {out}')
