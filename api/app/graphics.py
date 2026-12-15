"""Motion graphics: deterministic, editable overlays on the canonical plan.

Mission 019. A plan may carry a ``graphics`` block: a list of overlays, each with
a real timeline window, a position on the exported canvas and editable
properties. The renderer is a pure function of that block, so the preview and the
export read the same geometry.

Text is rendered with FFmpeg's ``ass`` filter (libass), the same engine the
caption path uses, so Latin and Urdu shape identically and a mixed line is
correct. Rectangles (highlights, progress bars, callout markers) use ``drawbox``.
Nothing here invents footage: an overlay only ever sits on top of the recorded
media.
"""
from __future__ import annotations

import pathlib
import re

KINDS = (
    "title",
    "label",
    "callout",
    "highlight",
    "lower_third",
    "progress",
    "timer",
    "counter",
    "end_card",
)
ANIMATIONS = ("none", "fade", "rise", "pop")
RECT_KINDS = ("highlight", "progress")
TEXT_KINDS = tuple(k for k in KINDS if k not in RECT_KINDS)

# Clipdesk's accent and a quiet neutral, expressed once so every overlay agrees.
LIME = "#D7FF3E"
WHITE = "#FFFFFF"
BLACK = "#000000"
FONT_LATIN = "Avenir Next"
FONT_RTL = "Noto Naskh Arabic"
RTL_RE = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")

DEFAULTS = {
    "title": {"font_size": 0.10, "color": WHITE, "bold": True, "animation": "rise"},
    "label": {"font_size": 0.048, "color": WHITE, "bold": True, "animation": "fade"},
    "callout": {"font_size": 0.045, "color": WHITE, "bold": True, "animation": "fade"},
    "highlight": {"color": LIME, "thickness": 0.006, "animation": "none"},
    "lower_third": {"title_size": 0.055, "subtitle_size": 0.038, "color": WHITE,
                    "accent": LIME, "animation": "rise"},
    "progress": {"color": LIME, "track": "#3A3A38", "height": 0.008, "y": 0.965,
                 "width": 0.84, "x": 0.08, "animation": "none"},
    "timer": {"font_size": 0.06, "color": WHITE, "format": "mm:ss", "animation": "none"},
    "counter": {"font_size": 0.08, "color": LIME, "from": 0, "to": 100,
                "prefix": "", "suffix": "", "animation": "pop"},
    "end_card": {"font_size": 0.09, "subtitle_size": 0.045, "color": WHITE,
                 "animation": "fade"},
}


class GraphicsError(RuntimeError):
    """A graphics block cannot be rendered."""


def is_rtl(text: str) -> bool:
    return bool(RTL_RE.search(str(text or "")))


def _hex_to_ass(color: str) -> str:
    """``#RRGGBB`` → ASS ``&H00BBGGRR`` (opaque)."""
    c = str(color or "").lstrip("#")
    if len(c) != 6 or any(ch not in "0123456789abcdefABCDEF" for ch in c):
        raise GraphicsError(f"a colour must be #RRGGBB, got {color!r}")
    r, g, b = (c[i:i + 2] for i in (0, 2, 4))
    return f"&H00{b}{g}{r}"


