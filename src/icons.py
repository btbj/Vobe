# -*- coding: utf-8 -*-
"""VOBE 统一扁平图标集（单一样式、单一数据源）。

设计规范：
- 画布 24×24，线性描边扁平轮廓风格（stroke-based outline），无填充。
- 同一套矢量原语同时供两端使用：
  - 电脑端 Tkinter：``render_pillow`` 用 Pillow 渲染为 RGBA 位图。
  - 手机端 H5：``tools/export_icons_svg.py`` 从本模块导出 SVG sprite。
- 颜色由调用方传入（``currentColor`` 等价物），图标本身不绑定配色。

原语坐标空间均为 24×24：
- ``circle``: {"s":"circle","cx":12,"cy":12,"r":4}
- ``rect``:   {"s":"rect","x":4,"y":5,"w":16,"h":14,"r":2}
- ``line``:   {"s":"line","x1":..,"y1":..,"x2":..,"y2":..}
- ``poly``:   {"s":"poly","pts":[[x,y],...], "close":false}
- ``dot``:    {"s":"dot","cx":12,"cy":12,"r":1.5}  实心点
"""
from __future__ import annotations

import math
from typing import Any

from PIL import Image, ImageDraw

VIEW = 24
STROKE = 1.8


def _arc(cx: float, cy: float, r: float, a0: float, a1: float,
         steps: int = 12) -> list[list[float]]:
    """把圆弧采样为折线点（角度制，0°=3 点钟，顺时针为正，y 轴向下）。"""
    pts: list[list[float]] = []
    for i in range(steps + 1):
        a = math.radians(a0 + (a1 - a0) * i / steps)
        pts.append([round(cx + r * math.cos(a), 2),
                    round(cy + r * math.sin(a), 2)])
    return pts


def _gear_spokes(cx: float = 12, cy: float = 12, r0: float = 7.6, r1: float = 10.4,
                 count: int = 8) -> list[dict[str, Any]]:
    return [{"s": "line",
             "x1": round(cx + r0 * math.cos(math.radians(360 * i / count)), 2),
             "y1": round(cy + r0 * math.sin(math.radians(360 * i / count)), 2),
             "x2": round(cx + r1 * math.cos(math.radians(360 * i / count)), 2),
             "y2": round(cy + r1 * math.sin(math.radians(360 * i / count)), 2)}
            for i in range(count)]


