"""Hand-constructed contract-#5 scripts for the recording workspace and PDF
tests (agent I, round 4). Not model output; no result is asserted."""
from __future__ import annotations

import copy
import json
import pathlib

FIXTURE = pathlib.Path(__file__).resolve().parents[1] / "fixtures" / "r4i_scene_script.json"


def idea_from_fixture(**overrides) -> dict:
    data = json.loads(FIXTURE.read_text())
    idea = {
        "id": "00000000-0000-4000-8000-000000000101",
        "run_id": None, "topic_id": None, "current_version": 2,
        "title": data["title"], "language": data["language"], "platform": data["platform"],
        "audience": data["concept"]["target_audience"],
        "promise": data["concept"]["viewer_payoff"],
        "why_now": "AI editors added one-prompt editing this year; creators are asking whether to trust it.",
        "hook": data["script"]["hook"],
        "sources": ["https://example.test/ai-editor-release-notes"],
        "concept": data["concept"], "script": data["script"],
        "claims": [], "qualification": {}, "editorial": {}, "angles": [],
        "status": "approved", "checklist": {},
        "versions": [{"version": 1}, {"version": 2}],
    }
    idea.update(overrides)
    return idea


URDU_SCENES = [
    {"n": 1, "purpose": "آغاز — اصول", "duration_s": 12,
     "say": ["میں نے AI editor کو اپنی raw footage دی۔", "اور صرف ایک اصول۔", "اسے مزاحیہ بناؤ۔"],
     "show": "کیمرے کی طرف بات، پیچھے timeline نظر آئے", "action": "MAKE IT FUNNY والا sticky note دکھائیں",
     "camera": "Medium close-up", "broll": ["sticky note کا close-up"], "edit": "'مزاحیہ' پر hard cut",
     "sound_cue": "record-scratch", "humor_cue": "", "transition": "smash cut",
     "depends_on_real_result": False, "result_placeholder": ""},
    {"n": 2, "purpose": "Rules — قواعد", "duration_s": 20,
     "say": ["Same ten minutes of footage.", "دونوں کے لیے ایک ہی music library۔", "AI کو ایک جملہ ملا، مجھے ایک شام۔"],
     "show": "Screen recording: دونوں project folders", "action": "Drag the same folder into both projects",
     "camera": "Screen capture 1080p", "broll": [], "edit": "ہر اصول پر split screen",
     "sound_cue": "tick", "humor_cue": "", "transition": "wipe",
     "depends_on_real_result": False, "result_placeholder": ""},
    {"n": 3, "purpose": "نتیجہ", "duration_s": 20,
     "say": ["یہ رہا وہ cut جس پر سب سے زیادہ ہنسی آئی۔"],
     "show": "Result card", "action": "Labels ظاہر کریں", "camera": "Medium close-up",
     "broll": ["result card"], "edit": "Result card پر 3 سیکنڈ رکیں", "sound_cue": "applause",
     "humor_cue": "", "transition": "",
     "depends_on_real_result": True, "result_placeholder": "[اپنے test group کا اصل نتیجہ یہاں ریکارڈ کریں]"},
]


def urdu_idea() -> dict:
    """Mixed Urdu + English script (Urdu lines with English technical terms)."""
    idea = idea_from_fixture()
    idea = copy.deepcopy(idea)
    idea["language"] = "ur"
    idea["title"] = "میں نے AI کو اپنی footage دی اور کہا: اسے مزاحیہ بناؤ"
    script = idea["script"]
    script["hook"] = "میں نے AI editor کو اپنی raw footage دی، اور صرف ایک اصول۔"
    script["payoff"] = "Comments میں بتائیں کہ آپ کے خیال میں کون سا cut میرا تھا۔"
    script["scenes"] = copy.deepcopy(URDU_SCENES)
    script["narrative"] = [
        {"beat": s["purpose"], "narration": " ".join(s["say"]), "visual": s["show"],
         "duration_seconds": s["duration_s"]} for s in URDU_SCENES
    ]
    script["publishing_description"] = ("میں نے AI editor کو اپنی raw footage دی اور ایک اصول: "
                                        "اسے مزاحیہ بناؤ۔ دونوں cuts دیکھیں اور اندازہ لگائیں کون سا میرا ہے۔")
    script["shorts"] = [{"title": "AI نے مذاق edit کرنے کی کوشش کی",
                         "hook": "میں نے AI سے کہا اسے مزاحیہ بناؤ۔",
                         "from_beat": "آغاز — اصول",
                         "script": "میں نے AI editor کو اپنی raw footage دی۔ اور صرف ایک اصول۔"}]
    return idea