def _num(value, default: float) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return float(default)
    return out if out == out else float(default)  # NaN guard


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def normalize_item(raw: dict, duration: float) -> dict:
    """Validate one overlay against the plan's real duration."""
    if not isinstance(raw, dict):
        raise GraphicsError("a graphic must be an object")
    kind = str(raw.get("kind") or "")
    if kind not in KINDS:
        raise GraphicsError(f"unsupported graphic kind {kind!r}")
    d = DEFAULTS[kind]
    start = _clamp(_num(raw.get("start"), 0.0), 0.0, max(0.0, duration - 0.2))
    end = _clamp(_num(raw.get("end"), start + 1.0), start + 0.2, max(start + 0.2, duration))
    item = {
        "id": str(raw.get("id") or f"g-{kind}-{round(start, 3)}"),
        "kind": kind,
        "start": round(start, 3),
        "end": round(end, 3),
        "x": round(_clamp(_num(raw.get("x"), 0.5), 0.0, 1.0), 4),
        "y": round(_clamp(_num(raw.get("y"), 0.5), 0.0, 1.0), 4),
        "animation": str(raw.get("animation") or d["animation"]),
        "fade_in": round(_clamp(_num(raw.get("fade_in"), 0.3), 0.0, 2.0), 3),
        "fade_out": round(_clamp(_num(raw.get("fade_out"), 0.3), 0.0, 2.0), 3),
        "visible": bool(raw.get("visible", True)),
    }
    if item["animation"] not in ANIMATIONS:
        item["animation"] = "fade"

    def colour(key: str, default: str) -> str:
        value = str(raw.get(key) or default)
        _hex_to_ass(value)  # fail fast on a malformed colour
        return value

    if kind in ("title", "label", "callout"):
        item["text"] = str(raw.get("text") or "")[:200]
        item["font_size"] = round(_clamp(_num(raw.get("font_size"), d["font_size"]),
                                        0.01, 0.4), 4)
        item["color"] = colour("color", d["color"])
        item["bold"] = bool(raw.get("bold", d["bold"]))
        if kind == "callout":
            item["target_x"] = round(_clamp(_num(raw.get("target_x"), item["x"]), 0, 1), 4)
            item["target_y"] = round(_clamp(_num(raw.get("target_y"), item["y"]), 0, 1), 4)
    elif kind == "highlight":
        item["width"] = round(_clamp(_num(raw.get("width"), 0.3), 0.02, 1.0), 4)
        item["height"] = round(_clamp(_num(raw.get("height"), 0.3), 0.02, 1.0), 4)
        item["color"] = colour("color", d["color"])
        item["thickness"] = round(_clamp(_num(raw.get("thickness"), d["thickness"]),
                                         0.001, 0.05), 4)
    elif kind == "lower_third":
        item["title"] = str(raw.get("title") or "")[:120]
        item["subtitle"] = str(raw.get("subtitle") or "")[:160]
        item["title_size"] = round(_clamp(_num(raw.get("title_size"), d["title_size"]),
                                          0.01, 0.4), 4)
        item["subtitle_size"] = round(_clamp(_num(raw.get("subtitle_size"), d["subtitle_size"]),
                                             0.01, 0.4), 4)
        item["color"] = colour("color", d["color"])
        item["accent"] = colour("accent", d["accent"])
    elif kind == "progress":
        item["color"] = colour("color", d["color"])
        item["track"] = colour("track", d["track"])
        item["height"] = round(_clamp(_num(raw.get("height"), d["height"]), 0.002, 0.1), 4)
        item["width"] = round(_clamp(_num(raw.get("width"), d["width"]), 0.02, 1.0), 4)
        item["x"] = round(_clamp(_num(raw.get("x"), d["x"]), 0.0, 1.0), 4)
        item["y"] = round(_clamp(_num(raw.get("y"), d["y"]), 0.0, 1.0), 4)
    elif kind == "timer":
        item["font_size"] = round(_clamp(_num(raw.get("font_size"), d["font_size"]),
                                        0.01, 0.4), 4)
        item["color"] = colour("color", d["color"])
        item["format"] = str(raw.get("format") or d["format"])
        item["since"] = round(_num(raw.get("since"), 0.0), 3)
    elif kind == "counter":
        item["font_size"] = round(_clamp(_num(raw.get("font_size"), d["font_size"]),
                                        0.01, 0.4), 4)
        item["color"] = colour("color", d["color"])
        item["from"] = _num(raw.get("from"), d["from"])
        item["to"] = _num(raw.get("to"), d["to"])
        item["prefix"] = str(raw.get("prefix") or d["prefix"])[:20]
        item["suffix"] = str(raw.get("suffix") or d["suffix"])[:20]
    elif kind == "end_card":
        item["title"] = str(raw.get("title") or "")[:120]
        item["subtitle"] = str(raw.get("subtitle") or "")[:160]
        item["font_size"] = round(_clamp(_num(raw.get("font_size"), d["font_size"]),
                                         0.01, 0.4), 4)
        item["subtitle_size"] = round(_clamp(_num(raw.get("subtitle_size"), d["subtitle_size"]),
                                             0.01, 0.4), 4)
        item["color"] = colour("color", d["color"])
    return item


