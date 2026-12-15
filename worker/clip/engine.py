"""Clip engine: a mission window in, a finished 9:16 Short out.

The clip is built from a grammar of beats (cold open, hook, context, payoff,
button), not a concatenation of fixed blocks. See `grammar.py` and
`templates.json`.
"""
from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import tempfile
from pathlib import Path

from .beats import select_setup
from .caption import FONT_LATIN, FONT_RTL, RTL_LANGUAGES, write_ass, write_srt
from .content import detect_content_type
from .grammar import Beat, Template, build_beats, get_template, load_templates, pick_template
from .layout import filtergraph
from .policy import detect_letterbox, guard_window, title_flags
from .transcribe import Word, transcribe, unload
from .media_tools import FFMPEG, FFPROBE

WINDOW_BEFORE = 10.0
WINDOW_AFTER = 5.0
PAYOFF_SECONDS = 18.0
# Bundled fonts, including Noto Naskh Arabic for Urdu glyph coverage.
FONTS_DIR = str(Path(__file__).resolve().parent / "fonts")

# A font file that exists on this machine, for drawtext calls that need a
# `fontfile`. The previous hard-coded `/usr/share/fonts/truetype/dejavu/...`
# does not exist on macOS, so every title card failed there. Prefer the
# bundled OFL font, then the platform's own fonts; None means "omit fontfile
# and let FFmpeg use its configured default".
_FONT_CANDIDATES = (
    os.environ.get("CLIPDESK_FONT_FILE") or "",
    str(Path(FONTS_DIR) / "NotoNaskhArabic-Regular.ttf"),
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)


def resolve_font() -> str | None:
    for candidate in _FONT_CANDIDATES:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


NORMALIZE_VF = (
    "scale=1920:1080:force_original_aspect_ratio=increase,"
    "crop=1920:1080,setsar=1,fps=30"
)

_ENCODERS = ("h264_videotoolbox", "h264_nvenc", "h264_qsv", "h264_vaapi", "libx264")
_encoder: str | None = None


def detect_encoder() -> str:
    """Pick a hardware H.264 encoder when there is one, else libx264."""
    global _encoder
    if _encoder is None:
        out = subprocess.run(
            [FFMPEG, "-hide_banner", "-encoders"], capture_output=True, text=True
        ).stderr
        _encoder = next((e for e in _ENCODERS if e in out), "libx264")
        print(f"h264 encoder: {_encoder}")
    return _encoder


def codec_args(encoder: str | None = None) -> list[str]:
    enc = encoder or detect_encoder()
    if enc == "libx264":
        return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
    if enc == "h264_videotoolbox":
        return ["-c:v", "h264_videotoolbox", "-b:v", "8000k"]
    if enc in ("h264_nvenc", "h264_qsv"):
        return ["-c:v", enc, "-preset", "p4", "-b:v", "8000k"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]


@dataclasses.dataclass
class Result:
    out_path: str
    thumb_path: str
    srt_path: str
    metadata_path: str
    duration: float
    layout: str
    flags: dict
    template: str = ""
    beats: list[Beat] | None = None
    words_abs: list["Word"] | None = None


def _run(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"command failed: {' '.join(cmd)}\n{proc.stderr[-2000:]}"
        )
    return proc.stdout


def _duration(path: str) -> float:
    out = _run(
        [
            FFPROBE, "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=nw=1:nk=1", path,
        ]
    ).strip()
    return float(out)


def _has_audio(path: str) -> bool:
    out = _run(
        [
            FFPROBE, "-v", "error",
            "-select_streams", "a:0",
            "-show_entries", "stream=index",
            "-of", "csv=p=0", path,
        ]
    ).strip()
    return bool(out)


def _dimensions(path: str) -> tuple[int, int]:
    out = _run(
        [
            FFPROBE, "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height",
            "-of", "csv=p=0:s=x", path,
        ]
    ).strip()
    width, height = out.split("x")
    return int(width), int(height)


def _is_landscape(path: str) -> bool:
    width, height = _dimensions(path)
    return width >= height


