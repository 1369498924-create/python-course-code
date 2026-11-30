# -*- coding: utf-8 -*-
"""
动态圣诞树（pygame 版 · 赛博粒子风格）
------------------------------------------------------------------
外观（对照新录屏）：
  - 深蓝黑渐变背景，左右两侧叠加半透明代码字符（赛博编程氛围）
  - 白 / 冰蓝细碎粒子组成多层圆锥树冠；金色、冰蓝、银白装饰球
  - 两条冰蓝发光螺旋灯带绕树盘旋上升（一条实心光带、一条点状虚线）
  - 树顶白蓝星芒，带放射光束；右下角花体 Merry Christmas

保留的功能：
  - 900 个照片槽位：照片放进 assets/photos/ 自动循环贴图；
    没放照片的槽位显示冰蓝碎片占位
  - 六种手势：握拳合体 / 张开散开 / 点赞音乐 / OK 放大照片 /
    食指开关旋转 / V 字视角回正
  - 右上角摄像头小窗：手部 21 点骨架追踪，打不开自动降级不崩
  - 聚拢 / 散开双态、散开时水平环绕轨道环、飘雪、远景星尘
  - 鼠标拖动 3D 旋转 + 惯性、自动旋转、空格 / 按钮切换、M 键背景音乐

运行方式（建议使用项目 .venv，已装好依赖）：
  .venv/Scripts/python main.py
退出：ESC 或关闭窗口
"""

import math
import random
import sys
import io
import os
import wave
import struct
import shutil
import tempfile
import threading
import time

import pygame

# 摄像头 / 手部识别依赖：缺失或初始化失败时自动降级，不影响圣诞树主画面
try:
    import cv2
    import mediapipe as mp
    from mediapipe.tasks.python import vision as mp_vision
    from mediapipe.tasks.python.core import base_options as mp_base_options
    CAMERA_STACK_OK = True
except Exception:
    cv2 = mp = mp_vision = mp_base_options = None
    CAMERA_STACK_OK = False

# ==================== 基础常量 ====================
WIDTH, HEIGHT = 1280, 800          # 窗口尺寸
FPS = 60                            # 帧率
TREE_H = 1.10                      # 树高（归一化坐标）
TREE_R = 0.50                      # 树底半径（归一化坐标）
PAPER_COUNT = 900                   # 照片槽位 / 碎片粒子数量
BALL_COUNT = 110                    # 装饰球数量
SNOW_COUNT = 130                    # 雪花数量
STAR_COUNT = 70                     # 远景星尘数量
FOCAL = 2.2                        # 透视焦距，越大越接近正交投影

# 背景深蓝黑纵向渐变（顶部略亮 → 底部近黑）
BG_TOP = (13, 25, 43)
BG_BOTTOM = (4, 8, 16)

# 螺旋灯带配色：冰蓝发光
SPIRAL_COLOR = (150, 219, 255)
SPIRAL_DOT_COLOR = (210, 238, 255)

# 背景伪代码行（赛博氛围装饰，纯视觉，不参与交互）
CODE_LINES = [
    "const TOP = -1.02, BASE = 0.62, GROUND = 1.00;",
    "const heightOf = y => (y - TOP) / (GROUND - TOP);",
    "function branchPoint(a, b, s) {",
    "  const r = 0.02 * s * b.l;",
    "  const a = a.az + b.bend + Math.sin(s * Math.PI);",
    "  const y = b.y0 - b.l * s + 0.14 * s + 0.36 * noise;",
    "  return [Math.cos(a) * r, y, Math.sin(a) * r];",
    "}",
    "function addParticle(x, y, z, tx, tz, ox, oz, count) {",
    "  const rad = Math.hypot(x, z, 2) || 1;",
    "  for (let i = 0; i < count; i++) {",
    "    const dx = tx * 0.7 + r(1, 1), dy = r(-0.2, 0.9);",
    "    const du = Math.hypot(dx, dy), zx = Math.hypot(zx, 0.007, 0.014);",
    "    parts.push({ kind: 0, x, y, z, vx: dx / du, vy: dy / du,",
    "      vx: r(-0.003, 0.008), y: r(-0.006, 0.06), life: 0.36,",
    "      ox: r(-0.7, 0.7), oz: r(-0.7, 0.7), alpha: 0.9 });",
    "  }",
    "}",
    "const BAUBLES = [",
    '  bauble("#e9962e", "#3d280f", "#fff1b0"),',
    '  bauble("#0b554a", "#4a3209", "#fff8d8"),',
    '  bauble("#5f54d6", "#0b2a3d", "#fb25fff"),',
    "];",
]

# 右上角摄像头 debug 小窗与显隐按钮
DEBUG_RECT = pygame.Rect(WIDTH - 284, 20, 260, 168)
DEBUG_BTN_RECT = pygame.Rect(WIDTH - 372, HEIGHT - 64, 150, 44)
# 手部关键点模型（随程序打包在 assets 目录）
MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "assets", "hand_landmarker.task")
# 照片目录：把 jpg/png/bmp 照片放进此文件夹，会自动贴到圣诞树的各个槽位
PHOTO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "assets", "photos")
# MediaPipe 手部 21 点骨架连线（点编号 0-20）
HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20),
    (0, 17),
]

# ==================== 手势识别（基于 21 点几何判定，无需额外模型） ====================
# 手势标识 → 中文说明（界面图例与 debug 窗共用）
GESTURE_LABELS = {
    "FIST": "握拳 · 合体",
    "PALM": "张开 · 散开",
    "THUMBS_UP": "点赞",
    "OK": "OK · 放大照片",
    "POINT_UP": "食指 · 旋转开关",
    "VICTORY": "V · 视角回正",
    "NONE": "未识别手势",
}


def _dist(a, b):
    """二维欧氏距离。"""
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _finger_extended(tip, pip, wrist, pts):
    """指尖到手腕的距离明显大于近节关节到手腕 → 视为该指伸直；
    介于二者之间的灰区按弯曲处理，避免握拳时某指读数偏直就漏判。"""
    return _dist(pts[tip], wrist) > _dist(pts[pip], wrist) * 1.08


def _finger_strict_up(tip, pip, wrist, pts):
    """更严格的伸直判定（比值阈值更高），用于区分『真食指上指』与『握拳时食指偏直』。"""
    return _dist(pts[tip], wrist) > _dist(pts[pip], wrist) * 1.18


