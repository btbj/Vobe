# -*- coding: utf-8 -*-
"""从 src/icons_data.py（Lucide 原始 SVG）导出手机端图标资源。

产物：
1. static/icons.svg         独立 sprite（留档/兼容）
2. static/index.html        将页面所需图标以内联 sprite 形式写入 <!-- ICON-SPRITE:START --> 与 END 之间
   —— 同文档 <use href="#i-xxx"> 引用，currentColor 随 CSS color 变化，
      解决跨文件 sprite 在 Chrome 暗色模式下解析成黑色、及老 WebView 空白的问题。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.icons_data import ICON_SVG  # noqa: E402

STATIC = ROOT / "static"
SPRITE_OUT = STATIC / "icons.svg"
INDEX_HTML = STATIC / "index.html"

# 手机端页面引用的 Lucide 图标
INLINE_NAMES = [
    "settings", "mic", "chevron-up", "chevron-down", "x", "sliders-horizontal",
    "monitor", "key-round", "gauge", "mouse-pointer-2", "smartphone",
    "audio-lines", "volume-2", "shield-check", "refresh-cw", "link",
    "triangle-alert", "circle-check", "circle-alert", "wifi",
]

COMMON_ATTRS = ('fill="none" stroke="currentColor" stroke-width="2" '
                'stroke-linecap="round" stroke-linejoin="round"')


def _inner(svg: str) -> str:
    """取 <svg> 内部几何元素（去掉注释、外层 svg 与 class 等展示属性）。"""
    start = svg.find("<svg")
    body = svg[svg.find(">", start) + 1: svg.rfind("</svg>")]
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    body = re.sub(r"\s+class=\"[^\"]*\"", "", body)
    body = re.sub(r"\s+data-lucide=\"[^\"]*\"", "", body)
    return re.sub(r"\s+", " ", body).strip()


def build_symbols(names: list[str]) -> str:
    parts: list[str] = []
    for name in names:
        inner = _inner(ICON_SVG[name])
        parts.append(f'<symbol id="i-{name}" viewBox="0 0 24 24" {COMMON_ATTRS}>{inner}</symbol>')
    return "".join(parts)


def main() -> None:
    all_names = sorted(ICON_SVG.keys())
    sprite = ('<svg xmlns="http://www.w3.org/2000/svg" style="display:none">'
              + build_symbols(all_names) + "</svg>")
    SPRITE_OUT.write_text(sprite, encoding="utf-8")

    inline = build_symbols(INLINE_NAMES)
    html = INDEX_HTML.read_text(encoding="utf-8")
    start, end = "<!-- ICON-SPRITE:START -->", "<!-- ICON-SPRITE:END -->"
    if start in html and end in html:
        block = (f'{start}\n  <svg xmlns="http://www.w3.org/2000/svg" style="display:none" '
                 f'aria-hidden="true">{inline}</svg>\n  {end}')
        html = re.sub(re.escape(start) + r".*?" + re.escape(end), lambda _m: block, html, flags=re.S)
        INDEX_HTML.write_text(html, encoding="utf-8")
        print(f"内联 {len(INLINE_NAMES)} 个图标 -> index.html；全量 sprite -> {SPRITE_OUT}")
    else:
        print(f"已导出 {len(all_names)} 个图标 -> {SPRITE_OUT}（index.html 无内联标记，未写入）")


if __name__ == "__main__":
    main()
