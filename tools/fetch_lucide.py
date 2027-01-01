# -*- coding: utf-8 -*-
"""从 Lucide（成熟开源图标库，ISC License）拉取所需图标并生成单一数据源。

用法：
    python tools/fetch_lucide.py

产物：
- assets/lucide/<name>.svg   原始 SVG（来源与许可证留档）
- assets/lucide/LICENSE      Lucide 许可证
- src/icons_data.py          Python 模块：ICON_SVG = {name: "<svg ...>...</svg>"}
"""
from __future__ import annotations

import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "assets" / "lucide"
DATA_PY = ROOT / "src" / "icons_data.py"
VERSION = "0.469.0"
BASE = f"https://unpkg.com/lucide-static@{VERSION}/icons/"

# 桌面看板自检项 + 界面装饰 + 手机端所需图标（统一 Lucide 命名）
ICON_NAMES = [
    # —— 链路自检 17 项 + 平台专属 ——
    "settings", "lock", "package", "plug", "link", "key-round", "radar",
    "file-badge", "lock-keyhole", "compass", "mic", "volume-2", "save",
    "sliders-horizontal", "shield-check", "headphones", "keyboard",
    "puzzle", "mouse-pointer-2",
    # —— 桌面界面 ——
    "qr-code", "copy", "external-link", "refresh-cw", "monitor", "smartphone",
    "activity", "audio-lines", "hard-drive-download", "scroll-text",
    "list-checks", "circle", "chevron-down", "chevron-right", "chevron-up",
    "x", "triangle-alert", "info", "wifi", "rotate-ccw", "download",
    "trash-2", "circle-check", "circle-alert", "gauge", "mouse", "eye-off",
]


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "vobe-icon-fetch"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read()


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ok: list[str] = []
    missing: list[str] = []
    for name in ICON_NAMES:
        try:
            raw = fetch(BASE + name + ".svg")
        except Exception as exc:  # noqa: BLE001
            missing.append(f"{name}: {exc}")
            continue
        text = raw.decode("utf-8")
        (OUT_DIR / f"{name}.svg").write_text(text, encoding="utf-8")
        ok.append(name)
    try:
        lic = fetch(f"https://unpkg.com/lucide-static@{VERSION}/LICENSE")
        (OUT_DIR / "LICENSE").write_bytes(lic)
    except Exception as exc:  # noqa: BLE001
        print("LICENSE 下载失败:", exc)

    lines = [
        "# -*- coding: utf-8 -*-",
        f'"""Lucide 图标原始 SVG（lucide-static@{VERSION}，ISC License）。',
        "",
        "由 tools/fetch_lucide.py 自动生成，请勿手改。",
        '"""',
        "from __future__ import annotations",
        "",
        f'LUCIDE_VERSION = "{VERSION}"',
        "",
        "ICON_SVG: dict[str, str] = {",
    ]
    for name in ok:
        svg = (OUT_DIR / f"{name}.svg").read_text(encoding="utf-8").strip()
        svg = svg.replace('class="lucide', 'data-lucide="').replace("-icon ", '" data-x="')
        # 去掉 lucide 的 class 属性，保留纯几何
        import re
        svg = re.sub(r'\s+class="[^"]*"', "", svg)
        svg = re.sub(r'\s+data-lucide="[^"]*"', "", svg)
        svg = re.sub(r'\s+data-x="[^"]*"', "", svg)
        svg = re.sub(r"\s+", " ", svg).strip()
        lines.append(f"    {name!r}: {svg!r},")
    lines.append("}")
    lines.append("")
    DATA_PY.write_text("\n".join(lines), encoding="utf-8")
    print(f"下载 {len(ok)} 个图标，缺失 {len(missing)} 个 -> {DATA_PY}")
    for m in missing:
        print("  MISSING", m)


if __name__ == "__main__":
    main()