def classify_gesture(pts):
    """根据 21 个归一化关键点判断手势，返回 GESTURE_LABELS 中的标识。"""
    if not pts or len(pts) < 21:
        return "NONE"
    wrist = pts[0]
    index = _finger_extended(8, 6, wrist, pts)    # 食指（宽松）
    middle = _finger_extended(12, 10, wrist, pts)  # 中指
    ring = _finger_extended(16, 14, wrist, pts)    # 无名指
    pinky = _finger_extended(20, 18, wrist, pts)   # 小指
    index_up = _finger_strict_up(8, 6, wrist, pts)  # 食指（严格，用于上指/剪刀手）
    thumb = _dist(pts[4], wrist) > _dist(pts[3], wrist) * 1.05  # 拇指
    n_ext = sum([index, middle, ring, pinky])

    # OK：拇指尖与食指尖相触，中 / 无名 / 小三指伸直
    if _dist(pts[4], pts[8]) < 0.13 and middle and ring and pinky:
        return "OK"
    # 四指全伸：张开手掌
    if n_ext == 4:
        return "PALM"
    # 食指 + 中指伸直，其余弯曲：剪刀手
    if index_up and middle and not ring and not pinky:
        return "VICTORY"
    # 仅食指伸直：指向上方（严格伸直，避免半握拳误触）
    if index_up and not middle and not ring and not pinky:
        return "POINT_UP"
    # 握拳兜底：中 / 无名 / 小三指拳起即视为拳（食指可偏直），统一归握拳，
    # 不再因拇指竖起改判点赞，避免握拳被误判导致合体不触发
    if not middle and not ring and not pinky:
        return "FIST"
    return "NONE"

# 装饰球配色：暖金为主，配冰蓝、银白（对照新录屏）
BALL_COLORS = [
    (246, 196, 83), (238, 170, 60), (255, 224, 150),
    (143, 208, 232), (110, 178, 214), (232, 242, 248),
]
# 碎片粒子底色：白 → 冰蓝 → 浅青，树冠上部偏白、下部偏青
SHARD_SHADES = [
    (255, 255, 255), (224, 240, 252), (178, 222, 246),
    (140, 200, 232), (206, 232, 248),
]

random.seed(20261225)              # 固定随机种子，每次打开树形一致


# ==================== 粒子生成 ====================
def home_position():
    """在圆锥树冠内取一个随机 3D 坐标（树成型时的目标位置）。"""
    t = random.random() ** 0.72     # 0=树底，1=树顶；幂次让底部粒子更密
    y = t * TREE_H
    # 半径随高度线性收窄，再乘随机系数让树冠蓬松
    r = TREE_R * (1 - t) ** 0.85 * (0.3 + 0.7 * random.random())
    a = random.uniform(0, math.tau)
    return (math.cos(a) * r, y, math.sin(a) * r)


def orbit_params():
    """散开状态下的公转轨道参数：半径、高度、起始角、速度、摆动相位。"""
    return {
        "r": 0.70 + random.random() * 0.65,
        "y": -0.32 + random.random() * 1.15,
        "angle0": random.uniform(0, math.tau),
        "speed": (0.15 + random.random() * 0.45) * random.choice([-1, 1]),
        "wobble": random.uniform(0, math.tau),
    }


PHOTO_EXTS = (".jpg", ".jpeg", ".png", ".bmp")
PHOTO_THUMB = 72   # 照片缩略图缓存边长（像素）
PHOTO_FULL = 520   # 灯箱放大时大图的最大边长（像素）


def _cover_square(img, size):
    """等比缩放后居中裁剪成正方形，避免照片拉伸变形。"""
    w, h = img.get_size()
    scale = max(size / w, size / h)
    img = pygame.transform.scale(img, (max(1, int(w * scale)), max(1, int(h * scale))))
    w, h = img.get_size()
    x, y = (w - size) // 2, (h - size) // 2
    return img.subsurface((x, y, size, size)).copy()


def _fit_contain(img, max_w, max_h):
    """等比缩放到不超过 max_w × max_h（保留原比例，不裁剪），供灯箱大图使用。"""
    w, h = img.get_size()
    scale = min(max_w / w, max_h / h, 1.0)
    if scale >= 1.0:
        return img.copy()
    return pygame.transform.smoothscale(img, (max(1, int(w * scale)), max(1, int(h * scale))))


def load_photos(photo_dir):
    """读取目录下所有图片，返回 [{"thumb","full","name"}]；目录为空或损坏时返回空列表。"""
    photos = []
    if not os.path.isdir(photo_dir):
        return photos
    for name in sorted(os.listdir(photo_dir)):
        if not name.lower().endswith(PHOTO_EXTS):
            continue
        path = os.path.join(photo_dir, name)
        try:
            # 经 BytesIO 读取，规避 Windows 中文路径下 image.load 直接打开失败
            with open(path, "rb") as f:
                data = f.read()
            img = pygame.image.load(io.BytesIO(data)).convert()
            thumb = _cover_square(img, PHOTO_THUMB)
            full = _fit_contain(img, PHOTO_FULL, PHOTO_FULL)
            photos.append({"thumb": thumb, "full": full,
                           "name": os.path.splitext(name)[0]})
        except Exception:
            continue
    return photos


def make_particles(photos=None):
    """生成照片槽位碎片与装饰球粒子列表；照片循环分配到各个槽位。"""
    photos = photos or []
    particles = []
    for i in range(PAPER_COUNT):
        pi = i % len(photos) if photos else -1
        particles.append({
            "kind": "paper",
            "home": home_position(),
            "orbit": orbit_params(),
            "color": random.choice(SHARD_SHADES),
            "size": 0.012 + random.random() * 0.014,   # 归一化尺寸
            "rot0": random.uniform(0, math.tau),
            "rot_speed": (random.random() - 0.5) * 2.4,
            "shade": random.random(),
            "shape": random.randint(0, 2),             # 0 方块 / 1 横条 / 2 竖条
            "photo": photos[pi]["thumb"] if pi >= 0 else None,
            "photo_idx": pi,
        })
    for _ in range(BALL_COUNT):
        particles.append({
            "kind": "ball",
            "home": home_position(),
            "orbit": orbit_params(),
            "color": random.choice(BALL_COLORS),
            "size": 0.016 + random.random() * 0.018,
            "rot0": 0.0,
            "rot_speed": 0.0,
            "shade": random.random(),
            "photo": None,
        })
    return particles


