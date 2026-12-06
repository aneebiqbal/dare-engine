"""Scene-based scripts (round 4, contract #5): generation, honesty, quality,
backward compatibility and the per-scene studio actions. Model calls are
faked here; the real-model runs are in the round-4 E report."""
import importlib.util
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))
for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = importlib.util.spec_from_file_location(_name, _src)
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

from app import claims, intelligence, script_scenes, script_studio, scripts  # noqa: E402

TOPIC = {"name": "AI coding tools", "language": "en"}
CANDIDATE = {
    "title": "A cheap AI and an expensive AI get the same five bugs",
    "angle": "blind test", "audience": "developers", "promise": "know if paying more helps",
    "hook": "One of these AIs costs fifteen times more.",
    "humor_mechanism": "the creator keeps guessing wrong",
    "twist": "the scoreboard is revealed after the guess",
    "packaging": [
        {"title": "A cheap AI and an expensive AI get the same five bugs",
         "thumbnail": {"composition": "two robot faces, one price tag", "focal_point": "price tag",
                       "text": "WHICH ONE?", "curiosity": "price hidden"}},
        {"title": "Is the expensive AI model worth it for normal bugs?",
         "thumbnail": {"composition": "two receipts", "text": "15x PRICE"}},
    ],
    "concept": {"premise": "same bugs, two tiers", "demonstration": "paste bugs into both",
                "experiment_status": "PROPOSED_EXPERIMENT"},
}
RECORDS = [{"provider": "rss", "source_url": "https://stackoverflow.blog/2026/11/19/chaos",
            "title": "Chaos, then control: the maturity model most AI rollouts skip over",
            "summary": "Every engineering org has rolled out AI coding tools by now, but far "
                       "fewer have actually seen the outcomes they were hoping for.",
            "published_at": "2026-11-19T00:00:00+00:00"}]
PLAN = {"facts": [{"text": "Every engineering org has rolled out AI coding tools by now.",
                   "source_ids": ["e1"], "status": "SUPPORTED", "certainty": "CONFIRMED"}]}


def _scene_outline(n=6, pending=(5,)):
    stages = ["hook", "setup", "first_discovery", "escalation", "twist", "payoff"]
    return {
        "hook": "One of these AIs costs fifteen times more. Can you tell which?",
        "payoff": "A simple rule for when the expensive model is worth it.",
        "audience": "developers",
        "scenes": [{"purpose": stages[i % len(stages)], "point": f"Point {i}",
                    "show": f"Split screen {i}", "action": "Paste the bug",
                    "camera": "screen capture", "broll": [f"b-roll {i}"],
                    "edit": "jump cut", "sound_cue": "", "humor_cue": "wrong guess",
                    "transition": "smash cut", "duration_s": 50,
                    "fact_ids": ["f1"] if i == 1 else [],
                    "depends_on_real_result": (i + 1) in pending}
                   for i in range(n)],
        "used_fact_ids": ["f1"],
    }


LINE = "You can see both fixes sitting right next to each other here"  # 12 words


def _fake(outline, calls, prompts=None, line=LINE, extra_line=None, fail_after=None):
    def run_ai(user, page, kind, system, prompt, schema, model=None, durable=False):
        calls.append(kind)
        if prompts is not None:
            prompts.append((kind, system, prompt))
        if kind == "video_script":
            return outline, False
        if kind == "video_script_part":
            if fail_after is not None and calls.count("video_script_part") > fail_after:
                raise intelligence.RunBudgetSpent("deadline")
            asks = re.findall(r"scene (\d+): exactly (\d+) lines", prompt)
            out = []
            for n, k in asks:
                say = [f"{line} {n}x{j}." for j in range(int(k))]
                if extra_line and n == "2":
                    say.append(extra_line)
                out.append({"n": int(n), "say": say})
            return {"scenes": out}, False
        if kind == "production_package_fill":
            return None, True
        raise AssertionError(kind)
    return run_ai


