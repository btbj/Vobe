# -*- coding: utf-8 -*-
"""生成 VOBE 桌面端应用图标：严格按 design/logo/vobe-app.svg 的几何与配色。

- 256×256 画布，深色圆角矩形底（rx=56），1px 视觉描边 #2D333A；
- 品牌绿双槽 V + 底部端点，凹槽线与端孔取底色 #161A1D；
- 输出 assets/logo.png（256 窗口/托盘图标源图）与 assets/logo.ico（多尺寸 Windows 图标）。

ICO 编码说明：
Windows 资源管理器的小图标路径（详细信息/列表视图，16–128px）要求 ICO 条目为
未压缩的 BMP/DIB 位图；只有 256×256 条目才允许使用 PNG 压缩。Pillow 默认会把
所有尺寸都写成 PNG，导致详细信息视图无法正确显示圆角图标，因此这里手工组装 ICO：
  * 16–128px：32bpp BMP/DIB（BITMAPINFOHEADER + 自底向上的 BGRA + AND 透明掩码）；
  * 256×256：PNG 压缩条目；
  并补充 20/40/96 等非整数缩放常用尺寸，保证 125%/150%/200% 缩放下也有对应位图。
"""
from __future__ import annotations

import io
import struct
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "assets"
# 以 1024 超采样绘制，再 LANCZOS 下采样到各目标尺寸，保证圆角与斜线抗锯齿。
S = 1024
UNIT = S / 256.0  # SVG viewBox 0 0 256 256 -> 1024

ACCENT = (60, 227, 162, 255)   # #3CE3A2
BG = (22, 26, 29, 255)         # #161A1D
BORDER = (45, 51, 58, 255)     # #2D333A
# 小尺寸描边：Windows 深色资源管理器背景约 #191919，#161A1D 底色与其几乎同色，
# 256 画布上的 2px 描边缩到 16/24px 后不足 1 个物理像素会被下采样抹掉，圆角矩形轮廓
# 因而“消失”。<=32px 时改用 1 物理像素的 line_strong(#3D444D) 描边，保住圆角矩形轮廓。
BORDER_SMALL = (61, 68, 77, 255)  # #3D444D

# 小尺寸（<=20px）下凹槽线与内孔会糊成一团：按 Logo 规范省略细节，仅保留双槽 V 与端点。
SMALL_SIMPLIFIED_MAX = 20
# 16/20px 列表图标：圆角在像素网格上需要略作光学补偿，避免被感知为直角方块。
SMALL_RADIUS_BOOST = {16: 64, 20: 62}
# 需要 1 物理像素小尺寸描边的最大边长。
SMALL_BORDER_MAX = 32


def _rounded_rect(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int],
                  radius: float, fill: tuple[int, int, int, int]) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def build(target: int = 256, simplified: bool = False) -> Image.Image:
    """按 vobe-app.svg 绘制超采样母版；四角保持透明。

    target 为最终输出边长，用于对小尺寸圆角做轻微光学补偿。
    simplified=True 时省略凹槽线与端点内孔（用于 <=20px）。
    """
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # 外圆角矩形（rx=56）+ 内层描边：#161A1D 底、#2D333A 边；
    # 小尺寸使用 1 物理像素的 #3D444D 描边，保证深色资源管理器里仍能看清圆角矩形轮廓。
    radius_units = SMALL_RADIUS_BOOST.get(target, 56)
    radius = radius_units * UNIT
    if target <= SMALL_BORDER_MAX:
        border_units = 256.0 / target  # 恰好 1 个目标像素
        border_color = BORDER_SMALL
    else:
        border_units = 2.0
        border_color = BORDER
    _rounded_rect(d, (0, 0, S - 1, S - 1), radius, border_color)
    inset = round(border_units * UNIT)
    _rounded_rect(d, (inset, inset, S - 1 - inset, S - 1 - inset),
                  max(radius - inset, 0), BG)

    # SVG 标记组：translate(64,60) scale(4)，在 256 坐标系中排布。
    tx, ty, sc = 64 * UNIT, 60 * UNIT, 4 * UNIT

    def pt(x: float, y: float) -> tuple[float, float]:
        return tx + x * sc, ty + y * sc

    left = [pt(7, 6.5), pt(12, 6.5), pt(14.5, 21), pt(9.5, 21)]
    right = [pt(25, 6.5), pt(20, 6.5), pt(17.5, 21), pt(22.5, 21)]
    d.polygon(left, fill=ACCENT)
    d.polygon(right, fill=ACCENT)

    # 底部收束端点：外圆 r=2.7，内孔 r=1.1。
    cx, cy = pt(16, 25)
    outer_r, inner_r = 2.7 * sc, 1.1 * sc
    d.ellipse((cx - outer_r, cy - outer_r, cx + outer_r, cy + outer_r), fill=ACCENT)

    if not simplified:
        # 两条凹槽线：1.5 圆角短线，取底色；在端点补圆帽（Pillow line 无 round cap 参数）。
        stroke = round(1.5 * sc)
        for (x1, y1), (x2, y2) in (((9.6, 8.2), (12, 19.3)), ((22.4, 8.2), (20, 19.3))):
            p1, p2 = pt(x1, y1), pt(x2, y2)
            d.line([p1, p2], fill=BG, width=stroke)
            cap = stroke / 2.0
            for ex, ey in (p1, p2):
                d.ellipse((ex - cap, ey - cap, ex + cap, ey + cap), fill=BG)
        # 端点内孔：取底色。
        d.ellipse((cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r), fill=BG)
    return img