def make_flakes():
    """生成雪花：位置、半径、下落速度、摆动相位与幅度、透明度。"""
    flakes = []
    for _ in range(SNOW_COUNT):
        flakes.append({
            "x": random.random() * WIDTH,
            "y": random.random() * HEIGHT,
            "r": 0.7 + random.random() * 2.0,
            "v": 0.35 + random.random() * 1.0,
            "sway": random.uniform(0, math.tau),
            "sway_amp": 0.25 + random.random() * 0.7,
            "alpha": 0.25 + random.random() * 0.55,
        })
    return flakes


def make_stars():
    """生成远景星星：位置、半径、闪烁相位。"""
    stars = []
    for _ in range(STAR_COUNT):
        stars.append({
            "x": random.random() * WIDTH,
            "y": random.random() * HEIGHT * 0.65,
            "r": 0.4 + random.random() * 1.0,
            "phase": random.uniform(0, math.tau),
        })
    return stars


# ==================== 3D 投影 ====================
def project(px, py, pz, angle, cx, cy, scale_base):
    """绕 Y 轴旋转后做透视投影，返回屏幕坐标、缩放系数与深度 z。"""
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    x1 = px * cos_a - pz * sin_a
    z1 = px * sin_a + pz * cos_a
    k = FOCAL / (FOCAL - z1)
    sx = cx + x1 * k * scale_base
    sy = cy - py * k * scale_base
    return (sx, sy, k, z1)


# ==================== 音乐（程序内合成，无外部素材） ====================
MELODY = [
    # (频率 Hz, 拍数)  Jingle Bells 主旋律
    (659.25, .3), (659.25, .3), (659.25, .6),
    (659.25, .3), (659.25, .3), (659.25, .6),
    (659.25, .3), (783.99, .3), (523.25, .45), (587.33, .15), (659.25, .9),
    (698.46, .3), (698.46, .3), (698.46, .45), (698.46, .15),
    (698.46, .3), (659.25, .3), (659.25, .3), (659.25, .15),
    (659.25, .3), (587.33, .3), (587.33, .3), (659.25, .3), (587.33, .6), (783.99, .9),
]
BEAT = 0.34  # 每拍秒数


def build_melody_sound():
    """用标准库合成一段 WAV 旋律，返回 pygame Sound；mixer 不可用时返回 None。"""
    try:
        rate = 22050
        samples = []
        for freq, beats in MELODY:
            n = int(rate * beats * BEAT)
            for i in range(n):
                # 起音渐入、尾音渐出，避免爆音
                env = min(1.0, i / (rate * 0.02)) * max(0.0, 1 - i / n)
                samples.append(int(0.25 * env * math.sin(2 * math.pi * freq * i / rate) * 32767))
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(rate)
            wf.writeframes(struct.pack("<" + "h" * len(samples), *samples))
        buf.seek(0)
        return pygame.mixer.Sound(buf)
    except Exception:
        return None


# ==================== 绘制辅助 ====================
def load_font(path, size):
    """直接加载字体文件；失败时回退 pygame 默认字体（不经过 SysFont 枚举）。"""
    try:
        return pygame.font.Font(path, size)
    except Exception:
        return pygame.font.Font(None, size)


def draw_shard(surf, sx, sy, size, rot, color, shape):
    """画一枚赛博碎片：方块 / 横条 / 竖条，随旋转角朝向（直接算四角，开销低）。"""
    if shape == 1:        # 横条：宽扁
        hw, hh = size, size * 0.38
    elif shape == 2:      # 竖条：窄长
        hw, hh = size * 0.38, size
    else:                 # 小方块
        hw = hh = size
    corners = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    pts = []
    for x, y in corners:
        rx = x * math.cos(rot) - y * math.sin(rot)
        ry = x * math.sin(rot) + y * math.cos(rot)
        pts.append((sx + rx, sy + ry))
    pygame.draw.polygon(surf, color, pts)


def draw_snowflake(surf, sx, sy, r, color, alpha=220):
    """画一枚六角小雪花：六根主枝 + 两侧小分叉，用于树底与背景点缀。"""
    col = (*color, alpha)
    layer = pygame.Surface((r * 4, r * 4), pygame.SRCALPHA)
    cx = cy = r * 2
    for i in range(6):
        a = math.pi / 3 * i
        ex = cx + math.cos(a) * r
        ey = cy + math.sin(a) * r
        pygame.draw.line(layer, col, (cx, cy), (ex, ey), 2)
        # 主枝中段两侧小分叉
        for k in (0.55, 0.8):
            bx = cx + math.cos(a) * r * k
            by = cy + math.sin(a) * r * k
            for side in (-1, 1):
                ba = a + side * 0.5
                pygame.draw.line(layer, col, (bx, by),
                                 (bx + math.cos(ba) * r * 0.28,
                                  by + math.sin(ba) * r * 0.28), 1)
    surf.blit(layer, (sx - cx, sy - cy))


def draw_starburst(surf, sx, sy, radius, color, glow_color, t):
    """树顶星芒：核心亮星 + 放射细光线 + 一条水平镜头光束，带呼吸闪动。"""
    pulse = 1 + 0.12 * math.sin(t * 2.4)
    R = radius * pulse

    # 外发光光晕（两层半透明圆）
    glow = pygame.Surface((int(R * 8), int(R * 8)), pygame.SRCALPHA)
    g = R * 4
    pygame.draw.circle(glow, (*glow_color, 60), (g, g), R * 3.2)
    pygame.draw.circle(glow, (*glow_color, 100), (g, g), R * 1.8)
    surf.blit(glow, (sx - g, sy - g))

    # 水平镜头光束（长条半透明渐变近似：两条横向矩形）
    beam = pygame.Surface((int(R * 12), int(R * 2.2)), pygame.SRCALPHA)
    bw, bh = beam.get_size()
    pygame.draw.rect(beam, (*glow_color, 70), (0, bh * 0.32, bw, bh * 0.36),
                     border_radius=int(bh * 0.18))
    surf.blit(beam, (sx - bw / 2, sy - bh / 2))

    # 八根放射细光线
    for i in range(8):
        a = math.pi / 4 * i + 0.15 * math.sin(t)
        ln = R * (2.2 if i % 2 == 0 else 1.3)
        ex = sx + math.cos(a) * ln
        ey = sy + math.sin(a) * ln
        pygame.draw.line(surf, (*color, 180), (sx, sy), (ex, ey), 2)

    # 核心白亮星形（小五角星）
    pts = []
    for i in range(10):
        r = R if i % 2 == 0 else R * 0.42
        a = -math.pi / 2 + i * math.pi / 5
        pts.append((sx + math.cos(a) * r, sy + math.sin(a) * r))
    pygame.draw.polygon(surf, color, pts)
    pygame.draw.circle(surf, (255, 255, 255), (int(sx), int(sy)), max(2, int(R * 0.3)))