# ------------------------------------------------------------ deterministic

def test_lines_are_short_contracted_and_split_at_natural_breaks():
    lines = script_scenes.to_lines(
        ["It is not what you think. Developers often had to manually generate unique "
         "file names to avoid conflicts, especially in busy environments where many "
         "processes run at once."])
    assert lines[0] == "It isn't what you think."
    assert all(script_scenes.words(x) <= script_scenes.MAX_LINE_WORDS for x in lines)
    assert " ".join(lines[1:]).startswith("Developers often had")


def test_contractions_leave_a_clause_end_alone():
    assert script_scenes.contract("That is what it is.") == "That's what it is."
    assert script_scenes.contract("Do not do that") == "Don't do that"


def test_invented_results_reactions_and_filler_are_removed_and_reported():
    scene = {"n": 4, "point": "compare the fixes",
             "say": ["Let's dive in!", "I tested it and it was twice as fast.",
                     "I was shocked.", "We'll run both on the same bug.", "Watch the tests."]}
    out, fixes = script_scenes.polish_scene(scene, language="en", outcome_supported=False)
    assert out["say"] == ["We'll run both on the same bug.", "Watch the tests."]
    kinds = {f["kind"] for f in fixes}
    assert {"filler", "invented_outcome", "invented_reaction"} <= kinds
    assert out["depends_on_real_result"] is True
    assert out["result_placeholder"].startswith("[AFTER RECORDING]")
    assert all(f["scene"] == 4 for f in fixes), "every removal names its scene"


def test_a_completed_experiment_may_state_its_result():
    scene = {"n": 2, "say": ["I tested it and it was twice as fast."]}
    out, fixes = script_scenes.polish_scene(scene, language="en", outcome_supported=True)
    assert out["say"] and not fixes and out["depends_on_real_result"] is False


def test_plan_durations_scale_to_the_five_minute_target_and_ends_are_fixed():
    scenes = script_scenes.normalise_plan(
        [{"purpose": "setup", "point": "a", "show": "x", "duration_s": 10},
         {"purpose": "reveal", "point": "b", "show": "y", "duration_s": 10},
         {"purpose": "intro", "point": "c", "show": "z"},
         {"purpose": "conclusion", "point": "d", "show": "w", "duration_s": 10}])
    assert scenes[0]["purpose"] == "hook" and scenes[-1]["purpose"] == "payoff"
    assert scenes[1]["purpose"] == "twist"
    assert 270 <= sum(s["duration_s"] for s in scenes) <= 330


def test_opening_variety_flags_a_repeated_stock_opener():
    hits = script_scenes.opening_repeats(
        "Have you ever wondered why your build is slow?",
        ["Have you ever tried the new CLI?", "Node 26 shipped a new flag."])
    assert hits and "same three words" in hits[0]["why"]
    assert not script_scenes.opening_repeats("Two AIs, five bugs, one price tag.",
                                             ["Have you ever tried the new CLI?"])


def test_quality_catches_essay_phrases_paragraphs_and_missing_show():
    script = {"title": "t", "hook": "h", "narrative": [{"beat": "a", "narration": "x"}],
              "scenes": [
                  {"n": 1, "purpose": "hook", "duration_s": 60, "show": "",
                   "action": "", "say": ["In this video, we'll delve into a game-changer."]},
                  {"n": 2, "purpose": "payoff", "duration_s": 60, "show": "screen",
                   "action": "type", "say": [" ".join(["word"] * 35) + "."]}]}
    report = script_scenes.quality(script)
    failed = set(report["failed"])
    assert {"ai_phrases", "no_paragraphs", "scene_completeness"} <= failed
    assert not report["passed"]
    phrases = next(c for c in report["checks"] if c["id"] == "ai_phrases")
    assert phrases["scenes"] == [1]


# ------------------------------------------------------------- generation

