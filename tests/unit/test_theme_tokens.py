"""Theme token integrity: every colour used with an alpha channel must support one.

Tailwind v3 cannot apply `/20` to a bare `var(--danger)`, and its ring palette
does not inherit the theme colour names. Both failures are silent: the class is
simply not generated, so `bg-surface-2/60` rendered transparent and
`ring-danger/20` fell back to Tailwind's default blue ring.

Measured 2026-12-05 before the fix:
    bg-surface-2/60 -> rgba(0, 0, 0, 0)
    ring-danger/20  -> rgba(59, 130, 246, 0.5)   # Tailwind's default
    ring-danger      -> no ring at all

The colours are now declared as `rgb(var(--x-rgb) / <alpha-value>)` and the ring
palette is explicit. This test scans the components and fails if a colour is used
with an opacity modifier or as a ring without that backing.
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
CONFIG = WEB / "tailwind.config.ts"
SOURCE = [WEB / "components", WEB / "app", WEB / "lib"]

THEME_COLOURS = (
    "bg", "surface", "surface-2", "surface-3", "border", "text", "muted",
    "accent", "accent-soft", "accent-ink", "hi", "hi-ink", "coral", "coral-ink",
    "lavender", "lavender-ink", "needs", "needs-soft", "danger", "danger-soft",
    "success", "success-soft",
)

USED_WITH_ALPHA = re.compile(
    r"\b(?:bg|text|border|ring|from|to|via|divide|placeholder)-"
    r"([a-z0-9-]+)/(\d{1,3})\b")
RING_USED = re.compile(r"\bring-([a-z0-9-]+)(?:/\d{1,3})?\b")


def _sources() -> list[pathlib.Path]:
    files: list[pathlib.Path] = []
    for base in SOURCE:
        if base.is_dir():
            files.extend(p for p in base.rglob("*") if p.suffix in (".tsx", ".ts"))
    return files


def _used_colours() -> tuple[set[str], set[str]]:
    alpha: set[str] = set()
    rings: set[str] = set()
    for path in _sources():
        text = path.read_text(errors="ignore")
        alpha.update(name for name, _ in USED_WITH_ALPHA.findall(text))
        rings.update(RING_USED.findall(text))
    return alpha, rings


def test_every_colour_used_with_opacity_declares_an_alpha_channel():
    config = CONFIG.read_text()
    alpha, _ = _used_colours()
    unsupported = []
    for name in sorted(alpha):
        if name not in THEME_COLOURS:
            continue                      # a Tailwind default (black, white, …)
        declaration = re.search(rf'["\']?{re.escape(name)}["\']?:\s*"([^"]+)"', config)
        if not declaration or "<alpha-value>" not in declaration.group(1):
            unsupported.append(name)
    assert not unsupported, (
        f"these colours are used with /<opacity> but declared without "
        f"<alpha-value>, so Tailwind v3 silently drops the class: {unsupported}")


def test_every_ring_colour_is_in_the_ring_palette():
    config = CONFIG.read_text()
    _, rings = _used_colours()
    ring_block = config.split("ringColor:", 1)
    assert len(ring_block) == 2, "tailwind.config.ts declares no ringColor palette"
    missing = sorted(name for name in rings
                     if name in THEME_COLOURS and name not in ring_block[1])
    assert not missing, (
        f"ring-<colour> is used for these but they are absent from ringColor, so "
        f"the ring falls back to Tailwind's default blue: {missing}")


def test_the_theme_colours_still_resolve_to_their_tokens():
    """The rgb form must still equal the documented hex."""
    config = CONFIG.read_text()
    for name, hex_value in (("danger", "#c23b27"), ("success", "#2f7d46"),
                            ("surface-2", "#ebe6da")):
        assert f"{name}-rgb" in (WEB / "app" / "globals.css").read_text()
        assert f"{name}-rgb" in config
        r, g, b = (int(hex_value[i:i + 2], 16) for i in (1, 3, 5))
        assert f"{r} {g} {b}" in (WEB / "app" / "globals.css").read_text()
