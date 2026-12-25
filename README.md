# Miss Minutes 表情 Demo（Blender 5.3.1）

![8 个表情](renders/emotions_sheet.png)

只有角色本身，没有场景和道具。对应 `reference/emotional.png` 的 8 个表情，每个 108 帧（4.5 秒，24 fps），首尾都回到中性姿势，可单独循环。

## 文件

| 路径 | 内容 |
| --- | --- |
| `miss_minutes_emotions.blend` | 工程文件，打开按空格即可播放 |
| `renders/emotions_board.mp4` | 8 个表情同屏，排列与参考图一致 |
| `renders/emotions_reel.mp4` | 8 个表情依次播放，1080×1080，36 秒 |
| `renders/emotions_sheet.png` | 参考图与成品对照 |
| `renders/clips/`、`renders/stills/` | 每个表情的单独视频和静帧 |

## 时间轴

| 帧 | 表情 | 脸 | 肢体 | 表盘 |
| --- | --- | --- | --- | --- |
| 1–108 | HAPPY | 笑容绽开，眯成 ^ ^ | 摊手亮相、左右脚跟点地，捂脸笑着踮脚，后踢腿挥手 | 刻度转四分之一圈到位，每次弹跳走一格 |
| 109–216 | SUSPICIOUS | 一眉压低一眉挑起，斜视 | 后仰侧身、托下巴、点脚，两步逼近并摇手指 | 随视线一格一格倒转，再猛地弹回 |
| 217–324 | EXCITED | 眼睛放光，张嘴大笑 | 开合跳，握拳原地小跑，再次开合跳 | 整个钟像硬币一样自转，刻度外弹、飞转 |
| 325–432 | ANGRY | 由橙变红，咬牙后绷成倒弧嘴 | 叉开腿蓄力，左右轮流跺脚挥拳，最后叉腰指人 | 刻度颤抖、向外炸开 |
| 433–540 | TEARFUL | 泪水蓄满后滚落 | 内八字缩成一团，抽泣两次，用手背擦眼睛 | 刻度下垂、收缩 |
| 541–648 | DEADPAN | 眼皮拉平，一次慢眨眼 | 全身静止，只抬起一只手“真的吗？”再垂下 | 像秒针一样每半秒走一格 |
| 649–756 | BORED | 翻白眼，叹气 | 托腮歪倒、脚踝交叉，手臂像钟摆一样晃，叹气时膝盖发软 | 随翻白眼转半圈，叹气时倒退 |
| 757–864 | PUZZLED | 歪头看天，波浪嘴 | 挠头、脚尖蹭地，换边再想，最后耸肩摊手 | 像齿轮一样正转、停住、反转 |

肢体姿势参考了《洛基》剧照和海报中的习惯动作：摊手、脚跟点地、侧身前倾、手举到脸旁、双腿交叉。

## 怎么调表情

选中角色头顶的 `MM_FaceCtrl`，在“物体属性 → 自定义属性”里拖滑块，脸会实时变形。

- 前 51 个滑块使用 Google MediaPipe Face Landmarker 的 blendshape 名称（`mouthSmileLeft`、`browInnerUp` 等）。Left / Right 指角色自己的左右，所以 Left 在画面右侧。其中 `cheekPuff`、`jawForward`、`mouthClose`、`mouthRollUpper` 仅为兼容保留，拖动没有效果。
- `x_` 开头的是卡通专用项：瞳孔大小、泪水、变红、蒸汽、咬牙、手型等。
- 表盘用 `x_dialTurn`（刻度转动，单位小时）和 `x_dialPulse`（刻度外弹或收缩）控制；整个钟自转用 `MM_Root` 的 Z 旋转。
- 肢体直接移动空物体：`MM_BodyCtrl`、`MM_HandL/R`、`MM_ElbowL/R`、`MM_FootL/R`。这里的 L / R 指画面左右。手臂和腿会自动跟随。
- 时间轴上的动画会覆盖手动数值。想自由摆表情，先在 NLA 编辑器里静音 `Emotions` 轨道。
- 每个表情是一个独立动作（`EMO_HAPPY` 等），在 NLA 里可以换顺序、拉伸或混合。

## 用真人表情驱动

```powershell
pip install mediapipe
python scripts\human_capture.py face_landmarker.task 你的视频.mp4 capture.json
blender -b miss_minutes_emotions.blend --python scripts\human_apply.py -- capture.json 输出.blend
```

模型文件的下载地址写在 `human_capture.py` 开头。只迁移面部，身体保持中性姿势。照片和视频输入都已用谷歌的示例人像跑通；真人长视频的效果还没有验证。

## 数据来源说明

- 用到的谷歌开源内容是 MediaPipe 的人脸模型和 blendshape 标准。
- 8 个表情和肢体动作按 FACS 面部动作单元与剧照手工设计，没有用数据集训练或拟合。
- 谷歌的 Facial Expression Comparison 数据集没有用上，尝试过的下载地址都返回 404。

## 重新生成

```powershell
blender -b --factory-startup --python scripts\build.py
blender -b miss_minutes_emotions.blend --python scripts\render.py -- renders\frames 1080 8 1-864
python scripts\package.py
```

表演节奏和姿势都在 `scripts/emotions.py`，脸部形状公式在 `scripts/gn.py`，滑块与形状的对应关系在 `scripts/rig.py`。身体、手套和鞋沿用原工程的 `char_mm.py`。

## 声明

Miss Minutes 是漫威影业 / 迪士尼《洛基》中的角色，版权归其所有。本仓库是非官方的爱好者学习作品，与版权方无关，不附带任何商用授权。
