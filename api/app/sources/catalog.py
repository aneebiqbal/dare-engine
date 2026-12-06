"""Where each subject's audience talks, by subject.

A deterministic, editable map from a topic workspace ("Video editing", "AI",
"Programming", "Tech experiments" ...) to the free, permitted places where its
audience asks for help:

    se_sites   Stack Exchange sites (api.stackexchange.com ``site`` names)
    repos      GitHub repositories of the subject's tools whose issue tracker
               is on GitHub (searched for reported problems)
    feeds      community forum / official RSS-Atom feeds. Every URL answered
               with dated items and was allowed by its robots.txt when added
               (2026-12-04); robots.txt is checked again at fetch time
               (``sources.feeds``). Search endpoints (``/search.rss``) are
               disallowed by Discourse robots files and are never used.
    tools      tool names the audience uses (query terms and "who" hints)
    paid_tools tools with a subscription or licence price, mapped to an
               accessible alternative named in the same row (query terms
               for the "expensive tool" lens; not a recommendation)

Excluded on purpose: Reddit's RSS (robots.txt disallows it; Reddit is reached
only through the official API or SocialCrawl), the Blackmagic forum feed
(robots.txt disallows it, HTTP 403), forums whose robots.txt disallows the
feed (forum.obsidian.md, forum.cursor.com, community.home-assistant.io,
forum.level1techs.com at the time of writing) and Hacker News (owner decision).
"""
from __future__ import annotations

import re

SUBJECTS: dict[str, dict] = {
    "video_editing": {
        "label": "video editing",
        "match": ("video editing", "video editor", "editing video", "edit video",
                  "edit videos", "premiere", "davinci", "resolve", "final cut",
                  "capcut", "kdenlive", "shotcut", "after effects", "color grading",
                  "colour grading", "b-roll", "video production", "post production",
                  "post-production", "youtube editing"),
        "se_sites": ("video", "superuser"),
        "repos": ("mltframework/shotcut", "obsproject/obs-studio",
                  "OpenShot/openshot-qt", "mifi/lossless-cut", "HandBrake/HandBrake"),
        "feeds": ("https://forum.shotcut.org/latest.rss",
                  "https://forum.shotcut.org/top.rss",
                  "https://discuss.kde.org/tag/kdenlive.rss",
                  "https://obsproject.com/forum/forums/-/index.rss"),
        "tools": ("Premiere Pro", "DaVinci Resolve", "Final Cut Pro", "CapCut",
                  "Kdenlive", "Shotcut", "OpenShot", "After Effects", "FFmpeg",
                  "HandBrake", "LosslessCut", "OBS", "iMovie", "Descript"),
        "paid_tools": {"Premiere Pro": "DaVinci Resolve", "After Effects": "Blender",
                       "Final Cut Pro": "DaVinci Resolve", "Descript": "Kdenlive"},
        "audience": "people who edit their own videos",
    },
    "ai": {
        "label": "AI tools",
        "match": ("ai", "artificial intelligence", "llm", "llms", "chatgpt", "gpt",
                  "stable diffusion", "comfyui", "machine learning", "local ai",
                  "ollama", "ai tools", "generative ai", "genai", "prompt"),
        "se_sites": ("genai", "ai", "datascience"),
        "repos": ("ollama/ollama", "comfyanonymous/ComfyUI", "open-webui/open-webui",
                  "ggml-org/llama.cpp"),
        "feeds": ("https://discuss.huggingface.co/latest.rss",
                  "https://community.openai.com/latest.rss",
                  "https://forum.comfy.org/latest.rss"),
        "tools": ("ChatGPT", "Claude", "Gemini", "Ollama", "ComfyUI", "Stable Diffusion",
                  "Midjourney", "LM Studio", "llama.cpp", "Copilot"),
        "paid_tools": {"Midjourney": "Stable Diffusion", "ChatGPT Plus": "Ollama"},
        "audience": "people trying to get real work out of AI tools",
    },
    "programming": {
        "label": "programming",
        "match": ("programming", "coding", "developer", "software engineering",
                  "software engineer", "python", "javascript", "typescript", "rust",
                  "web development", "code"),
        "se_sites": ("stackoverflow", "softwareengineering", "codereview"),
        "repos": ("microsoft/vscode", "astral-sh/uv", "zed-industries/zed"),
        "feeds": ("https://discuss.python.org/latest.rss",
                  "https://users.rust-lang.org/latest.rss"),
        "tools": ("VS Code", "Git", "Python", "JavaScript", "Docker", "GitHub Copilot",
                  "Cursor", "Neovim"),
        "paid_tools": {"GitHub Copilot": "Continue", "JetBrains": "VS Code"},
        "audience": "people learning or working in software",
    },
    "tech_experiments": {
        "label": "tech experiments",
        "match": ("tech experiment", "tech experiments", "experiment", "experiments",
                  "gadget", "gadgets", "raspberry pi", "arduino", "diy electronics",
                  "maker", "hardware hack", "hack"),
        "se_sites": ("raspberrypi", "arduino", "electronics"),
        "repos": (),
        "feeds": ("https://forum.arduino.cc/latest.rss",),
        "tools": ("Raspberry Pi", "Arduino", "ESP32", "3D printer", "Home Assistant"),
        "paid_tools": {},
        "audience": "tinkerers building small tech projects",
    },
    "productivity": {
        "label": "productivity",
        "match": ("productivity", "workflow", "note taking", "notes", "automation",
                  "automate", "spreadsheet", "excel", "notion"),
        "se_sites": ("superuser", "webapps"),
        "repos": ("n8n-io/n8n",),
        "feeds": (),
        "tools": ("Excel", "Notion", "Google Sheets", "Zapier", "n8n", "Obsidian"),
        "paid_tools": {"Zapier": "n8n", "Notion": "Obsidian"},
        "audience": "people trying to save time on repetitive computer work",
    },
    "gaming_tech": {
        "label": "gaming tech",
        "match": ("gaming tech", "gaming", "game", "games", "gpu", "streaming setup",
                  "game dev", "gamedev", "pc build"),
        "se_sites": ("gaming", "gamedev", "superuser"),
        "repos": ("obsproject/obs-studio",),
        "feeds": ("https://obsproject.com/forum/forums/-/index.rss",),
        "tools": ("OBS", "Steam", "Unity", "Unreal Engine", "Godot", "NVIDIA"),
        "paid_tools": {"Unity": "Godot"},
        "audience": "players and streamers tuning their setup",
    },
    "creative_tools": {
        "label": "creative tools",
        "match": ("creative tools", "design", "graphic design", "photo editing",
                  "photoshop", "blender", "3d", "illustration", "gimp", "krita"),
        "se_sites": ("graphicdesign", "photo", "blender"),
        "repos": (),
        "feeds": ("https://blenderartists.org/latest.rss",
                  "https://discuss.pixls.us/latest.rss"),
        "tools": ("Photoshop", "Blender", "GIMP", "Krita", "Figma", "Canva",
                  "Affinity", "Lightroom", "darktable"),
        "paid_tools": {"Photoshop": "GIMP", "Lightroom": "darktable",
                       "Illustrator": "Inkscape"},
        "audience": "people making images, designs and 3D work",
    },
}