def normalize_block(raw, duration: float) -> dict | None:
    """Validate a plan's ``graphics`` block. ``None`` means no overlays."""
    if not isinstance(raw, dict) or not raw:
        return None
    version = raw.get("version", 1)
    if version != 1:
        raise GraphicsError("unsupported graphics version")
    items_raw = raw.get("items")
    if not isinstance(items_raw, list) or not items_raw:
        return None
    items = [normalize_item(i, duration) for i in items_raw if isinstance(i, dict)]
    items.sort(key=lambda i: (i["start"], i["end"]))
    return {"version": 1, "items": items}


def clamp_items(items: list[dict], duration: float) -> list[dict]:
    """Re-clamp stored overlays to a render's real duration."""
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        start = _clamp(_num(item.get("start"), 0.0), 0.0, max(0.0, duration - 0.2))
        end = _clamp(_num(item.get("end"), start + 0.2), start + 0.2,
                     max(start + 0.2, duration))
        out.append({**item, "start": round(start, 3), "end": round(end, 3)})
    return out


# ---------------------------------------------------------------------------
# ASS text
# ---------------------------------------------------------------------------

def _ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _ass_text(text: str, rtl: bool = False) -> str:
    escaped = (
        str(text).replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
        .replace("\n", "\\N")
    )
    if rtl:
        # Explicit RTL embedding so a mixed Urdu/English line shapes correctly.
        return f"⁧{escaped}⁩"
    return escaped


def _align(x: float, y: float) -> int:
    """Numpad alignment from a normalised centre point (7 8 9 / 4 5 6 / 1 2 3)."""
    col = 1 if x < 0.33 else (3 if x > 0.67 else 2)
    row = 7 if y < 0.33 else (9 if y > 0.67 else 8)
    return {
        (7, 1): 7, (7, 2): 8, (7, 3): 9,
        (8, 1): 4, (8, 2): 5, (8, 3): 6,
        (9, 1): 1, (9, 2): 2, (9, 3): 3,
    }[(row, col)]


def _font_size(item: dict, height: int) -> int:
    key = "title_size" if item["kind"] == "lower_third" else "font_size"
    return max(1, int(round(float(item.get(key) or 0.05) * height)))


def _animation_tags(item: dict, width: int, height: int) -> str:
    anim = item.get("animation") or "none"
    fi = int(round(float(item.get("fade_in") or 0.0) * 1000))
    fo = int(round(float(item.get("fade_out") or 0.0) * 1000))
    x = item["x"] * width
    y = item["y"] * height
    an = _align(item["x"], item["y"])
    if anim == "rise":
        dy = 0.05 * height
        return (f"{{\\an{an}\\move({x:.1f},{y + dy:.1f},{x:.1f},{y:.1f},0,{max(150, fi)})"
                f"\\fad({fi},{fo})}}")
    if anim == "pop":
        return (f"{{\\an{an}\\pos({x:.1f},{y:.1f})\\fad({fi},{fo})"
                f"\\t(0,220,\\fscx118\\fscy118)\\t(220,380,\\fscx100\\fscy100)}}")
    return f"{{\\an{an}\\pos({x:.1f},{y:.1f})\\fad({fi},{fo})}}"


def _style_line(name: str, item: dict, height: int) -> str:
    text = item.get("text") or item.get("title") or ""
    font = FONT_RTL if is_rtl(text) else FONT_LATIN
    bold = "-1" if (item.get("bold", True) if item["kind"] != "lower_third" else True) else "0"
    return (
        f"Style: {name},{font},{_font_size(item, height)},"
        f"{_hex_to_ass(item.get('color') or WHITE)},"
        f"&H000000FF,&H00000000,&H00000000,{bold},"
        f"0,0,0,100,100,0,0,1,2,1,{_align(item['x'], item['y'])},12,12,12,1"
    )