ICONS: dict[str, list[dict[str, Any]]] = {
    # 服务启动 / 设置
    "gear": [
        {"s": "circle", "cx": 12, "cy": 12, "r": 3.2},
        *_gear_spokes(),
    ],
    # 单实例锁 / TLS 绑定
    "lock": [
        {"s": "poly", "pts": _arc(12, 11.5, 4.4, 180, 360)},
        {"s": "line", "x1": 7.6, "y1": 11.5, "x2": 7.6, "y2": 13},
        {"s": "line", "x1": 16.4, "y1": 11.5, "x2": 16.4, "y2": 13},
        {"s": "rect", "x": 5, "y": 11.5, "w": 14, "h": 9, "r": 2},
        {"s": "dot", "cx": 12, "cy": 15, "r": 1.2},
    ],
    # 运行形态
    "box": [
        {"s": "rect", "x": 6, "y": 6, "w": 12, "h": 12, "r": 1.5},
        {"s": "line", "x1": 6, "y1": 10, "x2": 18, "y2": 10},
        {"s": "line", "x1": 12, "y1": 6, "x2": 12, "y2": 18},
    ],
    # 端口监听
    "plug": [
        {"s": "rect", "x": 9, "y": 4, "w": 6, "h": 8, "r": 1.5},
        {"s": "line", "x1": 10.5, "y1": 4, "x2": 10.5, "y2": 2},
        {"s": "line", "x1": 13.5, "y1": 4, "x2": 13.5, "y2": 2},
        {"s": "line", "x1": 12, "y1": 12, "x2": 12, "y2": 16},
        {"s": "poly", "pts": [[12, 16], [9, 19], [9, 21]]},
    ],
    # WebSocket 连接（互锁双环）
    "link": [
        {"s": "circle", "cx": 9, "cy": 12, "r": 4.2},
        {"s": "circle", "cx": 15, "cy": 12, "r": 4.2},
    ],
    # 配对码
    "key": [
        {"s": "circle", "cx": 9, "cy": 12, "r": 4},
        {"s": "line", "x1": 12, "y1": 12, "x2": 19, "y2": 12},
        {"s": "line", "x1": 16, "y1": 12, "x2": 16, "y2": 15},
        {"s": "line", "x1": 18, "y1": 12, "x2": 18, "y2": 14},
    ],
    # UDP 发现
    "broadcast": [
        {"s": "dot", "cx": 12, "cy": 12, "r": 1.4},
        {"s": "poly", "pts": _arc(12, 12, 5.5, -55, 55)},
        {"s": "poly", "pts": _arc(12, 12, 5.5, 125, 235)},
        {"s": "poly", "pts": _arc(12, 12, 9, -55, 55)},
        {"s": "poly", "pts": _arc(12, 12, 9, 125, 235)},
    ],
    # 自签证书
    "certificate": [
        {"s": "rect", "x": 6, "y": 5, "w": 12, "h": 14, "r": 2},
        {"s": "line", "x1": 9, "y1": 9, "x2": 15, "y2": 9},
        {"s": "line", "x1": 9, "y1": 12, "x2": 13, "y2": 12},
        {"s": "circle", "cx": 12, "cy": 15.5, "r": 2.2},
    ],
    # 协议一致
    "compass": [
        {"s": "circle", "cx": 12, "cy": 12, "r": 8},
        {"s": "poly", "pts": [[12, 8], [14, 12], [12, 16], [10, 12]], "close": True},
    ],
    # 音频上行 / 网页麦克风按钮
    "mic": [
        {"s": "rect", "x": 9, "y": 3, "w": 6, "h": 11, "r": 3},
        {"s": "poly", "pts": _arc(12, 12.5, 5, 0, 180)},
        {"s": "line", "x1": 12, "y1": 17.5, "x2": 12, "y2": 20},
        {"s": "line", "x1": 9, "y1": 20, "x2": 15, "y2": 20},
    ],
    # 实时输出
    "speaker": [
        {"s": "poly", "pts": [[4, 9], [8, 9], [13, 4], [13, 20], [8, 15], [4, 15]], "close": True},
        {"s": "poly", "pts": _arc(16, 12, 3, -50, 50)},
        {"s": "poly", "pts": _arc(18.5, 12, 5.2, -50, 50)},
    ],
    # 录音落盘
    "save": [
        {"s": "rect", "x": 4, "y": 4, "w": 16, "h": 16, "r": 2},
        {"s": "rect", "x": 8, "y": 4, "w": 8, "h": 5},
        {"s": "rect", "x": 8, "y": 12, "w": 8, "h": 7},
    ],
    # 麦克风切换 / 音频 CLI
    "slider": [
        {"s": "line", "x1": 4, "y1": 8, "x2": 20, "y2": 8},
        {"s": "circle", "cx": 9, "cy": 8, "r": 2},
        {"s": "line", "x1": 4, "y1": 12, "x2": 20, "y2": 12},
        {"s": "circle", "cx": 15, "cy": 12, "r": 2},
        {"s": "line", "x1": 4, "y1": 16, "x2": 20, "y2": 16},
        {"s": "circle", "cx": 7, "cy": 16, "r": 2},
    ],
    # 平台权限
    "shield": [
        {"s": "poly", "pts": [[12, 3], [20, 6], [20, 12], [12, 21], [4, 12], [4, 6]], "close": True},
        {"s": "poly", "pts": [[8.5, 12], [11, 14.5], [15.5, 9.5]]},
    ],
    # 本地驱动
    "headphones": [
        {"s": "poly", "pts": _arc(12, 13, 8, 180, 360)},
        {"s": "line", "x1": 4, "y1": 13, "x2": 4, "y2": 15},
        {"s": "line", "x1": 20, "y1": 13, "x2": 20, "y2": 15},
        {"s": "rect", "x": 3, "y": 13, "w": 4, "h": 6, "r": 1.5},
        {"s": "rect", "x": 17, "y": 13, "w": 4, "h": 6, "r": 1.5},
    ],
    # 最近指令
    "keyboard": [
        {"s": "rect", "x": 3, "y": 7, "w": 18, "h": 10, "r": 2},
        {"s": "line", "x1": 7, "y1": 14, "x2": 17, "y2": 14},
        {"s": "dot", "cx": 6.5, "cy": 10.5, "r": 0.7},
        {"s": "dot", "cx": 10, "cy": 10.5, "r": 0.7},
        {"s": "dot", "cx": 13.5, "cy": 10.5, "r": 0.7},
        {"s": "dot", "cx": 17, "cy": 10.5, "r": 0.7},
    ],
    # macOS 系统框架加载
    "puzzle": [
        {"s": "rect", "x": 5, "y": 5, "w": 14, "h": 14, "r": 1.5},
        {"s": "circle", "cx": 12, "cy": 5, "r": 2.2},
        {"s": "circle", "cx": 19, "cy": 12, "r": 2.2},
    ],
    # Linux X11 注入
    "mouse": [
        {"s": "rect", "x": 8, "y": 4, "w": 8, "h": 16, "r": 4},
        {"s": "line", "x1": 12, "y1": 7, "x2": 12, "y2": 11},
        {"s": "line", "x1": 12, "y1": 12, "x2": 12, "y2": 20},
    ],
}