# ==================== 摄像头手部追踪 ====================
class CameraTracker:
    """后台线程读取摄像头并跑手部关键点识别；主线程只取最新结果绘制。"""

    def __init__(self, model_path):
        self.available = False
        self.status = "摄像头未启用"
        self.frame = None            # 最新 BGR 帧（numpy 数组）
        self.hand_pts = []           # 手部 21 点（归一化坐标，已做水平镜像）
        self.hand_gesture = "NONE"   # 当前识别出的手势标识
        self._lock = threading.Lock()
        self._running = False
        self._thread = None
        self._cap = None
        self._detector = None
        self._model_tmp = None
        self._model_path = model_path

    def _copy_ascii_model(self, src):
        """把模型复制到纯 ASCII 可写目录，规避 C++ 层打不开中文路径的问题。"""
        candidates = [
            os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "Temp"),
            "C:\\mp_assets",
            tempfile.gettempdir(),
        ]
        for d in candidates:
            try:
                os.makedirs(d, exist_ok=True)
                dst = os.path.join(d, "xmas_hand.task")
                shutil.copy2(src, dst)
                with open(dst, "rb") as f:
                    f.read(16)
                return dst
            except OSError:
                continue
        return src

    def _try_open_camera(self):
        """遍历索引与后端打开摄像头，并读一帧验证；成功返回 cap，失败返回 None。"""
        for cam_idx in (0, 1, 2):
            for be in (cv2.CAP_MSMF, cv2.CAP_DSHOW):
                cap = cv2.VideoCapture(cam_idx, be)
                if cap.isOpened():
                    ok, _ = cap.read()   # 打开后必须真能读到帧，否则视为占用/失效
                    if ok:
                        return cap
                cap.release()
        return None

    def start(self):
        """初始化摄像头与手部识别；打开失败不放弃，后台线程定期自动重连。"""
        if not CAMERA_STACK_OK:
            self.status = "缺少视觉依赖"
            return
        if not os.path.exists(self._model_path):
            self.status = "手部模型缺失"
            return
        try:
            # C++ 模型层打不开含中文的路径，先复制到纯 ASCII 临时目录再加载
            self._model_tmp = self._copy_ascii_model(self._model_path)

            base = mp_base_options.BaseOptions(model_asset_path=self._model_tmp)
            opts = mp_vision.HandLandmarkerOptions(
                base_options=base, num_hands=1,
                running_mode=mp_vision.RunningMode.VIDEO,
                min_hand_detection_confidence=0.4,
                min_tracking_confidence=0.4,
            )
            self._detector = mp_vision.HandLandmarker.create_from_options(opts)

            self._cap = self._try_open_camera()
            if self._cap is not None:
                self.available = True
                self.status = "追踪中"
            else:
                self.available = False
                self.status = "摄像头被占用，等待重连…"

            self._running = True
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        except Exception as exc:
            print("Tracker init failed:", repr(exc), file=sys.stderr)
            self.status = "摄像头初始化失败"
            self.available = False

    def _loop(self):
        """后台线程：无设备时每 2 秒重连；有设备时读帧 → 手部推理 → 缓存。"""
        ts = 0
        fail_streak = 0
        while self._running:
            # ---- 摄像头未连接：定期尝试重连（占用方释放后自动接上）----
            if self._cap is None:
                time.sleep(2.0)
                if not self._running:
                    break
                self._cap = self._try_open_camera()
                if self._cap is not None:
                    fail_streak = 0
                    self.available = True
                    self.status = "追踪中"
                else:
                    self.available = False
                    self.status = "摄像头被占用，等待重连…"
                continue

            # ---- 已连接：读帧 ----
            ok, frame = self._cap.read()
            if not ok:
                fail_streak += 1
                if fail_streak >= 30:   # 连续约 1 秒读不到帧，判定设备掉线，释放后重连
                    try:
                        self._cap.release()
                    except Exception:
                        pass
                    self._cap = None
                    self.available = False
                    self.status = "摄像头掉线，等待重连…"
                time.sleep(0.03)
                continue
            fail_streak = 0

            try:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                ts += 33   # 推理时间戳必须单调递增
                result = self._detector.detect_for_video(mp_img, ts)
                pts = []
                if result.hand_landmarks:
                    hand = result.hand_landmarks[0]
                    if hasattr(hand, "landmark"):    # 兼容不同封装：有的版本外层带 landmark 属性
                        hand = hand.landmark
                    for lm in hand:
                        pts.append((1.0 - lm.x, lm.y))   # 镜像 x，匹配画面方向
                gesture = classify_gesture(pts)
                with self._lock:
                    self.frame = frame
                    self.hand_pts = pts
                    self.hand_gesture = gesture
            except Exception:
                with self._lock:
                    self.frame = frame

    def read(self):
        """主线程读取最新帧、关键点与手势（加锁拷贝，避免读到半更新数据）。"""
        with self._lock:
            return self.frame, list(self.hand_pts), self.hand_gesture

    def stop(self):
        """释放摄像头、识别器与临时模型文件。"""
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        if self._cap is not None:
            self._cap.release()
        if self._detector is not None:
            self._detector.close()
        if self._model_tmp and os.path.exists(self._model_tmp):
            try:
                os.remove(self._model_tmp)
            except OSError:
                pass


