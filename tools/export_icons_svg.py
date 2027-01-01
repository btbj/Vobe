# -*- coding: utf-8 -*-
"""从 src/icons.py 单一数据源导出手机端 SVG sprite（扁平线性风格）。

用法：
    python tools/export_icons_svg.py

输出：static/icons.svg，页面内通过 <svg><use href="/static/icons.svg#i-<key>"/></svg> 引用。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import icons

OUT = ROOT / "static" / "icons.svg"

HEAD = (
    '<svg xmlns="http://www.w3.org/2000/svg" '
    'fill="none" stroke="currentColor" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round">'
)


def _fmt(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def _prim_svg(p: dict[str, object]) -> str:
    t = p["s"]
    if t == "circle":
        return (f'<circle cx="{_fmt(p["cx"])}" cy="{_fmt(p["cy"])}" r="{_fmt(p["r"])}"/>')
    if t == "rect":
        rx = _fmt(p.get("r", 2))
        return (f'<rect x="{_fmt(p["x"])}" y="{_fmt(p["y"])}" '
                f'width="{_fmt(p["w"])}" height="{_fmt(p["h"])}" rx="{rx}"/>')
    if t == "line":
        return (f'<line x1="{_fmt(p["x1"])}" y1="{_fmt(p["y1"])}" '
                f'x2="{_fmt(p["x2"])}" y2="{_fmt(p["y2"])}"/>')
    if t == "poly":
        pts = " ".join(f"{_fmt(x)},{_fmt(y)}" for x, y in p["pts"])
        tag = "polygon" if p.get("close") else "polyline"
        return f'<{tag} points="{pts}"/>'
    if t == "dot":
        return (f'<circle cx="{_fmt(p["cx"])}" cy="{_fmt(p["cy"])}" r="{_fmt(p["r"])}" '
                f'fill="currentColor" stroke="none"/>')
    raise ValueError(f"unknown primitive: {t}")


def main() -> None:
    parts = [HEAD]
    for name in icons.names():
        body = "".join(_prim_svg(prim) for prim in icons.ICONS[name])
        parts.append(f'<symbol id="i-{name}" viewBox="0 0 24 24">{body}</symbol>')
    parts.append("</svg>")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("".join(parts), encoding="utf-8")
    print(f"导出 {len(icons.names())} 个图标 -> {OUT}")


if __name__ == "__main__":
    main()