def _dialogue(layer: int, start: float, end: float, style: str, text: str,
              item: dict, width: int, height: int, animate: bool = True) -> str:
    tags = _animation_tags(item, width, height) if animate else (
        f"{{\\an{_align(item['x'], item['y'])}\\pos({item['x'] * width:.1f},"
        f"{item['y'] * height:.1f})}}")
    return (f"Dialogue: {layer},{_ass_time(start)},{_ass_time(end)},{style},,"
            f"0,0,0,,{tags}{text}\n")


def _text_for(item: dict, at: float) -> str:
    kind = item["kind"]
    if kind == "timer":
        elapsed = max(0.0, at - float(item.get("since") or 0.0))
        if str(item.get("format")) == "ss":
            return f"{elapsed:.1f}s"
        total = int(elapsed)
        return f"{total // 60:02d}:{total % 60:02d}"
    if kind == "counter":
        span = max(1e-6, item["end"] - item["start"])
        t = _clamp((at - item["start"]) / span, 0.0, 1.0)
        value = float(item.get("from")) + (float(item.get("to")) - float(item.get("from"))) * t
        if float(item.get("from")) == int(item.get("from")) and \
                float(item.get("to")) == int(item.get("to")):
            body = str(int(round(value)))
        else:
            body = f"{value:.1f}"
        return f"{item.get('prefix', '')}{body}{item.get('suffix', '')}"
    if kind == "lower_third":
        title = _ass_text(item.get("title") or "", is_rtl(item.get("title") or ""))
        subtitle = _ass_text(item.get("subtitle") or "", is_rtl(item.get("subtitle") or ""))
        return f"{{\\b1}}{title}{{\\b0}}\\N{subtitle}" if subtitle else f"{{\\b1}}{title}{{\\b0}}"
    if kind == "end_card":
        title = _ass_text(item.get("title") or "", is_rtl(item.get("title") or ""))
        subtitle = _ass_text(item.get("subtitle") or "", is_rtl(item.get("subtitle") or ""))
        return f"{title}\\N{subtitle}" if subtitle else title
    return _ass_text(item.get("text") or "", is_rtl(item.get("text") or ""))


def _tick_events(item: dict) -> list[tuple[float, float, float]]:
    """Per-tick windows for a timer/counter so the number really changes."""
    start, end = item["start"], item["end"]
    if item["kind"] == "timer":
        step = 1.0 if end - start > 5.0 else 0.5
    else:
        step = 0.2
        if (end - start) / step > 120:
            step = (end - start) / 120.0
    out = []
    t = start
    while t < end - 1e-6:
        nxt = min(end, t + step)
        # The last tick shows the final value, so a counter really reaches its
        # ``to`` and a timer its last whole second.
        at = nxt if nxt >= end - 1e-6 else t
        out.append((t, nxt, at))
        t = nxt
    return out


def write_ass(items: list[dict], width: int, height: int, path: pathlib.Path) -> pathlib.Path:
    lines = [
        "[Script Info]",
        "Title: Clipdesk motion graphics",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
        "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding",
    ]
    events: list[str] = []
    for n, item in enumerate(items):
        style = f"G{n}"
        lines.append(_style_line(style, item, height))
        if item["kind"] in ("timer", "counter"):
            for s, e, at in _tick_events(item):
                events.append(_dialogue(0, s, e, style, _text_for(item, at), item,
                                        width, height, animate=False))
        else:
            events.append(_dialogue(0, item["start"], item["end"], style,
                                    _text_for(item, item["start"]), item,
                                    width, height))
    lines.append("")
    lines.append("[Events]")
    lines.append("Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
                 "MarginV, Effect, Text")
    lines.extend(events)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Rectangles
# ---------------------------------------------------------------------------

