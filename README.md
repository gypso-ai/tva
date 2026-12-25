# Miss Minutes: a full-body expression rig in Blender

Eight emotions acted with face, limbs and clock dial. The face is fully procedural: Geometry Nodes shapes driven by sliders that use the blendshape names of Google's MediaPipe Face Landmarker.

[![Tech breakdown: render passes, exploded view, virtual camera, face rig, performance data](renders/tech_breakdown.webp)](renders/tech_breakdown.mp4)

*Highlights from the tech breakdown. Click for the full 60-second film with sound (1080p, on-screen text in Chinese).*

| | |
| --- | --- |
| Blender | 5.3.1, EEVEE |
| Geometry | 120,000 triangles in 92 mesh and curve objects, including hidden effects such as steam and tears |
| Rig | 88 control channels, 216 drivers, 3,831 Geometry Nodes nodes |
| Animation | 8 looping actions, 864 frames at 24 fps, 4,672 keyframes |

## The eight emotions

[![All eight emotions playing side by side](renders/emotions_board.webp)](renders/emotions_board.mp4)

Each clip lasts 108 frames (4.5 seconds) and starts and ends on the same neutral pose, so it loops on its own. There is no set and there are no props, only the character.

| Frames | Emotion | Face | Body | Dial |
| --- | --- | --- | --- | --- |
| 1–108 | Happy | Smile blooms, eyes squeeze into ^ ^ | Open-palm "ta-da", heel digs, giggles behind one hand, back-kick and wave | Marks advance a quarter turn, then one step per bounce |
| 109–216 | Suspicious | One brow down, one up, side-eye | Turns a shoulder, holds her chin, creeps closer and wags a finger | Ticks backwards with her gaze, then snaps back |
| 217–324 | Excited | Wide shiny eyes, huge open smile | Star jump, runs on the spot, second star jump | The whole clock spins like a coin; marks burst outward |
| 325–432 | Angry | Turns red, clenched teeth, then a hard frown | Stomps, pumps her fists, points at you | Marks rattle and burst outward |
| 433–540 | Tearful | Eyes fill up and spill over | Pigeon toes, two sobs, wipes an eye with her glove | Marks sag and shrink |
| 541–648 | Deadpan | Flat lids, one very slow blink | Completely still, except for one limp "really?" hand | Ticks like a second hand, once every half second |
| 649–756 | Bored | Eye-roll and a long sigh | Slumps onto her fist, ankles crossed, one arm swinging | Rolls half a turn with her eyes, then runs backwards |
| 757–864 | Puzzled | Looks up, squiggly mouth | Scratches her head, tries the other side, shrugs | Turns forward, stops, turns back, like gears |

The [comparison sheet](renders/emotions_sheet.png) shows the results next to the reference image.

## Getting started

Open `miss_minutes_emotions.blend` and press Space.

To pose her yourself, first mute the `Emotions` tracks in the NLA editor, because the animation overrides manual values. Then:

- **Face:** select `MM_FaceCtrl` above her head and drag the sliders under *Object Properties → Custom Properties*. The mesh updates live.
- **Limbs:** move the empties `MM_BodyCtrl`, `MM_HandL/R`, `MM_ElbowL/R` and `MM_FootL/R`. Arms and legs follow.
- **Dial:** `x_dialTurn` moves the hour marks (in hours) and `x_dialPulse` pushes them out or pulls them in. Rotate `MM_Root` around Z to spin the whole clock.

Good to know:

- The first 51 sliders are MediaPipe blendshapes, such as `mouthSmileLeft` and `browInnerUp`. Sliders starting with `x_` are cartoon extras: pupil size, tears, rage, steam, clenched teeth, hand shapes.
- On the face, *Left* and *Right* are the character's own, so *Left* is on the right side of the screen. On the limb controls, L and R are screen sides.
- `cheekPuff`, `jawForward`, `mouthClose` and `mouthRollUpper` exist for compatibility only and have no effect.
- Each emotion is a separate action (`EMO_HAPPY` and so on) that you can reorder, stretch or blend in the NLA editor.

## Drive her with a real face

```powershell
pip install mediapipe
python scripts\human_capture.py face_landmarker.task your_video.mp4 capture.json
blender -b miss_minutes_emotions.blend --python scripts\human_apply.py -- capture.json output.blend
```

The download link for the model file is at the top of `human_capture.py`. Only the face is transferred; the body stays neutral. Photo and video input have both been tested with Google's sample portrait, but not yet with longer footage of a real performance.

## Files

| Path | Contents |
| --- | --- |
| `miss_minutes_emotions.blend` | The project file |
| `renders/tech_breakdown.mp4` | 60-second tech breakdown, 1920×1080, with sound |
| `renders/emotions_reel.mp4` | All eight emotions in a row, 1080×1080, 36 seconds |
| `renders/emotions_board.mp4` | All eight emotions side by side |
| `renders/clips/`, `renders/stills/` | One video and one still per emotion |
| `scripts/emotions.py` | Timing and poses of every performance |
| `scripts/gn.py` | Shape formulas for eyes, brows, mouth and limbs |
| `scripts/rig.py` | How the sliders drive those shapes |
| `scripts/char_mm.py` | Body, gloves and boots |

## Rebuild everything

Run these from the repository root. `blender` and `ffmpeg` must be on your PATH, and the Python scripts need Pillow, NumPy and OpenCV. The fonts used in the videos ship with Windows.

```powershell
blender -b --factory-startup --python scripts\build.py
blender -b miss_minutes_emotions.blend --python scripts\render.py -- renders\frames 1080 8 1-864
python scripts\package.py
```

<details>
<summary>Rebuild the tech breakdown film</summary>

This needs the frames in `renders\frames` from the step above.

```powershell
$jobs = @(
  "dump",
  "pass wire 1-60,217-249 100",   "pass beauty 1-96,377-417 100", "pass clay 233-273 100",
  "pass normal 257-297 100",      "pass depth 281-321 100",       "pass id 305-345 100",
  "pass line 329-369 100",        "pass flat 353-393 100",
  "explode beauty 0-239",         "explode wire 0-110",
  "orbit main 0-191",             "orbit witness 0-191",
  "slider beauty 0-191",          "slider wire 0-191"
)
$jobs += "wire","clay","normal","depth","id","line","flat","beauty" | ForEach-Object { "pass $_ 409-504 50" }
foreach ($j in $jobs) {
  blender -b miss_minutes_emotions.blend --python scripts\breakdown_render.py -- elements $j.Split(" ")
}
python scripts\breakdown_comp.py elements film
```

The result is `film\tech_breakdown.mp4`. Every value, curve, motion trail and driver formula in the film is exported from the project file. The soundtrack is synthesised by `breakdown_comp.py`.

</details>

## How the expressions were made

- The expressions were designed by hand, using action units from the Facial Action Coding System (FACS) as a guide. They were not trained on or fitted to a dataset.
- The slider names and the face capture come from Google's open-source MediaPipe.
- The body language borrows habits seen in stills and posters from *Loki*: open palms, heel digs, leaning in, a hand beside the face, crossed legs.

## Disclaimer

This is unofficial fan work made for learning, and it is not affiliated with or endorsed by the rights holders. Miss Minutes is a character from Marvel Studios' *Loki*, and all rights belong to Marvel and Disney. No licence for commercial use is granted.