# 兼容别名：历史 emoji 字段名 → 统一图标 key
ALIASES: dict[str, str] = {}


def names() -> list[str]:
    return sorted(ICONS.keys())


def resolve(key: str) -> str:
    """把历史图标名 / emoji 解析为统一图标 key；未知 key 回退到 gear。"""
    return ALIASES.get(key, key if key in ICONS else "gear")


def render_pillow(key: str, size: int = 16, color: str = "#9CA3AF") -> Image.Image:
    """渲染图标为 RGBA 位图。``color`` 为描边颜色（十六进制或 RGB 元组）。"""
    icon_key = resolve(key)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    scale = size / VIEW
    sw = max(1, round(STROKE * scale))
    for prim in ICONS[icon_key]:
        t = prim["s"]
        if t == "circle":
            box = [(prim["cx"] - prim["r"]) * scale, (prim["cy"] - prim["r"]) * scale,
                   (prim["cx"] + prim["r"]) * scale, (prim["cy"] + prim["r"]) * scale]
            draw.ellipse(box, outline=color, width=sw)
        elif t == "rect":
            box = [prim["x"] * scale, prim["y"] * scale,
                   (prim["x"] + prim["w"]) * scale, (prim["y"] + prim["h"]) * scale]
            radius = prim.get("r", 2) * scale
            draw.rounded_rectangle(box, radius=radius, outline=color, width=sw)
        elif t == "line":
            pts = [(prim["x1"] * scale, prim["y1"] * scale),
                   (prim["x2"] * scale, prim["y2"] * scale)]
            draw.line(pts, fill=color, width=sw)
            _round_cap(draw, pts[0], sw, color)
            _round_cap(draw, pts[1], sw, color)
        elif t == "poly":
            pts = [[x * scale, y * scale] for x, y in prim["pts"]]
            draw.line(pts, fill=color, width=sw, joint="curve")
            for x, y in (pts[0], pts[-1]):
                _round_cap(draw, (x, y), sw, color)
            if prim.get("close"):
                draw.line([pts[-1], pts[0]], fill=color, width=sw)
        elif t == "dot":
            r = prim["r"] * scale
            box = [(prim["cx"] - r) * scale, (prim["cy"] - r) * scale,
                   (prim["cx"] + r) * scale, (prim["cy"] + r) * scale]
            draw.ellipse(box, fill=color)
    return img


def _round_cap(draw: ImageDraw.ImageDraw, pt: tuple[float, float], sw: int,
                color: str) -> None:
    r = sw / 2
    draw.ellipse([pt[0] - r, pt[1] - r, pt[0] + r, pt[1] + r], fill=color)