def _escape(path: str) -> str:
    return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def _rect_filter(item: dict, width: int, height: int) -> str:
    """A drawbox chain for one rectangle overlay (progress = track + fill)."""
    kind = item["kind"]
    enable = f"enable='between(t,{item['start']:.3f},{item['end']:.3f})'"
    if kind == "highlight":
        x = item["x"] * width - (item["width"] * width) / 2
        y = item["y"] * height - (item["height"] * height) / 2
        w = item["width"] * width
        h = item["height"] * height
        t = max(1, int(round(item["thickness"] * height)))
        return (f"drawbox=x={x:.1f}:y={y:.1f}:w={w:.1f}:h={h:.1f}:"
                f"color={item['color']}@0.95:t={t}:{enable}")
    x = item["x"] * width
    y = item["y"] * height
    w = item["width"] * width
    h = max(1, int(round(item["height"] * height)))
    span = max(1e-6, item["end"] - item["start"])
    track = (f"drawbox=x={x:.1f}:y={y:.1f}:w={w:.1f}:h={h}:"
             f"color={item['track']}@0.55:t=fill:{enable}")
    fill = (f"drawbox=x={x:.1f}:y={y:.1f}:w='{w:.1f}*min(1,max(0,(t-{item['start']:.3f})/"
            f"{span:.3f}))':h={h}:color={item['color']}@0.95:t=fill:{enable}")
    return f"{track},{fill}"


def _callout_marker(item: dict, width: int, height: int) -> str:
    """A small square on the detail a callout points at."""
    size = max(3, int(round(0.012 * height)))
    x = item["target_x"] * width - size / 2
    y = item["target_y"] * height - size / 2
    enable = f"enable='between(t,{item['start']:.3f},{item['end']:.3f})'"
    return (f"drawbox=x={x:.1f}:y={y:.1f}:w={size}:h={size}:"
            f"color={item.get('color') or WHITE}@0.95:t=fill:{enable}")


# ---------------------------------------------------------------------------
# Filtergraph
# ---------------------------------------------------------------------------

def fonts_dir() -> pathlib.Path:
    """The bundled worker fonts (Noto Naskh Arabic for Urdu).

    `graphics.py` sits at `<root>/api/app/`, so the app root is three parents up.
    Two parents used to resolve to `<root>/api/worker/...`, which does not exist
    in the source tree or in `Resources/app/api/worker/...` when packaged, so
    the font copy was silently skipped and Urdu graphics fell back to whatever
    fontconfig happened to find on the host.
    """
    return pathlib.Path(__file__).resolve().parent.parent.parent / "worker" / "clip" / "fonts"


def filtergraph(block: dict, width: int, height: int, tmp_dir,
                duration: float) -> str | None:
    """One FFmpeg ``-vf`` value for the block, or ``None`` when it is empty."""
    block = normalize_block(block, duration)
    if not block:
        return None
    items = [i for i in block["items"] if i.get("visible", True)]
    if not items:
        return None
    parts: list[str] = []
    rects = [i for i in items if i["kind"] in RECT_KINDS]
    callouts = [i for i in items if i["kind"] == "callout"]
    texts = [i for i in items if i["kind"] in TEXT_KINDS]
    for item in rects:
        parts.append(_rect_filter(item, width, height))
    for item in callouts:
        parts.append(_callout_marker(item, width, height))
    if texts:
        tmp = pathlib.Path(tmp_dir)
        tmp.mkdir(parents=True, exist_ok=True)
        # libass scans fontsdir; a licence text file there is noise, so copy the
        # real font into a clean directory.
        fonts = tmp / "fonts"
        fonts.mkdir(exist_ok=True)
        src = fonts_dir() / "NotoNaskhArabic-Regular.ttf"
        if src.is_file():
            dst = fonts / src.name
            if not dst.exists():
                dst.write_bytes(src.read_bytes())
        ass = write_ass(texts, width, height, tmp / "graphics.ass")
        parts.append(f"ass={_escape(str(ass))}:fontsdir={_escape(str(fonts))}")
    return ",".join(parts)
