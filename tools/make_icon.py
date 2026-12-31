# -*- coding: utf-8 -*-
"""生成 VOBE 桌面端图标：与 static/logo.svg 同一视觉（深色圆角方 + 青绿渐变描边 + V 形 + 中心圆点）。

输出：
- assets/logo.png   256x256 窗口/托盘图标源图
- assets/logo.ico   多尺寸 Windows 图标（exe / 任务栏 / 窗口）
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "assets"
S = 1024  # 内部超采样画布
SCALE = S / 64.0

CYAN = (0, 229, 255)
GREEN = (16, 185, 129)
BG = (18, 20, 23)


def gradient(size: int) -> Image.Image:
    """左上青 -> 右下绿 的线性渐变。"""
    img = Image.new("RGB", (size, size))
    px = img.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * (size - 1))
            px[x, y] = (
                round(CYAN[0] + (GREEN[0] - CYAN[0]) * t),
                round(CYAN[1] + (GREEN[1] - CYAN[1]) * t),
                round(CYAN[2] + (GREEN[2] - CYAN[2]) * t),
            )
    return img


def build() -> Image.Image:
    grad = gradient(S).convert("RGBA")
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # 圆角方底 + 描边
    pad = round(6 * SCALE)
    radius = round(14 * SCALE)
    border = round(2 * SCALE)
    outer = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(outer)
    d.rounded_rectangle([pad, pad, S - pad, S - pad], radius=radius, fill=255)
    inner = Image.new("L", (S, S), 0)
    di = ImageDraw.Draw(inner)
    di.rounded_rectangle([pad + border, pad + border, S - pad - border, S - pad - border],
                         radius=max(1, radius - border), fill=255)
    ring = Image.eval(inner, lambda v: 255 - v)
    ring = Image.composite(outer, Image.new("L", (S, S), 0), ring)  # 外轮廓内且不在内区域 => 描边
    # 底色（内区域）
    img.paste(Image.new("RGBA", (S, S), BG + (255,)), (0, 0), inner)
    img.paste(grad, (0, 0), ring)

    # V 形折线（圆头圆角）
    pts = [(round(16 * SCALE), round(20 * SCALE)),
           (round(32 * SCALE), round(44 * SCALE)),
           (round(48 * SCALE), round(20 * SCALE))]
    width = round(5 * SCALE)
    mask = Image.new("L", (S, S), 0)
    dm = ImageDraw.Draw(mask)
    dm.line(pts, fill=255, width=width, joint="curve")
    for x, y in pts:
        r = width // 2
        dm.ellipse([x - r, y - r, x + r, y + r], fill=255)
    img.paste(grad, (0, 0), mask)

    # 中心圆点
    dot = Image.new("L", (S, S), 0)
    dd = ImageDraw.Draw(dot)
    cr = round(4 * SCALE)
    cx = cy = round(32 * SCALE)
    dd.ellipse([cx - cr, cy - cr, cx + cr, cy + cr], fill=255)
    img.paste(Image.new("RGBA", (S, S), CYAN + (255,)), (0, 0), dot)
    return img


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    master = build()
    png = master.resize((256, 256), Image.LANCZOS)
    png.save(OUT_DIR / "logo.png")
    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    master.resize((256, 256), Image.LANCZOS).save(OUT_DIR / "logo.ico", format="ICO",
                                                  sizes=ico_sizes)
    print("生成:", OUT_DIR / "logo.png", OUT_DIR / "logo.ico")


if __name__ == "__main__":
    main()
