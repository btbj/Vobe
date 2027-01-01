# -*- coding: utf-8 -*-
"""VOBE 统一图标层：基于成熟开源图标库 Lucide（lucide-static，ISC License）。

同一份 Lucide SVG 数据同时服务两端：
- 电脑端 Tkinter：``render_pillow`` 用 Pillow 把 SVG 几何栅格化为单色 RGBA 位图（4x 超采样抗锯齿）。
- 手机端 H5：``tools/export_icons_svg.py`` 生成同文档内联 SVG sprite，使用 currentColor 随主题着色。

对外 API：
    names() -> list[str]
    resolve(key) -> str            历史语义 key / 别名 -> Lucide 图标名
    render_pillow(key, size, color) -> PIL.Image (RGBA)
    icon_svg(key) -> str           原始 SVG 字符串（含 stroke="currentColor"）
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from typing import Iterable

from PIL import Image, ImageDraw

from .icons_data import ICON_SVG, LUCIDE_VERSION

VIEW = 24.0
DEFAULT_STROKE = 2.0
SUPERSAMPLE = 4

# 历史语义 key（旧 DSL 名称）-> Lucide 图标名，保证旧调用不破
ALIASES: dict[str, str] = {
    "gear": "settings",
    "box": "package",
    "key": "key-round",
    "broadcast": "radar",
    "certificate": "file-badge",
    "speaker": "volume-2",
    "slider": "sliders-horizontal",
    "shield": "shield-check",
    "mouse": "mouse-pointer-2",
    "lock": "lock",
    "link": "link",
    "plug": "plug",
    "compass": "compass",
    "mic": "mic",
    "save": "save",
    "headphones": "headphones",
    "keyboard": "keyboard",
    "puzzle": "puzzle",
}


def names() -> list[str]:
    return sorted(ICON_SVG.keys())


def resolve(key: str) -> str:
    """把别名解析为 Lucide 图标名；未知 key 回退 settings。"""
    k = ALIASES.get(key, key)
    return k if k in ICON_SVG else "settings"


def icon_svg(key: str) -> str:
    return ICON_SVG[resolve(key)]


# --------------------------------------------------------------------------
# SVG 几何解析
# --------------------------------------------------------------------------

_NUM = re.compile(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_CMD = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]")
_TAG = re.compile(r"<(circle|ellipse|line|polyline|polygon|rect|path)\b([^>]*?)/?>", re.S)
_ATTR = re.compile(r'([a-zA-Z][a-zA-Z0-9-]*)="([^"]*)"')


def _attr_map(attrs: str) -> dict[str, str]:
    return {k: v for k, v in _ATTR.findall(attrs)}


def _floats(text: str) -> list[float]:
    return [float(x) for x in _NUM.findall(text)]


def _arc_points(x1: float, y1: float, rx: float, ry: float, phi_deg: float,
                large_arc: int, sweep: int, x2: float, y2: float) -> list[list[float]]:
    """SVG 端点式圆弧 -> 折线采样点（不含起点）。"""
    if rx == 0 or ry == 0:
        return [[x2, y2]]
    rx, ry = abs(rx), abs(ry)
    phi = math.radians(phi_deg)
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2.0, (y1 - y2) / 2.0
    x1p = cos_p * dx + sin_p * dy
    y1p = -sin_p * dx + cos_p * dy
    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1:
        s = math.sqrt(lam)
        rx *= s
        ry *= s
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large_arc == sweep:
        coef = -coef
    cxp = coef * (rx * y1p / ry)
    cyp = coef * -(ry * x1p / rx)
    cx = cos_p * cxp - sin_p * cyp + (x1 + x2) / 2.0
    cy = sin_p * cxp + cos_p * cyp + (y1 + y2) / 2.0

    def angle(ux: float, uy: float, vx: float, vy: float) -> float:
        dot = ux * vx + uy * vy
        mag = math.hypot(ux, uy) * math.hypot(vx, vy)
        a = math.acos(max(-1.0, min(1.0, dot / mag))) if mag else 0.0
        return -a if ux * vy - uy * vx < 0 else a

    theta1 = angle(1.0, 0.0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dtheta = angle((x1p - cxp) / rx, (y1p - cyp) / ry,
                   (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if sweep == 0 and dtheta > 0:
        dtheta -= 2 * math.pi
    elif sweep == 1 and dtheta < 0:
        dtheta += 2 * math.pi
    steps = max(4, int(abs(dtheta) / (math.pi / 12)) + 1)
    pts: list[list[float]] = []
    for i in range(1, steps + 1):
        t = theta1 + dtheta * i / steps
        ct, st = math.cos(t), math.sin(t)
        px = cos_p * rx * ct - sin_p * ry * st + cx
        py = sin_p * rx * ct + cos_p * ry * st + cy
        pts.append([px, py])
    return pts


def _parse_path(d: str) -> list[list[list[float]]]:
    """解析 SVG path d，返回若干折线（每个 subpath 一条点序列）。"""
    tokens = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d)
    subpaths: list[list[list[float]]] = []
    cur: list[list[float]] = []
    cx = cy = 0.0
    sx = sy = 0.0
    last_ctrl: tuple[float, float] | None = None
    last_cmd = ""
    i = 0
    cmd = ""

    def num() -> float:
        nonlocal i
        v = float(tokens[i])
        i += 1
        return v

    while i < len(tokens):
        tok = tokens[i]
        if _CMD.fullmatch(tok):
            cmd = tok
            i += 1
        elif cmd in ("M", "m"):
            cmd = "L" if cmd == "M" else "l"
        if cmd in ("M", "m"):
            x, y = num(), num()
            if cmd == "m":
                x, y = cx + x, cy + y
            if cur:
                subpaths.append(cur)
            cur = [[x, y]]
            cx = sx = x
            cy = sy = y
            last_ctrl = None
        elif cmd in ("L", "l"):
            x, y = num(), num()
            if cmd == "l":
                x, y = cx + x, cy + y
            cur.append([x, y])
            cx, cy = x, y
            last_ctrl = None
        elif cmd in ("H", "h"):
            x = num()
            x = cx + x if cmd == "h" else x
            cur.append([x, cy])
            cx = x
            last_ctrl = None
        elif cmd in ("V", "v"):
            y = num()
            y = cy + y if cmd == "v" else y
            cur.append([cx, y])
            cy = y
            last_ctrl = None
        elif cmd in ("C", "c"):
            x1, y1, x2, y2, x, y = (num() for _ in range(6))
            if cmd == "c":
                x1, y1, x2, y2, x, y = cx + x1, cy + y1, cx + x2, cy + y2, cx + x, cy + y
            p0 = (cx, cy)
            steps = 14
            for s in range(1, steps + 1):
                t = s / steps
                mt = 1 - t
                px = mt ** 3 * p0[0] + 3 * mt * mt * t * x1 + 3 * mt * t * t * x2 + t ** 3 * x
                py = mt ** 3 * p0[1] + 3 * mt * mt * t * y1 + 3 * mt * t * t * y2 + t ** 3 * y
                cur.append([px, py])
            cx, cy = x, y
            last_ctrl = (x2, y2)
        elif cmd in ("S", "s"):
            x2, y2, x, y = (num() for _ in range(4))
            if cmd == "s":
                x2, y2, x, y = cx + x2, cy + y2, cx + x, cy + y
            if last_ctrl is not None and last_cmd in ("C", "c", "S", "s"):
                x1, y1 = 2 * cx - last_ctrl[0], 2 * cy - last_ctrl[1]
            else:
                x1, y1 = cx, cy
            p0 = (cx, cy)
            steps = 14
            for s in range(1, steps + 1):
                t = s / steps
                mt = 1 - t
                px = mt ** 3 * p0[0] + 3 * mt * mt * t * x1 + 3 * mt * t * t * x2 + t ** 3 * x
                py = mt ** 3 * p0[1] + 3 * mt * mt * t * y1 + 3 * mt * t * t * y2 + t ** 3 * y
                cur.append([px, py])
            cx, cy = x, y
            last_ctrl = (x2, y2)
        elif cmd in ("Q", "q"):
            x1, y1, x, y = (num() for _ in range(4))
            if cmd == "q":
                x1, y1, x, y = cx + x1, cy + y1, cx + x, cy + y
            p0 = (cx, cy)
            steps = 12
            for s in range(1, steps + 1):
                t = s / steps
                mt = 1 - t
                px = mt * mt * p0[0] + 2 * mt * t * x1 + t * t * x
                py = mt * mt * p0[1] + 2 * mt * t * y1 + t * t * y
                cur.append([px, py])
            cx, cy = x, y
            last_ctrl = (x1, y1)
        elif cmd in ("T", "t"):
            x, y = num(), num()
            if cmd == "t":
                x, y = cx + x, cy + y
            if last_ctrl is not None and last_cmd in ("Q", "q", "T", "t"):
                x1, y1 = 2 * cx - last_ctrl[0], 2 * cy - last_ctrl[1]
            else:
                x1, y1 = cx, cy
            p0 = (cx, cy)
            steps = 12
            for s in range(1, steps + 1):
                t = s / steps
                mt = 1 - t
                px = mt * mt * p0[0] + 2 * mt * t * x1 + t * t * x
                py = mt * mt * p0[1] + 2 * mt * t * y1 + t * t * y
                cur.append([px, py])
            cx, cy = x, y
            last_ctrl = (x1, y1)
        elif cmd in ("A", "a"):
            rx, ry, rot, large, sweep, x, y = (num() for _ in range(7))
            if cmd == "a":
                x, y = cx + x, cy + y
            pts = _arc_points(cx, cy, rx, ry, rot, int(large), int(sweep), x, y)
            cur.extend(pts)
            cx, cy = x, y
            last_ctrl = None
        elif cmd in ("Z", "z"):
            if cur:
                cur.append([sx, sy])
                subpaths.append(cur)
                cur = []
            cx, cy = sx, sy
            last_ctrl = None
        else:
            # 未知命令：跳过当前 token 防死循环
            i += 1
        last_cmd = cmd
    if cur:
        subpaths.append(cur)
    return [sp for sp in subpaths if len(sp) >= 2]


def _parse_svg(svg: str) -> list[list[list[float]]]:
    """把 Lucide SVG 转为折线列表（坐标空间 24×24）。"""
    polys: list[list[list[float]]] = []
    for tag, attrs in _TAG.findall(svg):
        a = _attr_map(attrs)
        if tag == "path":
            polys.extend(_parse_path(a.get("d", "")))
        elif tag == "line":
            polys.append([[float(a["x1"]), float(a["y1"])],
                          [float(a["x2"]), float(a["y2"])]])
        elif tag in ("polyline", "polygon"):
            nums = _floats(a.get("points", ""))
            pts = [[nums[k], nums[k + 1]] for k in range(0, len(nums) - 1, 2)]
            if tag == "polygon" and pts:
                pts.append(list(pts[0]))
            if len(pts) >= 2:
                polys.append(pts)
        elif tag == "circle":
            cx, cy, r = float(a.get("cx", 0)), float(a.get("cy", 0)), float(a.get("r", 0))
            polys.append(_ellipse_pts(cx, cy, r, r))
        elif tag == "ellipse":
            cx, cy = float(a.get("cx", 0)), float(a.get("cy", 0))
            polys.append(_ellipse_pts(cx, cy, float(a.get("rx", 0)), float(a.get("ry", 0))))
        elif tag == "rect":
            x, y = float(a.get("x", 0)), float(a.get("y", 0))
            w, h = float(a.get("width", 0)), float(a.get("height", 0))
            rx = float(a.get("rx", a.get("ry", 0)) or 0)
            ry = float(a.get("ry", a.get("rx", 0)) or 0)
            polys.append(_rect_pts(x, y, w, h, rx, ry))
    return polys


def _ellipse_pts(cx: float, cy: float, rx: float, ry: float) -> list[list[float]]:
    steps = 40
    return [[cx + rx * math.cos(2 * math.pi * k / steps),
             cy + ry * math.sin(2 * math.pi * k / steps)] for k in range(steps + 1)]


def _rect_pts(x: float, y: float, w: float, h: float, rx: float, ry: float) -> list[list[float]]:
    rx = min(rx, w / 2)
    ry = min(ry, h / 2)
    if rx <= 0 or ry <= 0:
        return [[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]]
    pts: list[list[float]] = []
    corners = [
        (x + w - rx, y + ry, -90, 0),      # 右上
        (x + w - rx, y + h - ry, 0, 90),   # 右下
        (x + rx, y + h - ry, 90, 180),     # 左下
        (x + rx, y + ry, 180, 270),        # 左上
    ]
    for ccx, ccy, a0, a1 in corners:
        for k in range(7):
            ang = math.radians(a0 + (a1 - a0) * k / 6)
            pts.append([ccx + rx * math.cos(ang), ccy + ry * math.sin(ang)])
    pts.append(list(pts[0]))
    return pts


@lru_cache(maxsize=64)
def _polylines(key: str) -> tuple[tuple[tuple[float, float], ...], ...]:
    return tuple(tuple((p[0], p[1]) for p in poly) for poly in _parse_svg(icon_svg(key)))


@lru_cache(maxsize=1024)
def _render_cached(key: str, size: int, color: str, stroke: float) -> Image.Image:
    canvas = size * SUPERSAMPLE
    scale = canvas / VIEW
    img = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    width = max(1, int(round(stroke * scale)))
    r = width / 2.0
    for poly in _polylines(key):
        pts = [(x * scale, y * scale) for x, y in poly]
        draw.line(pts, fill=color, width=width, joint="curve")
        for px, py in pts:
            draw.ellipse([px - r, py - r, px + r, py + r], fill=color)
    return img.resize((size, size), Image.LANCZOS)


def render_pillow(key: str, size: int = 16, color: str = "#9CA3AF",
                  stroke: float = DEFAULT_STROKE) -> Image.Image:
    """把 Lucide 图标栅格化为 RGBA 位图（结果带缓存，勿就地修改）。"""
    return _render_cached(resolve(key), int(size), str(color), float(stroke))


def _iter_names() -> Iterable[str]:
    return names()