def draw_debug(surf, tracker, rect, font, visible):
    """绘制右上角摄像头 debug 小窗：画面镜像 + 手部骨架叠加。"""
    if not visible:
        return
    pygame.draw.rect(surf, (12, 12, 16), rect, border_radius=10)
    pygame.draw.rect(surf, (150, 219, 255), rect, width=1, border_radius=10)

    if not tracker.available:
        msg = font.render(tracker.status, True, (150, 163, 180))
        surf.blit(msg, msg.get_rect(center=rect.center))
        return

    frame, pts, gesture = tracker.read()
    if frame is None:
        msg = font.render("等待摄像头画面…", True, (150, 163, 180))
        surf.blit(msg, msg.get_rect(center=rect.center))
        return

    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    img = pygame.image.frombuffer(rgb.tobytes(), (frame.shape[1], frame.shape[0]), "RGB")
    img = pygame.transform.flip(img, True, False)
    img = pygame.transform.scale(img, (rect.width - 4, rect.height - 4))
    surf.blit(img, (rect.x + 2, rect.y + 2))

    if pts:
        inner_w, inner_h = rect.width - 4, rect.height - 4

        def to_px(p):
            return (rect.x + 2 + p[0] * inner_w, rect.y + 2 + p[1] * inner_h)

        for a, b in HAND_CONNECTIONS:
            pygame.draw.line(surf, (255, 90, 90), to_px(pts[a]), to_px(pts[b]), 2)
        for p in pts:
            px, py = to_px(p)
            pygame.draw.circle(surf, (255, 220, 90), (int(px), int(py)), 3)

    # 小窗底部：当前手势标签
    label = GESTURE_LABELS.get(gesture, "未识别手势")
    label_img = font.render(label, True, (190, 230, 255))
    surf.blit(label_img, (rect.x + 8, rect.bottom - 24))