def test_scene_script_is_generated_with_narrative_kept_for_old_code(monkeypatch):
    calls = []
    monkeypatch.setattr(scripts, "run_ai", _fake(_scene_outline(), calls))
    script, error = scripts.generate_full_script(
        {"id": "u"}, TOPIC, CANDIDATE, RECORDS, None, PLAN, defer_package=True)
    assert error is None, error
    assert calls == ["video_script", "video_script_part", "video_script_part"]
    scenes = script["scenes"]
    assert len(scenes) == 6 == len(script["narrative"])
    for scene, beat in zip(scenes, script["narrative"]):
        assert beat["narration"] == " ".join(scene["say"])
        assert beat["visual"] == scene["show"]
        assert set(scene) >= {"n", "purpose", "duration_s", "say", "show", "action",
                              "camera", "broll", "edit", "sound_cue", "humor_cue",
                              "transition", "depends_on_real_result", "result_placeholder"}
    assert scenes[0]["say"][0] == "One of these AIs costs fifteen times more."
    assert scenes[4]["depends_on_real_result"] and scenes[4]["result_placeholder"]
    assert script["quality"]["version"] == script_scenes.QUALITY_VERSION
    assert script["structure"][1]["fact_ids"] == ["f1"]
    # The selected packaging is used as given, not left pending.
    assert script["alternative_titles"][0] == CANDIDATE["title"]
    assert "price tag" in script["thumbnail_concept"]
    assert "thumbnail_concept" not in script["package_pending"]
    assert "Scene 1: Paste the bug" in script["demo_requirements"]
    assert any("wait for your real result" in p for p in script["recording_prep"])


def test_scene_prompts_carry_persona_artifact_packaging_and_recent_openings(monkeypatch):
    calls, prompts = [], []
    monkeypatch.setattr(scripts, "run_ai", _fake(_scene_outline(), calls, prompts))
    monkeypatch.setattr(scripts, "persona_brief", lambda cid: {
        "narration_style": "short punchy lines", "humor_style": "dry asides",
        "language": "mixed", "provenance": {"humor_style": "inferred"}})
    monkeypatch.setattr(scripts, "recent_openings",
                        lambda cid, limit=8: ["Have you ever tried the new CLI?"])
    script, error = scripts.generate_full_script(
        {"id": "u"}, {**TOPIC, "channel_id": "c1"}, CANDIDATE, RECORDS, None, PLAN,
        defer_package=True)
    assert error is None, error
    outline_prompt = prompts[0][2]
    assert scripts.OUTLINE_INSTRUCTION in outline_prompt
    assert "Humor style (inferred, a hint): dry asides" in outline_prompt
    assert "Humor mechanism: the creator keeps guessing wrong" in outline_prompt
    assert "WHICH ONE?" in outline_prompt and "must deliver exactly this promise" in outline_prompt
    assert "Have you ever tried the new CLI?" in outline_prompt
    assert "Urdu-English mix" in outline_prompt
    part_prompt = prompts[1][2]
    assert "Creator voice: short punchy lines | dry asides" in part_prompt
    assert "RESULT PENDING" in prompts[2][2], "scene 5 waits for the real result"
    assert script["language"] == "mixed"
    # Contractions are an English rule only.
    assert script["quality"]["stats"]["lines"] > 0


def test_an_invented_result_in_the_lines_is_moved_out_and_shown(monkeypatch):
    calls = []
    monkeypatch.setattr(scripts, "run_ai", _fake(
        _scene_outline(pending=()), calls, extra_line="I tested both and the cheap one won."))
    script, error = scripts.generate_full_script(
        {"id": "u"}, TOPIC, CANDIDATE, RECORDS, None, PLAN, defer_package=True)
    assert error is None, error
    fix = next(f for f in script["honesty_fixes"] if f["kind"] == "invented_outcome")
    assert fix["scene"] == 2 and fix["action"] == "moved_to_result_placeholder"
    assert script["scenes"][1]["depends_on_real_result"] is True
    assert "cheap one won" not in script["narrative"][1]["narration"]