def _cut(src: str, out: str, start: float, length: float) -> None:
    cmd = [FFMPEG, "-y", "-ss", f"{start:.3f}", "-i", src]
    maps = ["-map", "0:v:0"]
    if _has_audio(src):
        maps += ["-map", "0:a:0"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
        maps += ["-map", "1:a:0"]
    cmd += [
        "-t", f"{length:.3f}",
        "-vf", NORMALIZE_VF,
        "-pix_fmt", "yuv420p",
        *codec_args(),
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        *maps, out,
    ]
    _run(cmd)


def _strongest_second(words: list[Word], lo: float, hi: float) -> float:
    scores: dict[int, int] = {}
    for w in words:
        mid = (w.start + w.end) / 2
        if lo <= mid < hi:
            scores[int(mid)] = scores.get(int(mid), 0) + 1
    if not scores:
        return (lo + hi) / 2
    return float(max(scores.items(), key=lambda kv: (kv[1], -kv[0]))[0])


def _resolve_template(
    template: str | None, template_id: str | None, seed: str
) -> Template:
    caption_styles, templates = load_templates()
    if template_id:
        return get_template(template_id)
    if template and any(t.id == template for t in templates):
        return get_template(template)
    chosen = pick_template(seed)
    if template and any(t.layout == template for t in templates):
        # A layout name from a re-render overrides the rotated template's layout.
        return dataclasses.replace(chosen, layout=template)
    return chosen


def _render_window(
    src: str,
    card: dict,
    win_start: float,
    win_end: float,
    payoff_end: float,
    words: list["Word"],
    out_dir: str,
    result_value: str,
    template: str | None,
    llm,
    caption_style: str,
    template_id: str | None,
    caption_override: list[dict] | None,
    file_duration: float,
    allow_silent: bool = False,
    preserve_story: bool = False,
    language: str | None = None,
) -> Result:
    """Build the Short from an already-selected source window.

    `words` are window-relative. `src` is cut at beat boundaries, so a cached
    transcript stays exact and the whole file is never re-read. When
    `preserve_story` is set (the automatic pipeline), the window IS the story
    the scorer picked, so it is rendered whole — no content is dropped to fit a
    template.
    """
    out_dir = Path(out_dir)
    payoff_start = max(win_start, payoff_end - PAYOFF_SECONDS)

    with tempfile.TemporaryDirectory(prefix="clipdesk-") as tmp:
        tmp = Path(tmp)

        if not allow_silent:
            # A cutscene is silent across the whole selected window. Silence in
            # just the payoff segment is a pacing choice, not a cutscene: the
            # render must still succeed (the fixture and real footage both have
            # music-only payoff beats).
            guard_window(words, 0.0, max(0.0, win_end - win_start))
        letterbox = detect_letterbox(str(src), *_dimensions(str(src)))

        rel_payoff_lo = payoff_start - win_start
        rel_payoff_hi = payoff_end - win_start
        peak = win_start + _strongest_second(words, rel_payoff_lo, rel_payoff_hi)

        seed = f"{card.get('id', '')}:{win_start:.0f}:{win_end:.0f}"
        tpl = _resolve_template(template, template_id, seed)
        layout = tpl.layout
        captions = caption_style or tpl.captions

        if preserve_story:
            beats = [Beat(0.0, file_duration, "story")]
        else:
            setup = select_setup(
                words, 0.0, max(0.0, rel_payoff_lo), llm,
                content_type=detect_content_type(" ".join(w.text for w in words)),
            )
            context_range = None
            if setup:
                s, e = setup[0]
                context_range = (win_start + s, win_start + e)
            beats = build_beats(tpl, peak, payoff_start, payoff_end, context_range)
        for beat in beats:
            beat.src_start = max(0.0, min(beat.src_start, file_duration - 0.2))
            beat.length = max(0.4, min(beat.length, file_duration - beat.src_start))

        parts: list[Path] = []
        for i, beat in enumerate(beats):
            clip = tmp / f"beat{i}.mp4"
            _cut(src, str(clip), beat.src_start, beat.length)
            parts.append(clip)

        concat = tmp / "concat.txt"
        concat.write_text("".join(f"file '{p}'\n" for p in parts))
        timeline = tmp / "timeline.mp4"
        _run(
            [
                FFMPEG, "-y", "-f", "concat", "-safe", "0",
                "-i", str(concat),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
                str(timeline),
            ]
        )

        # Map window-relative word times onto the output timeline. Beat source
        # ranges are disjoint, so captions stay word-synced and in order.
        events: list[tuple[float, float, float, float]] = []
        t = 0.0
        for beat in beats:
            events.append((beat.src_start, beat.src_start + beat.length, t, t + beat.length))
            t += beat.length
        total = t

        mapped: list[Word] = []
        for w in words:
            st = win_start + w.start
            en = win_start + w.end
            for slo, shi, olo, ohi in events:
                if slo <= st < shi:
                    offset = (st - slo) / (shi - slo) * (ohi - olo)
                    mapped.append(Word(olo + offset, olo + offset + (en - st), w.text))
                    break
        mapped.sort(key=lambda w: w.start)

        # An editor's caption text/timing override replaces the transcript-derived
        # captions on the output timeline. The transcript itself is never re-run.
        caption_words = mapped
        if caption_override is not None:
            caption_words = sorted(
                (
                    Word(float(c["start"]), float(c["end"]), str(c.get("text", "")))
                    for c in caption_override
                ),
                key=lambda w: w.start,
            )

        mission_num = str(card.get("id", "")).replace("m_", "")
        end_lines = card.get("end_lines")
        if end_lines is None:
            # No internal branding is burned into the output.
            end_lines = []
        if result_value:
            end_lines = [*end_lines, str(result_value)]
        end_start = max(0.0, total - tpl.button_seconds)

        ass_path = tmp / "burn.ass"
        hook_dur = min(tpl.hook_seconds, beats[-1].length) if beats else 2.0
        lang = (language or card.get("language") or "").lower()
        rtl = lang in RTL_LANGUAGES
        write_ass(
            str(ass_path), card.get("hook_text", ""), hook_dur,
            caption_words if captions != "none" else [], end_lines, end_start, total,
            caption_style=captions, font=FONT_RTL if rtl else FONT_LATIN, rtl=rtl,
        )
        srt_path = out_dir / "captions.srt"
        write_srt(str(srt_path), caption_words, caption_style=captions)

        out_path = out_dir / "short.mp4"
        vf = (
            f"{filtergraph(layout)};"
            f"[v]subtitles=filename={ass_path}:fontsdir={FONTS_DIR}[outv]"
        )
        _run(
            [
                FFMPEG, "-y", "-i", str(timeline),
                "-filter_complex", vf, "-map", "[outv]", "-map", "0:a:0?",
                "-pix_fmt", "yuv420p", "-r", "30",
                *codec_args(),
                "-c:a", "aac", "-b:a", "128k",
                "-movflags", "+faststart", str(out_path),
            ]
        )

        thumb = out_dir / "thumb.jpg"
        _run(
            [
                FFMPEG, "-y", "-ss", f"{total / 2:.3f}", "-i", str(out_path),
                "-frames:v", "1", "-q:v", "3", str(thumb),
            ]
        )

        duration = _duration(str(out_path))
        flags = title_flags(card.get("title_options", [""])[0])
        if card.get("end_lines") == []:
            # Automatic pipeline output ships clean, content-only metadata.
            tags = [card["label"]] if card.get("label") else []
        else:
            tags = ["clipdesk", "missions", card.get("mode", "")]
        metadata = {
            "mission_id": card.get("id"),
            "question": card.get("question"),
            "title": card.get("title_options", [""])[0],
            "description": card.get("question") or card.get("hook_text") or "",
            "tags": tags,
            "layout": layout,
            "template": tpl.id,
            "caption_style": captions,
            "beats": [{"kind": b.kind, "src_start": round(b.src_start, 2),
                       "length": round(b.length, 2)} for b in beats],
            "duration_seconds": round(duration, 3),
            "result": result_value,
            "encoder": detect_encoder(),
            "title_flags": flags,
            "spoiler_flags": letterbox,
        }
        metadata_path = out_dir / "metadata.json"
        metadata_path.write_text(json.dumps(metadata, indent=2))

        return Result(
            out_path=str(out_path),
            thumb_path=str(thumb),
            srt_path=str(srt_path),
            metadata_path=str(metadata_path),
            duration=duration,
            layout=layout,
            flags=letterbox,
            template=tpl.id,
            beats=beats,
            words_abs=words,
        )


def render_short(
    input_path: str,
    card: dict,
    start: float,
    end: float,
    out_dir: str,
    result_value: str = "",
    template: str | None = None,
    llm=None,
    words_abs: list["Word"] | None = None,
    caption_style: str = "word",
    template_id: str | None = None,
    caption_override: list[dict] | None = None,
    language: str | None = None,
) -> Result:
    """Render a window of a recording into a finished 9:16 Short."""
    src = str(input_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    file_duration = _duration(src)
    win_start = max(0.0, start - WINDOW_BEFORE)
    win_end = min(file_duration, end + WINDOW_AFTER)
    if win_end - win_start < 5:
        raise ValueError(f"window {win_start:.1f}-{win_end:.1f}s is too short")

    payoff_end = min(win_end, end)
    with tempfile.TemporaryDirectory(prefix="clipdesk-") as tmp:
        tmp = Path(tmp)
        window = tmp / "window.mp4"
        _cut(src, str(window), win_start, win_end - win_start)
        if words_abs is None:
            words = transcribe(str(window))
            words_source = [Word(w.start + win_start, w.end + win_start, w.text) for w in words]
            unload()
        else:
            words_source = list(words_abs)
        words = [
            Word(w.start - win_start, w.end - win_start, w.text)
            for w in words_source
            if win_start <= (w.start + w.end) / 2 < win_end
        ]
        return _render_window(
            src, card, win_start, win_end, payoff_end, words, str(out_dir),
            result_value, template, llm, caption_style, template_id,
            caption_override, file_duration,
        )


def render_cut(
    cut_path: str,
    words_rel: list["Word"],
    card: dict,
    out_dir: str,
    result_value: str = "",
    template: str | None = None,
    llm=None,
    caption_style: str = "word",
    template_id: str | None = None,
    caption_override: list[dict] | None = None,
    language: str | None = None,
) -> Result:
    """Render an already-cut clip with its cached transcript.

    The pipeline cuts once, transcribes once, then renders from the cut: a
    re-render recomputes nothing. Silent clips are allowed (a music-only or
    cutscene window still gets a hook and an end card).
    """
    src = str(cut_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    file_duration = _duration(src)
    if file_duration < 1.0:
        raise ValueError(f"cut is too short ({file_duration:.1f}s)")
    return _render_window(
        src, card, 0.0, file_duration, file_duration,
        [Word(float(w.start), float(w.end), w.text) for w in words_rel],
        str(out_dir), result_value, template, llm, caption_style, template_id,
        caption_override, file_duration, allow_silent=True, preserve_story=True,
        language=language,
    )