def draw_photo_view(surf, photos, selected_idx, progress, font_sub, font_hint):
    """照片树内放大：不弹独立界面、不加遮罩。照片在屏幕中央平滑放大浮起，
    背景圣诞树、雪花、旋转全部照常运行；OK 手势 / 点击画面关闭。"""
    if not photos:
        msg = font_hint.render("暂无照片：请把 jpg / png 放入 assets/photos 目录",
                               True, (150, 175, 205))
        surf.blit(msg, msg.get_rect(center=(WIDTH // 2, HEIGHT // 2)))
        return

    idx = selected_idx if 0 <= selected_idx < len(photos) else 0
    photo = photos[idx]

    ease = 1 - (1 - progress) ** 3                     # 缓动：先快后慢，像"浮出来"
    scale = 0.04 + 0.96 * ease                         # 从小尺寸平滑放大到接近满幅，收回时缩到几乎消失
    max_w, max_h = int(WIDTH * 0.74), int(HEIGHT * 0.74)
    full = _fit_contain(photo["full"], max_w, max_h)
    w, h = full.get_size()
    dw, dh = max(1, int(w * scale)), max(1, int(h * scale))
    img = pygame.transform.smoothscale(full, (dw, dh)) if (dw != w or dh != h) else full

    cx, cy = WIDTH // 2, HEIGHT // 2

    # 冰蓝柔光 + 细描边，融入树背景（不做白色弹窗框）
    glow = pygame.Surface((dw + 28, dh + 28), pygame.SRCALPHA)
    pygame.draw.rect(glow, (150, 219, 255, 36), (0, 0, dw + 28, dh + 28), border_radius=14)
    surf.blit(glow, (cx - (dw + 28) // 2, cy - (dh + 28) // 2))
    pygame.draw.rect(surf, (190, 230, 255), (cx - dw // 2 - 2, cy - dh // 2 - 2, dw + 4, dh + 4),
                     width=1, border_radius=10)
    surf.blit(img, img.get_rect(center=(cx, cy)))

    # 照片名 + 序号，直接叠在照片下缘
    cap = f"{photo['name']}    {idx + 1}/{len(photos)}"
    cap_img = font_sub.render(cap, True, (226, 240, 255))
    surf.blit(cap_img, cap_img.get_rect(center=(cx, cy + dh // 2 + 24)))

    hint = font_hint.render("OK 手势或点击画面关闭", True, (150, 175, 205))
    surf.blit(hint, hint.get_rect(center=(cx, cy + dh // 2 + 48)))


# ==================== 主程序 ====================
def main(shot_path=None):
    pygame.init()
    # 混音器单独初始化，失败不影响画面
    try:
        pygame.mixer.init()
        melody = build_melody_sound()
    except Exception:
        melody = None

    # 真实显示默认全屏：SCALED 按 1280x800 设计分辨率等比铺满屏幕，布局坐标不变形；
    # 离屏自检（传入 shot_path）保持普通窗口尺寸
    _flags = pygame.FULLSCREEN | pygame.SCALED if shot_path is None else 0
    screen = pygame.display.set_mode((WIDTH, HEIGHT), _flags)
    pygame.display.set_caption("动态圣诞树 · Merry Christmas")
    clock = pygame.time.Clock()

    # 字体：英文 Georgia 衬线 + 中文微软雅黑（直接读字体文件，避免 SysFont 枚举崩溃）
    font_title = load_font("C:/Windows/Fonts/georgia.ttf", 40)
    font_sub = load_font("C:/Windows/Fonts/msyh.ttc", 18)
    font_btn = load_font("C:/Windows/Fonts/msyh.ttc", 16)
    font_hint = load_font("C:/Windows/Fonts/msyh.ttc", 13)
    # 右下签名花体：优先 Segoe Script Bold，失败回退 Georgia 斜体
    try:
        font_script = pygame.font.Font("C:/Windows/Fonts/segoescb.ttf", 44)
    except Exception:
        try:
            font_script = pygame.font.Font("C:/Windows/Fonts/FRSCRIPT.TTF", 44)
        except Exception:
            font_script = load_font("C:/Windows/Fonts/georgia.ttf", 44)

    # ---- 场景数据 ----
    photos = load_photos(PHOTO_DIR)   # 目录为空时全部槽位显示白色空白卡片占位
    particles = make_particles(photos)
    flakes = make_flakes()
    stars = make_stars()

    # 预渲染深蓝黑纵向渐变背景（避免每帧逐行填充）
    bg_surface = pygame.Surface((WIDTH, HEIGHT))
    for yy in range(HEIGHT):
        k = yy / HEIGHT
        row = tuple(int(BG_TOP[c] + (BG_BOTTOM[c] - BG_TOP[c]) * k) for c in range(3))
        pygame.draw.line(bg_surface, row, (0, yy), (WIDTH, yy))

    # 背景代码字符层：左右两列伪代码，低透明度灰蓝，纯装饰不参与交互
    code_font = load_font("C:/Windows/Fonts/consola.ttf", 13)
    code_rows_left, code_rows_right = [], []
    for i, line in enumerate(CODE_LINES):
        img = code_font.render(line, True, (96, 132, 168))
        if i % 2 == 0:
            code_rows_left.append((img, 26 + (i // 2) * 26))
        else:
            code_rows_right.append((img, 26 + (i // 2) * 26))

    # 散开态漂浮的三条水平轨道环：半径 / 高度 / 倾角 / 转速 / 颜色
    rings = [
        {"r": 0.95, "y": 0.10, "tilt": 0.35, "speed": 0.10, "color": (160, 214, 255)},
        {"r": 1.18, "y": 0.32, "tilt": -0.28, "speed": -0.07, "color": (220, 238, 255)},
        {"r": 1.38, "y": 0.02, "tilt": 0.12, "speed": 0.05, "color": (160, 214, 255)},
    ]

    # ---- 交互与状态 ----
    rot_y = 0.0                 # 自动旋转角
    drag_offset = 0.0           # 拖动附加角
    vel = 0.0                   # 拖动惯性
    dragging = False
    last_x = 0
    e = 1.0                     # 散开系数：0=树成型，1=完全散开
    target = 1.0 if os.environ.get("CHRISTMAS_DISPERSE") == "1" else 0.0  # 目标系数：0=聚成树，1=散开；环境变量仅自检用
    music_on = False
    melody_channel = None
    frame_count = 0
    debug_visible = True
    auto_rotate = True          # 是否自动旋转视角（食指手势可开关）

    # 照片放大灯箱：打开状态 / 当前选中照片序号 / 入场动画进度(0→1)
    photo_open = os.environ.get("CHRISTMAS_PHOTO_VIEW") == "1"
    selected_idx = 0 if photo_open else -1
    photo_view_t = 0.0
    photo_hitboxes = []         # 上一帧照片槽位的屏幕命中框：(照片序号, sx, sy)
    focus_idx = -1              # 当前正对屏幕中心、比 OK 将选中放大的照片序号

    # 手势稳定判定：滑动窗口多数投票 + 边沿触发（过滤跳变、防反复开关）
    gesture_history = []         # 最近几帧识别到的手势（非 NONE）
    none_streak = 0              # 连续 NONE 帧计数，判断手是否真的离开
    triggered_gesture = None     # 最近一次已触发的手势（边沿触发）
    GESTURE_WINDOW = 12          # 投票窗口帧数
    GESTURE_VOTE = 8             # 同一手势需达到的票数（约 2/3 多数）
    GESTURE_LEAVE = 6            # 连续多少帧 NONE 视为手已离开

    def toggle_music():
        """开关背景音乐；混音器或旋律不可用时不动作。"""
        nonlocal music_on, melody_channel
        if melody is None:
            return
        music_on = not music_on
        if music_on:
            melody_channel = melody.play(loops=-1)
        elif melody_channel is not None:
            melody_channel.stop()

    def apply_gesture(g):
        """把手势映射到对应功能动作。"""
        nonlocal target, drag_offset, vel, auto_rotate
        nonlocal photo_open, selected_idx, photo_view_t, focus_idx
        if g == "FIST":                       # 握拳：合体（聚拢成树）
            target = 0.0
        elif g == "PALM":                     # 张开手掌：圣诞树散开
            target = 1.0
        elif g == "OK":                       # OK：选中正对的照片放大 / 关闭收回
            photo_open = not photo_open
            if photo_open:
                photo_view_t = 0.0
                if photos:
                    # 选中当前正对屏幕中心的那张；无候选则回退第一张
                    selected_idx = focus_idx if focus_idx >= 0 else 0
            # 关闭时不清零 progress，让其平滑递减收回
        elif g == "POINT_UP":                 # 食指：自动旋转开关
            auto_rotate = not auto_rotate
        elif g == "VICTORY":                  # V 字：视角回正
            drag_offset = 0.0
            vel = 0.0

    # 摄像头手部追踪（后台线程；不可用时自动降级，不影响主画面）
    tracker = CameraTracker(MODEL_PATH)
    tracker.start()

    cx, cy = WIDTH / 2, HEIGHT * 0.64
    scale_base = min(WIDTH * 0.32, HEIGHT * 0.38)

    # 主按钮矩形（右下）
    btn_rect = pygame.Rect(WIDTH - 220, HEIGHT - 64, 190, 44)

    reduced = False             # 系统减弱动效（本环境默认 False）

    running = True
    while running:
        dt = clock.tick(FPS) / 1000.0
        t = pygame.time.get_ticks() / 1000.0

        # ---------- 事件 ----------
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_SPACE:
                    target = 1.0 if target == 0.0 else 0.0

            elif event.type == pygame.MOUSEBUTTONDOWN:
                if photo_open:
                    # 灯箱打开：点击任意处关闭（progress 自然递减平滑收回）
                    photo_open = False
                elif DEBUG_BTN_RECT.collidepoint(event.pos):
                    # 摄像头 debug 窗显隐
                    debug_visible = not debug_visible
                elif btn_rect.collidepoint(event.pos):
                    # 点中按钮：切换散开 / 重组
                    target = 1.0 if target == 0.0 else 0.0
                else:
                    # 点选树上照片槽位：命中最近的一张；未命中则进入拖动旋转
                    picked = None
                    best = 46.0
                    for pi, hx, hy in photo_hitboxes:
                        d = math.hypot(event.pos[0] - hx, event.pos[1] - hy)
                        if d < best:
                            best, picked = d, pi
                    if picked is not None:
                        selected_idx = picked
                    else:
                        dragging = True
                        last_x = event.pos[0]

            elif event.type == pygame.MOUSEBUTTONUP:
                dragging = False

            elif event.type == pygame.MOUSEMOTION and dragging:
                dx = event.pos[0] - last_x
                last_x = event.pos[0]
                drag_offset += dx * 0.006
                vel = dx * 0.006

        # ---------- 手势稳定判定：滑动窗口多数投票 + 边沿触发 ----------
        _, _, gesture = tracker.read()
        if gesture == "NONE":
            none_streak += 1
            if none_streak >= GESTURE_LEAVE:
                # 手确实离开：允许该手势下次再次触发
                triggered_gesture = None
                gesture_history = []
        else:
            none_streak = 0
            gesture_history.append(gesture)
            if len(gesture_history) > GESTURE_WINDOW:
                gesture_history.pop(0)
            if len(gesture_history) >= GESTURE_WINDOW:
                # 窗口内多数票胜出，且与上次触发不同，才算一次稳定的新手势
                counts = {}
                for g in gesture_history:
                    counts[g] = counts.get(g, 0) + 1
                top = max(counts, key=counts.get)
                if counts[top] >= GESTURE_VOTE and top != triggered_gesture:
                    if not shot_path:      # 离屏自检模式不响应手势，避免摄像头残留画面误触发
                        apply_gesture(top)
                    triggered_gesture = top
                    gesture_history = []

        # ---------- 状态更新 ----------
        if photo_open:
            photo_view_t = min(1.0, photo_view_t + dt * 2.2)   # 入场：平滑放大浮起
        else:
            photo_view_t = max(0.0, photo_view_t - dt * 3.0)   # 关闭：平滑缩小收回
        if not reduced:
            if auto_rotate:
                rot_y += dt * 0.22
            if not dragging:
                drag_offset += vel
                vel *= 0.92
            e += (target - e) * min(1.0, dt * 2.4)   # 聚集 / 散开缓动
        else:
            e = target

        angle = rot_y + drag_offset

        # ---------- 绘制 ----------
        screen.blit(bg_surface, (0, 0))

        # 背景代码字符层（左右两列，半透明，纯装饰）
        code_layer = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        for img, yy in code_rows_left:
            code_layer.blit(img, (26, yy))
        for img, yy in code_rows_right:
            code_layer.blit(img, (WIDTH - img.get_width() - 26, yy))
        code_layer.set_alpha(70)
        screen.blit(code_layer, (0, 0))

        # 远景星尘：明暗闪烁（冰蓝白）
        for s in stars:
            a = max(0.05, 0.3 + 0.3 * math.sin(t * 1.5 + s["phase"]))
            col = tuple(int(c * a) for c in (190, 220, 250))
            pygame.draw.circle(screen, col, (int(s["x"]), int(s["y"])), int(s["r"]))

        # 雪花：下落 + 横向摆动，触底回顶部
        for f in flakes:
            if not reduced:
                f["y"] += f["v"] * dt * 30
                f["sway"] += dt * 1.5
                f["x"] += math.sin(f["sway"]) * f["sway_amp"] * dt * 20
                if f["y"] > HEIGHT + 4:
                    f["y"] = -4
                    f["x"] = random.random() * WIDTH
                if f["x"] < -4:
                    f["x"] = WIDTH + 4
                elif f["x"] > WIDTH + 4:
                    f["x"] = -4
            col = tuple(int(c * f["alpha"]) for c in (220, 236, 255))
            pygame.draw.circle(screen, col, (int(f["x"]), int(f["y"])), int(f["r"]))

        # 散开态：三条水平环绕轨道环漂浮
        if e > 0.03:
            for ring in rings:
                rot = t * ring["speed"]
                pts = []
                SEG = 72
                for i in range(SEG + 1):
                    a = i / SEG * math.tau + rot
                    x = ring["r"] * math.cos(a)
                    z = ring["r"] * math.sin(a)
                    # 绕 X 轴倾斜
                    y2 = -z * math.sin(ring["tilt"])
                    z2 = z * math.cos(ring["tilt"])
                    q = project(x, ring["y"] + y2, z2, angle, cx, cy, scale_base)
                    pts.append((q[0], q[1]))
                alpha = int(e * 110)
                col = (*ring["color"], alpha)
                ring_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
                pygame.draw.lines(ring_surf, col, True, pts, 1)
                screen.blit(ring_surf, (0, 0))

        # 粒子：计算当前位置 → 按深度排序（画家算法，远的先画）
        view = []
        for p in particles:
            oa = p["orbit"]["angle0"] + t * p["orbit"]["speed"]
            ox = p["orbit"]["r"] * math.cos(oa)
            oz = p["orbit"]["r"] * math.sin(oa)
            oy = p["orbit"]["y"] + math.sin(t * 0.8 + p["orbit"]["wobble"]) * 0.08
            px = p["home"][0] + (ox - p["home"][0]) * e
            py = p["home"][1] + (oy - p["home"][1]) * e
            pz = p["home"][2] + (oz - p["home"][2]) * e
            q = project(px, py, pz, angle, cx, cy, scale_base)
            view.append((p, q))
        view.sort(key=lambda item: item[1][3], reverse=True)
        photo_hitboxes = []
        best_focus = None          # 当前离屏幕中心最近的照片槽位 (距离, 序号, sx, sy, box)

        for p, q in view:
            sx, sy, k, z1 = q
            depth = max(0.0, min(1.0, (z1 + 0.6) / 1.2))
            bright = 0.55 + 0.45 * (1 - depth)

            if p["kind"] == "paper":
                if p["photo"] is not None:
                    # 照片槽位：白相框 + 正方形缩略图，随纵深缩放
                    box = max(3, int(p["size"] * k * scale_base * 1.5))
                    thumb = pygame.transform.smoothscale(p["photo"], (box, box))
                    pygame.draw.rect(
                        screen, (238, 244, 250),
                        (int(sx - box / 2 - 1), int(sy - box / 2 - 1), box + 2, box + 2),
                        border_radius=2)
                    screen.blit(thumb, thumb.get_rect(center=(int(sx), int(sy))))
                    photo_hitboxes.append((p["photo_idx"], sx, sy))
                    d = math.hypot(sx - cx, sy - cy)
                    if best_focus is None or d < best_focus[0]:
                        best_focus = (d, p["photo_idx"], sx, sy, box)
                else:
                    # 空槽位：白色空白卡片（可放照片的相框占位），不再画彩色碎片
                    box = max(3, int(p["size"] * k * scale_base * 1.5))
                    pygame.draw.rect(
                        screen, (238, 244, 250),
                        (int(sx - box / 2 - 1), int(sy - box / 2 - 1), box + 2, box + 2),
                        border_radius=2)
                    pygame.draw.rect(
                        screen, (196, 208, 220),
                        (int(sx - box / 2), int(sy - box / 2), box, box),
                        border_radius=1)
            else:
                r = p["size"] * k * scale_base
                # 外圈淡光（同色压暗，模拟光晕）
                glow_col = tuple(int(c * 0.22) for c in p["color"])
                pygame.draw.circle(screen, glow_col, (int(sx), int(sy)), int(r * 1.5))
                col = tuple(int(c * bright) for c in p["color"])
                pygame.draw.circle(screen, col, (int(sx), int(sy)), max(1, int(r)))
                # 高光点
                hl = (255, 255, 255)
                pygame.draw.circle(screen, hl,
                                   (int(sx - r * 0.3), int(sy - r * 0.3)),
                                   max(1, int(r * 0.28)))

        # 记录正对屏幕中心的候选照片；未打开灯箱时给它一圈呼吸发光高亮，提示"OK 将选中这张"
        focus_idx = best_focus[1] if best_focus else -1
        if best_focus and not photo_open:
            _, fpi, fx, fy, fbox = best_focus
            pulse = 0.6 + 0.4 * math.sin(t * 5.0)
            outer = max(fbox + 18, 32)
            glow = pygame.Surface((outer, outer), pygame.SRCALPHA)
            pygame.draw.rect(glow, (120, 214, 255, int(38 + 55 * pulse)),
                             (0, 0, outer, outer), border_radius=7)
            screen.blit(glow, (int(fx - outer / 2), int(fy - outer / 2)))
            pygame.draw.rect(screen, (160, 228, 255),
                             (int(fx - outer / 2), int(fy - outer / 2), outer, outer),
                             width=2, border_radius=7)

        # 螺旋发光灯带：画在粒子层之上，浮在树冠外层盘旋（实心光带 + 点状虚线）
        spiral_alpha = max(0.0, 1.0 - e)
        if spiral_alpha > 0.03:
            SEG = 120
            turns = 3.0
            band_pts, dot_pts = [], []
            for i in range(SEG + 1):
                u = i / SEG
                y = u * TREE_H
                ang = u * turns * math.tau + t * 0.15
                r = TREE_R * (1 - u * 0.82) * 1.08
                q = project(r * math.cos(ang), y, r * math.sin(ang),
                             angle, cx, cy, scale_base)
                band_pts.append((q[0], q[1]))
                if i % 3 == 0:
                    dot_pts.append((q[0], q[1], q[2]))
            spiral_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            glow_a = int(spiral_alpha * 70)
            pygame.draw.lines(spiral_surf, (*SPIRAL_COLOR, glow_a), False, band_pts, 6)
            line_a = int(spiral_alpha * 210)
            pygame.draw.lines(spiral_surf, (*SPIRAL_COLOR, line_a), False, band_pts, 2)
            for dx, dy, dk in dot_pts:
                pygame.draw.circle(spiral_surf, (*SPIRAL_DOT_COLOR, line_a),
                                   (int(dx), int(dy)), max(1, int(2.2 * dk)))
            screen.blit(spiral_surf, (0, 0))

        # 树顶星芒：白蓝核心 + 放射光线 + 水平光束，散开时略微变暗
        star_q = project(0, TREE_H + 0.08, 0, angle, cx, cy, scale_base)
        star_alpha = max(0.3, 1 - e * 0.5)
        draw_starburst(
            screen, star_q[0], star_q[1],
            16 * star_alpha,
            (240, 248, 255), (150, 219, 255), t
        )

        # ---------- 文字层 ----------
        title_img = font_title.render("Merry Christmas", True, (226, 240, 255))
        screen.blit(title_img, (max(20, WIDTH * 0.05), max(22, HEIGHT * 0.06)))
        sub_img = font_sub.render("所有看到的人天天开心", True, (150, 175, 205))
        screen.blit(sub_img, (max(22, WIDTH * 0.05), max(72, HEIGHT * 0.06) + 50))

        # 右下花体签名（对照新录屏）
        script_img = font_script.render("Merry Christmas", True, (238, 246, 255))
        screen.blit(script_img, script_img.get_rect(
            right=WIDTH - 28, bottom=HEIGHT - 96))
        sign_sub = font_hint.render("圣诞快乐", True, (150, 175, 205))
        screen.blit(sign_sub, sign_sub.get_rect(
            right=WIDTH - 30, bottom=HEIGHT - 66))

        # 树底两侧小雪花装饰
        draw_snowflake(screen, cx - TREE_R * scale_base * 0.86,
                       cy + TREE_H * scale_base * 0.18, 13, (180, 224, 250), 150)
        draw_snowflake(screen, cx + TREE_R * scale_base * 0.86,
                       cy + TREE_H * scale_base * 0.18, 13, (180, 224, 250), 150)

        hint_img = font_hint.render("按住拖动 · 旋转视角    空格：散开 / 合体",
                                    True, (150, 175, 205))
        screen.blit(hint_img, (max(20, WIDTH * 0.05), HEIGHT - 34))

        # 手势图例（与右上角 debug 窗内标签一致）
        g1 = font_hint.render("手势：握拳=合体   张开=散开   OK=放大照片",
                              True, (150, 175, 205))
        g2 = font_hint.render("食指=旋转开关   V=视角回正",
                              True, (150, 175, 205))
        screen.blit(g1, (max(20, WIDTH * 0.05), HEIGHT - 66))
        screen.blit(g2, (max(20, WIDTH * 0.05), HEIGHT - 50))

        # 主按钮：深底 + 冰蓝描边 + 冰蓝字
        btn_text = "ASSEMBLE TREE" if target == 1.0 else "DISPERSE"
        pygame.draw.rect(screen, (10, 18, 30), btn_rect, border_radius=10)
        pygame.draw.rect(screen, (150, 219, 255), btn_rect, width=1, border_radius=10)
        btn_img = font_btn.render(btn_text, True, (190, 230, 255))
        screen.blit(btn_img, btn_img.get_rect(center=btn_rect.center))

        # debug 窗显隐按钮：冰蓝底 + 深蓝字
        debug_btn_text = "SHOW DEBUG" if not debug_visible else "HIDE DEBUG"
        pygame.draw.rect(screen, (150, 219, 255), DEBUG_BTN_RECT, border_radius=10)
        debug_btn_img = font_btn.render(debug_btn_text, True, (10, 24, 38))
        screen.blit(debug_btn_img, debug_btn_img.get_rect(center=DEBUG_BTN_RECT.center))

        # 右上角摄像头手部追踪小窗
        draw_debug(screen, tracker, DEBUG_RECT, font_hint, debug_visible)

        # 照片放大灯箱（盖在最上层）；关闭时 progress 递减过程中继续绘制以平滑收回
        if photo_view_t > 0.0:
            draw_photo_view(screen, photos, selected_idx, photo_view_t,
                            font_sub, font_hint)

        pygame.display.flip()

        # 自检模式：跑约 2 秒（聚拢成型）后存图退出（命令行传入图片路径时启用）
        if shot_path:
            frame_count += 1
            if frame_count >= 120:
                pygame.image.save(screen, shot_path)
                break

    tracker.stop()
    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    shot = sys.argv[1] if len(sys.argv) > 1 else None
    main(shot)