def test_interrupted_scene_script_resumes_without_rewriting_written_scenes(monkeypatch):
    calls, progress = [], {}
    monkeypatch.setattr(scripts, "run_ai", _fake(_scene_outline(), calls, fail_after=1))
    with pytest.raises(intelligence.RunBudgetSpent):
        scripts.generate_full_script({"id": "u"}, TOPIC, CANDIDATE, RECORDS, None, PLAN,
                                     defer_package=True, progress=progress)
    assert progress["outline"]["scenes"]
    assert sum(1 for s in progress["beats"] if s.get("say")) == 3
    calls2 = []
    monkeypatch.setattr(scripts, "run_ai", _fake({"scenes": []}, calls2))
    script, error = scripts.generate_full_script(
        {"id": "u"}, TOPIC, CANDIDATE, RECORDS, None, PLAN, defer_package=True,
        resume={"outline": progress["outline"], "beats": progress["beats"]})
    assert error is None, error
    assert calls2 == ["video_script_part"], "no new plan; one call for the 3 missing scenes"
    assert "resumed" in script["repaired_sections"]


def test_a_short_scene_script_is_topped_up_once_then_fails_with_the_reason(monkeypatch):
    calls = []
    monkeypatch.setattr(scripts, "run_ai", _fake(_scene_outline(), calls, line="Short line"))
    script, error = scripts.generate_full_script(
        {"id": "u"}, TOPIC, CANDIDATE, RECORDS, None, PLAN, defer_package=True)
    assert script is None
    assert "spoken words" in error and str(scripts.SCRIPT_MIN_WORDS) in error
    assert calls.count("video_script_part") == 3, "two parts plus exactly one top-up"


def test_scenes_off_restores_the_beat_instruction(monkeypatch):
    prompts = []
    monkeypatch.setenv("SCRIPT_SCENES", "0")
    monkeypatch.setattr(scripts, "run_ai", _fake(_scene_outline(), [], prompts))
    scripts.generate_full_script({"id": "u"}, TOPIC, CANDIDATE, RECORDS, None, PLAN,
                                 defer_package=True)
    assert scripts.LEGACY_OUTLINE_INSTRUCTION in prompts[0][2]


# --------------------------------------------- claims cover the new scenes

def test_claim_review_covers_scene_lines_and_maps_them_to_scenes(monkeypatch):
    calls = []
    factual = "Every engineering org has rolled out AI coding tools by now."
    monkeypatch.setattr(scripts, "run_ai", _fake(
        _scene_outline(pending=()), calls,
        extra_line="Google shipped Gemini 9 to every developer in March 2026."))
    script, error = scripts.generate_full_script(
        {"id": "u"}, TOPIC, CANDIDATE, RECORDS, None, PLAN, defer_package=True)
    assert error is None, error
    script["scenes"][2]["say"].append(factual)
    script["narrative"][2]["narration"] += " " + factual
    review = claims.review_script(script, scripts._labelled(RECORDS),
                                  topic_name=TOPIC["name"], concept=CANDIDATE["concept"],
                                  plan=PLAN)
    rows = {c["sentence"]: c for c in review["claims"]}
    flagged = rows["Google shipped Gemini 9 to every developer in March 2026."]
    assert flagged["status"] in claims.BLOCKING_STATUSES, "flagged, not dropped"
    grouped = script_scenes.claims_by_scene(review["claims"])
    assert any(c["sentence"].startswith("Google") for c in grouped[2])
    assert any(c["sentence"] == factual for c in grouped[3])


# ---------------------------------------------------- legacy scripts, edits

def test_a_pre_scene_script_is_shown_as_derived_scenes():
    legacy = {"hook": "h", "narrative": [
        {"beat": "Introduction", "narration": "One. Two is here.", "visual": "slide"},
        {"beat": "Problem", "narration": "Three.", "visual": "chart"}]}
    scenes, derived = script_scenes.current_scenes(legacy)
    assert derived and scenes[0]["say"] == ["One.", "Two is here."]
    assert scenes[0]["show"] == "slide" and scenes[1]["purpose"] == "payoff"