DEFAULT_SUBJECT = {
    "label": "", "match": (), "se_sites": ("superuser",), "repos": (), "feeds": (),
    "tools": (), "paid_tools": {}, "audience": "",
}


def _hay(*texts: str) -> str:
    return " " + " ".join(t for t in texts if t).lower() + " "


def subjects_for(*texts: str, limit: int = 2) -> list[str]:
    """Subject keys whose match words appear in the text, strongest first.

    Whole-word matches only ("ai" does not match "said"). Ties keep the
    catalog order, so the result is deterministic."""
    hay = _hay(*texts)
    scored: list[tuple[int, int, str]] = []
    for order, (key, spec) in enumerate(SUBJECTS.items()):
        hits = 0
        for word in spec["match"]:
            if re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", hay):
                # A multi-word phrase is a stronger signal than one short word.
                hits += 2 if " " in word else 1
        if hits:
            scored.append((-hits, order, key))
    scored.sort()
    return [key for _, _, key in scored[: max(0, int(limit))]]


def merged(*texts: str) -> dict:
    """One profile for the topic: the union of its matched subjects (first
    subject first), or the default profile when nothing matches."""
    keys = subjects_for(*texts)
    if not keys:
        return {**DEFAULT_SUBJECT, "subjects": []}
    out: dict = {"subjects": keys, "label": SUBJECTS[keys[0]]["label"],
                 "audience": SUBJECTS[keys[0]]["audience"]}
    for field in ("se_sites", "repos", "feeds", "tools"):
        seen: list[str] = []
        for key in keys:
            for value in SUBJECTS[key][field]:
                if value not in seen:
                    seen.append(value)
        out[field] = tuple(seen)
    paid: dict[str, str] = {}
    for key in keys:
        for tool, alt in SUBJECTS[key]["paid_tools"].items():
            paid.setdefault(tool, alt)
    out["paid_tools"] = paid
    out["match"] = tuple(w for key in keys for w in SUBJECTS[key]["match"])
    return out


def tools_in(text: str, profile: dict) -> list[str]:
    """Tool names of the profile that the text names (case-insensitive)."""
    hay = _hay(text)
    found = []
    for tool in profile.get("tools") or ():
        if re.search(rf"(?<![a-z0-9]){re.escape(tool.lower())}(?![a-z0-9])", hay):
            found.append(tool)
    return found
