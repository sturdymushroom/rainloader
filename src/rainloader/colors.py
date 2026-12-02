"""Color parsing: Rainmeter hex/named colors -> CSS colors for Übersicht."""
from __future__ import annotations

import re

NAMED = {
    "red": "#ff0000", "green": "#00ff00", "blue": "#0000ff",
    "white": "#ffffff", "black": "#000000", "yellow": "#ffff00",
    "cyan": "#00ffff", "magenta": "#ff00ff", "gray": "#808080",
    "grey": "#808080", "orange": "#ffa500", "purple": "#800080",
}

_HEX_RE = re.compile(r"^([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


def to_css(color: str | None, default: str = "#ffffff") -> str:
    """Return a CSS color string for any Rainmeter ColorX[Y] value."""
    if not color:
        return default
    c = color.strip()
    named = NAMED.get(c.lower())
    if named:
        return _with_alpha(named, 255)
    if c.startswith("#"):
        c = c[1:]
    if _HEX_RE.match(c):
        r, g, b, a = _split_hex(c)
        return _rgba(r, g, b, a)
    # decimal-ish fallback ("255,255,255")
    parts = [p.strip() for p in c.split(",")]
    if len(parts) in (3, 4):
        try:
            vals = [max(0, min(255, int(float(p)))) for p in parts]
        except ValueError:
            return default
        vals += [255] * (4 - len(vals))
        return _rgba(*vals)
    return default


def _split_hex(c: str) -> tuple[int, int, int, int]:
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) == 6:
        c += "ff"
    r, g, b, a = (int(c[i : i + 2], 16) for i in range(0, 8, 2))
    return r, g, b, a


def _with_alpha(hexcolor: str, a: int) -> str:
    return _rgba(int(hexcolor[1:3], 16), int(hexcolor[3:5], 16), int(hexcolor[5:7], 16), a)


def _rgba(r: int, g: int, b: int, a: int) -> str:
    return f"rgba({r}, {g}, {b}, {a / 255:.3f})"