def test_a_beat_edited_in_the_old_editor_resyncs_its_scene():
    script = {"narrative": [{"beat": "1. Hook", "narration": "New words here."}],
              "scenes": [{"n": 1, "purpose": "hook", "say": ["Old words."], "show": "x"}]}
    scenes, derived = script_scenes.current_scenes(script)
    assert not derived and scenes[0]["say"] == ["New words here."]
    assert scenes[0]["edited_in_beat_editor"]


class _Tracker:
    job_id = None

    def expect(self, *a, **k):
        pass

    def resolve(self):
        return None


def _idea_with_scenes(monkeypatch):
    calls = []
    monkeypatch.setattr(scripts, "run_ai", _fake(_scene_outline(), calls))
    script, error = scripts.generate_full_script(
        {"id": "u"}, TOPIC, CANDIDATE, RECORDS, None, PLAN, defer_package=True)
    assert error is None
    return {"id": "i1", "title": CANDIDATE["title"], "script": script, "claims": [],
            "concept": CANDIDATE["concept"], "current_version": 1, "channel_id": None}


def _ctx():
    return {"topic": TOPIC, "facts": [], "covered": [r["summary"] for r in RECORDS],
            "outcome_supported": False, "records": RECORDS, "labelled": RECORDS}


def test_rewrite_scene_stores_a_new_version_touching_only_that_scene(monkeypatch):
    idea = _idea_with_scenes(monkeypatch)
    stored = {}

    def fake_store(idea_, script, user_id, note, extra_sql=None):
        stored.update(script=script, note=note)
        return 2

    monkeypatch.setattr(script_studio, "_store", fake_store)
    monkeypatch.setattr(script_studio, "run_ai", lambda *a, **k: ({"say": [
        "Okay, sticky notes on both logos.", "No peeking, me included.",
        "I was shocked by the winner.", "Bug one goes into both tools."]}, False))
    result = script_studio.rewrite_scene({"id": "u"}, idea, {"scene_index": 1},
                                         _ctx(), _Tracker(), 10 ** 12)
    new = stored["script"]
    assert result["version"] == 2 and stored["note"] == "studio: rewrote scene 2"
    assert new["scenes"][1]["say"] == ["Okay, sticky notes on both logos.",
                                       "No peeking, me included.", "Bug one goes into both tools."]
    assert new["narrative"][1]["narration"] == " ".join(new["scenes"][1]["say"])
    assert new["scenes"][0] == idea["script"]["scenes"][0], "other scenes untouched"
    assert new["scenes"][1]["show"] == idea["script"]["scenes"][1]["show"]
    assert any(d["text"] == "I was shocked by the winner." for d in result["dropped"])


def test_simplify_scene_changes_directions_not_lines(monkeypatch):
    idea = _idea_with_scenes(monkeypatch)
    stored = {}
    monkeypatch.setattr(script_studio, "_store",
                        lambda i, s, u, n, e=None: stored.update(script=s) or 3)
    monkeypatch.setattr(script_studio, "run_ai", lambda *a, **k: ({
        "show": "Laptop screen with both tools side by side", "action": "Paste the bug",
        "camera": "Screen capture only", "broll": ["close-up of keyboard", "extra"],
        "edit": "", "sound_cue": "", "humor_cue": "", "transition": "cut"}, False))
    result = script_studio.simplify_scene({"id": "u"}, idea, {"scene_index": 2},
                                          _ctx(), _Tracker(), 10 ** 12)
    scene = stored["script"]["scenes"][2]
    assert scene["camera"] == "Screen capture only" and scene["broll"] == ["close-up of keyboard"]
    assert scene["say"] == idea["script"]["scenes"][2]["say"]
    assert result["version"] == 3