def _resize(master: Image.Image, size: int) -> Image.Image:
    return master.resize((size, size), Image.Resampling.LANCZOS)


def _dib_payload(frame: Image.Image) -> bytes:
    """把 RGBA 帧编码为 ICO 内嵌的 32bpp BMP/DIB 数据（含 AND 透明掩码）。"""
    w, h = frame.size
    rgba = frame.convert("RGBA")
    src = rgba.tobytes()
    # XOR 位图：BGRA，自底向上。
    xor = bytearray()
    for y in range(h - 1, -1, -1):
        row = src[y * w * 4:(y + 1) * w * 4]
        out = bytearray(w * 4)
        out[0::4] = row[2::4]
        out[1::4] = row[1::4]
        out[2::4] = row[0::4]
        out[3::4] = row[3::4]
        xor += out
    # AND 掩码：1bpp，自底向上，每行按 32 位对齐；alpha==0 的像素置 1。
    stride = ((w + 31) // 32) * 4
    and_mask = bytearray(stride * h)
    for y in range(h):
        row = src[y * w * 4:(y + 1) * w * 4]
        dst_row = (h - 1 - y) * stride
        for x in range(w):
            if row[x * 4 + 3] == 0:
                and_mask[dst_row + (x >> 3)] |= 0x80 >> (x & 7)
    header = struct.pack(
        "<IIIHHIIIIII",
        40,            # biSize
        w,             # biWidth
        h * 2,         # biHeight（XOR + AND）
        1,             # biPlanes
        32,            # biBitCount
        0,             # biCompression = BI_RGB
        len(xor) + len(and_mask),  # biSizeImage
        0, 0, 0, 0,    # 分辨率与调色板
    )
    return header + bytes(xor) + bytes(and_mask)


def _png_payload(frame: Image.Image) -> bytes:
    buf = io.BytesIO()
    frame.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def write_ico(path: Path, frames: list[tuple[int, Image.Image]]) -> None:
    """手工组装多尺寸 ICO：<=128 用 DIB，256 用 PNG。"""
    entries: list[tuple[int, bytes]] = []
    for size, frame in frames:
        payload = _png_payload(frame) if size >= 256 else _dib_payload(frame)
        entries.append((size, payload))
    count = len(entries)
    offset = 6 + 16 * count
    header = struct.pack("<HHH", 0, 1, count)
    directory = bytearray()
    blobs = bytearray()
    for size, payload in entries:
        dim = size if size < 256 else 0
        directory += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(payload), offset)
        blobs += payload
        offset += len(payload)
    path.write_bytes(header + bytes(directory) + bytes(blobs))


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    master = build(256, simplified=False)
    png = _resize(master, 256)
    png.save(OUT_DIR / "logo.png")

    ico_sizes = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
    frames: list[tuple[int, Image.Image]] = []
    for size in ico_sizes:
        # 每个目标尺寸独立栅格化，以便按目标像素控制描边厚度与小尺寸细节。
        src = build(size, simplified=size <= SMALL_SIMPLIFIED_MAX)
        frames.append((size, _resize(src, size)))
    write_ico(OUT_DIR / "logo.ico", frames)
    print("生成:", OUT_DIR / "logo.png", OUT_DIR / "logo.ico")


if __name__ == "__main__":
    main()
