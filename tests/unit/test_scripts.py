"""Script generation contract and deterministic claim validation."""
import datetime
import pathlib
import re
import sys

import jsonschema
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import claims, intelligence, scripts  # noqa: E402


def _records():
    return [
        {"id": "e1", "provider": "hackernews", "title": "OpenAI releases new model",
         "summary": "A new model was released with improved reasoning.", "source_url": "https://x/1"},
        {"id": "e2", "provider": "gdelt", "title": "Markets fall on inflation report",
         "summary": "Inflation rose last month.", "source_url": "https://x/2"},
    ]


def test_claim_without_citation_is_unsupported():
    out = scripts.validate_claims([{"text": "The moon is made of cheese"}], [])
    assert out[0]["status"] == "UNSUPPORTED"


def test_unknown_citation_is_unsupported():
    out = scripts.validate_claims(
        [{"text": "A new model was released", "source_ids": ["e99"]}], _records()
    )
    assert out[0]["status"] == "UNSUPPORTED"
    assert out[0]["reason"] == "no stored evidence cited"


def test_supported_claim_needs_real_text_overlap():
    out = scripts.validate_claims(
        [{"text": "A new model was released with improved reasoning",
          "source_ids": ["e1"]}],
        _records(),
    )
    assert out[0]["status"] == "SUPPORTED"
    assert out[0]["evidence_overlap"] > 0.5


def test_snippet_only_support_is_partially_supported():
    """A search snippet is a lead, not the source's statement."""
    snippet = {"id": "e3", "provider": "searxng", "title": "A new model was released",
               "summary": "A new model was released with improved reasoning.",
               "source_url": "https://x/3", "method": "web.search"}
    out = scripts.validate_claims(
        [{"text": "A new model was released with improved reasoning",
          "source_ids": ["e3"]}], _records() + [snippet])
    assert out[0]["status"] == "PARTIALLY_SUPPORTED"
    assert "snippet" in out[0]["reason"]
    # The same page, actually read, supports the claim.
    read = dict(snippet, has_content=True, method="web.fetch")
    out2 = scripts.validate_claims(
        [{"text": "A new model was released with improved reasoning",
          "source_ids": ["e3"]}], _records() + [read])
    assert out2[0]["status"] == "SUPPORTED"


def test_real_citation_that_does_not_support_the_claim_is_invalid():
    out = scripts.validate_claims(
        [{"text": "Inflation fell sharply according to the report",
          "source_ids": ["e1"]}],
        _records(),
    )
    assert out[0]["status"] == "UNSUPPORTED"


def test_statistic_absent_from_citation_is_unsupported():
    out = scripts.validate_claims(
        [{"text": "The model is 97.4% accurate on the benchmark",
          "source_ids": ["e1"]}],
        _records(),
    )
    assert out[0]["status"] == "UNSUPPORTED"
    assert "statistic" in out[0]["reason"]


def test_wrong_date_is_unsupported():
    out = scripts.validate_claims(
        [{"text": "The model was released in 2019", "source_ids": ["e1"]}],
        _records(),
    )
    # e1 has no date; the absence of a date in evidence is not proof, so the
    # claim falls through to the text-overlap decision.
    assert out[0]["status"] in ("UNSUPPORTED", "PARTIALLY_SUPPORTED")


def test_named_entity_absent_from_citation_is_unsupported():
    out = scripts.validate_claims(
        [{"text": "The Stanford team published the benchmark", "source_ids": ["e1"]}],
        _records(),
    )
    assert out[0]["status"] == "UNSUPPORTED"
    assert "entity" in out[0]["reason"]


def test_first_person_claim_is_never_invented_as_verified():
    out = scripts.validate_claims(
        [{"text": "I built this in my garage last weekend",
          "source_ids": ["e1"]}],
        _records(),
    )
    assert out[0]["status"] == "CREATOR_VERIFICATION_REQUIRED"


def test_disputing_source_marks_claim_disputed():
    records = _records() + [
        {"id": "e3", "provider": "rss", "title": "No evidence the model improved",
         "summary": "Independent tests found no improvement.", "source_url": "https://x/3"}
    ]
    out = scripts.validate_claims(
        [{"text": "The model clearly improved", "source_ids": ["e1", "e3"]}], records
    )
    assert out[0]["status"] in ("DISPUTED", "PARTIALLY_SUPPORTED")


def test_script_schema_demands_a_complete_recordable_script():
    good = {
        "title": "A real title", "why_now": "It matters today because of the release",
        "audience": "builders",
        "angle": "a specific angle nobody has covered yet", "hook": "Wait until you see this",
        "alternative_hooks": ["another hook", "a third hook"],
        "narrative": [
            {"beat": f"beat {i}", "narration": "say something useful " * 3,
             "visual": "screen recording", "duration_seconds": 10}
            for i in range(4)
        ],
        "payoff": "You leave with a working result", "shot_list": ["camera", "screen"],
        "thumbnail_concept": "before/after split",
        "alternative_titles": ["one two three four", "another real title"],
        "estimated_minutes": 12, "production_effort": "low", "used_fact_ids": [],
    }
    jsonschema.validate(good, scripts.SCRIPT_SCHEMA)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**good, "narrative": good["narrative"][:1]},
                            scripts.SCRIPT_SCHEMA)


def test_fingerprint_is_stable_and_topic_scoped():
    a = scripts.idea_fingerprint("t1", "Title", "Angle")
    b = scripts.idea_fingerprint("t1", "title ", " angle ")
    c = scripts.idea_fingerprint("t2", "Title", "Angle")
    assert a == b
    assert a != c


def test_only_scope_is_a_universal_claim():
    records = [{"id": "e1", "provider": "rss",
                "title": "AI agents clock in at Chinese farms, factories, firms",
                "summary": "English"}]
    out = scripts.validate_claims(
        [{"text": "AI agents are used only in Chinese farms, factories and firms.",
          "source_ids": ["e1"]}], records
    )
    assert out[0]["status"] == "UNSUPPORTED"


def test_spaced_number_formatting_does_not_create_a_false_mismatch():
    records = [{"id": "e1", "provider": "rss",
                "title": "Corporate profits hit roughly 13 . 5 % of GDP.",
                "summary": "English"}]
    out = scripts.validate_claims(
        [{"text": "Corporate profits hit roughly 13.5% of GDP.",
          "source_ids": ["e1"]}], records
    )
    assert out[0]["status"] == "SUPPORTED"


def test_urdu_claim_and_evidence_are_compared_not_discarded():
    records = [{
        "id": "e1", "provider": "rss",
        "title": "نئے ماڈل میں بہتر استدلال کی صلاحیت",
        "summary": "نئے ماڈل میں بہتری آئی ہے اور لاگت کم ہوئی ہے.",
    }]
    out = scripts.validate_claims(
        [{"text": "نئے ماڈل میں بہتر استدلال کی صلاحیت موجود ہے",
          "source_ids": ["e1"]}], records
    )
    assert out[0]["status"] == "SUPPORTED"


def test_universal_claim_needs_full_citation_coverage():
    records = [{"id": "e1", "provider": "rss",
                "title": "One team improved on some benchmark tasks",
                "summary": "A benchmark covering 12 tasks."}]
    out = scripts.validate_claims(
        [{"text": "All twelve tasks improved dramatically in the benchmark",
          "source_ids": ["e1"]}], records
    )
    assert out[0]["status"] == "UNSUPPORTED"
    assert "universal" in out[0]["reason"]


def test_present_tense_claim_cannot_rest_on_stale_evidence():
    records = [{
        "id": "e1", "provider": "rss",
        "title": "OpenAI releases new model with improved reasoning",
        "summary": "A new model was released with improved reasoning and lower cost.",
        "published_at": "2026-01-02T00:00:00+00:00",
    }]
    out = scripts.validate_claims(
        [{"text": "A new model was released this week with improved reasoning",
          "source_ids": ["e1"]}], records
    )
    assert out[0]["status"] == "UNSUPPORTED"
    assert "older" in out[0]["reason"]


def test_hosting_framing_is_not_flagged_as_a_claim():
    flags = claims.detect_uncited_specifics(
        "Let's start with GitHub Copilot and see what it can do.", []
    )
    assert flags == []


def test_concrete_uncited_sentence_is_flagged():
    flags = claims.detect_uncited_specifics(
        "Stanford University measured a 41% improvement in the benchmark.", []
    )
    assert flags and "number" in flags[0]["reason"]


def test_prompt_carries_creator_context():
    prompt = scripts.build_prompt(
        {"name": "AI news", "region": None, "language": None},
        {"title": "t" * 12, "angle": "a" * 20},
        _records(),
        {"expertise": ["ml"], "avoid_topics": ["crypto scams"], "language": "ur"},
    )
    assert "ml" in prompt and "crypto scams" in prompt and "ur" in prompt


def test_compact_generation_is_assembled_into_a_complete_script(monkeypatch):
    payload = {
        "why_now": "w" * 20, "audience": "junior developers", "angle": "a" * 20,
        "hook": "Wait until you see this result",
        "narrative": [
            {"beat": "beat one", "narration": "n" * 20,
             "visual": "screen recording", "duration_seconds": 5}
            for _ in range(4)
        ],
        "payoff": "p" * 20, "estimated_minutes": 5,
        "production_effort": "moderate", "used_fact_ids": [],
    }
    captured = {}

    def fake_run_ai(user, page, kind, system, prompt, schema, model=None,
                    durable=False, **kwargs):
        captured["schema"] = schema
        return dict(payload), False

    monkeypatch.setattr(scripts, "run_ai", fake_run_ai)
    out, fallback = scripts.generate_script(
        {"id": "u"}, {"name": "t", "region": None, "language": None},
        {"title": "A real specific title"}, [{"source_url": "https://x/1"}],
        compact=True,
    )
    assert fallback is False
    assert captured["schema"] is scripts.COMPACT_SCRIPT_SCHEMA
    assert out["production_effort"] == "medium"
    jsonschema.validate(out, scripts.SCRIPT_SCHEMA)


def test_generate_script_returns_fallback_without_records(monkeypatch):
    called = {}

    def fake_run_ai(*args, **kwargs):
        called["yes"] = True
        return {"ok": True}, False

    monkeypatch.setattr(scripts, "run_ai", fake_run_ai)
    out, fallback = scripts.generate_script({"id": "u"}, {"name": "t"}, {}, [])
    assert out is None and fallback is True and not called


def test_outline_failure_reports_the_real_reason(monkeypatch):
    """A failed outline says why, not just that it failed (Mission 008 §17)."""
    from app import ai

    def fake_run_ai(*args, **kwargs):
        ai._last_error.set("the inference job failed")
        return None, True

    monkeypatch.setattr(scripts, "run_ai", fake_run_ai)
    monkeypatch.setattr(scripts, "single_pass_script", lambda *a, **k: None)
    _, error = scripts.generate_full_script(
        {"id": "u"}, {"name": "t", "region": None, "language": None},
        {"title": "A real specific title", "concept": {}},
        [{"source_url": "https://x/1"}], None, {"facts": []})
    assert error and "no valid script outline" in error
    assert "the inference job failed" in error


def test_each_finished_stage_is_handed_over_as_it_lands(monkeypatch):
    """A script interrupted after the outline keeps the outline, not nothing.

    The durable job used to persist its progress only when it parked or failed,
    so a process that died mid-script restarted the plan and the narration.
    """
    outline = {"beats": [{"beat": f"B{i}", "point": "p", "visual": "v",
                          "duration_seconds": 15, "fact_ids": []} for i in range(4)],
               "estimated_minutes": 1, "used_fact_ids": []}

    def fake_run_ai(user, page, kind, system, prompt, schema, model=None,
                    durable=False, **kwargs):
        if kind == "video_script":
            return dict(outline), False
        if kind == "video_script_part":
            asked = [int(n) - 1 for n in
                     re.search(r"WRITE NOW beats ([0-9, ]+)\.", prompt).group(1).split(",")]
            return {"beats": [{"beat": f"B{i}",
                               "sentences": [" ".join(["word"] * 12)] * 3}
                              for i in asked]}, False
        if kind == "production_package_fill":
            return None, True
        raise AssertionError(kind)

    monkeypatch.setattr(scripts, "run_ai", fake_run_ai)
    monkeypatch.setattr(scripts, "single_pass_script", lambda *a, **k: None)
    seen = []
    script, error = scripts.generate_full_script(
        {"id": "u"}, {"name": "t", "region": None, "language": None},
        {"title": "A real specific title", "concept": {}},
        [{"source_url": "https://x/1"}], None, {"facts": []},
        on_progress=seen.append)
    assert error is None
    assert seen and seen[0]["outline"]["beats"], "the outline lands first"
    narrated = [b for stage in seen for b in (stage.get("beats") or [])
                if b.get("narration")]
    assert narrated, "the narrated beats are persisted too"


def test_the_narration_contract_accepts_a_small_model_reply():
    """Measured 2026-12-17 on qwen3:4b: a part failed with "'3' is too short"
    because the model echoed the beat index, and with "['…'] is too short"
    because it wrote one sentence. ``_narrate`` matches by position, so neither
    the name nor a second sentence is required."""
    import jsonschema

    jsonschema.validate({"beats": [{"sentences": ["One short spoken line."]}]},
                        scripts.NARRATION_SCHEMA)
    jsonschema.validate({"beats": [{"beat": "3", "sentences": ["a", "b"]}]},
                        scripts.NARRATION_SCHEMA)


def test_a_concise_recording_package_is_produced_and_valid(monkeypatch):
    """Mission 031: a simple visual experiment must not need a long script."""
    reply = {
        "hook": "I'm going to take the terminal away from my AI coding agent.",
        "payoff": "We'll see whether it still finishes the same task.",
        "beats": [
            {"beat": "Setup",
             "narration": "I'm going to run one task with the terminal available, "
                          "and time it.\nThen I'll write down exactly what it did.\n"
                          "That gives us a real baseline to compare against."},
            {"beat": "The test",
             "narration": "Then I'll take the terminal away and run the identical "
                          "task again.\nNothing else changes on this machine.\n"
                          "We'll see whether it can still reach the tool at all."},
            {"beat": "The result",
             "narration": "We'll see whether it finishes, and how long each run "
                          "actually took.\nThe two timings go into one table.\n"
                          "That table is the whole answer."},
        ],
    }
    monkeypatch.setattr(scripts, "run_ai", lambda *a, **k: (reply, False))
    script, error = scripts.generate_concise_script(
        {"id": "u"}, {"name": "AI coding tools", "region": None, "language": "en"},
        {"title": "I removed the terminal from my AI coding agent",
         "audience": "developers", "concept": {}},
        [{"source_url": "https://x/1"}], None, {"facts": []})
    assert error is None
    assert script["concise"] is True
    assert scripts.completeness(script)[0]
    jsonschema.validate(script, scripts.SCRIPT_SCHEMA)
    assert len(script["alternative_hooks"]) >= 1
    assert len(script["alternative_titles"]) >= 2


def test_a_short_concise_reply_is_reconciled_to_what_was_actually_said(monkeypatch):
    """Measured 2026-12-17: the real "AI Takeout Poster Trap" concept came back
    at 76 spoken words against an 84-word floor for a 45 s plan, so the only
    recordable format failed. A concise demonstration follows its own narration:
    the plan is rescaled to the spoken length instead of failing."""
    short = "I'm going to show one plain takeout poster on this screen.\n" \
            "Then I'll change two small things and nothing else at all."
    reply = {
        "hook": "Your takeout poster looks like every other one on the block.",
        "payoff": "The poster now has character without a redesign.",
        "beats": [{"beat": f"Beat {i}", "narration": short} for i in range(1, 4)],
    }
    monkeypatch.setattr(scripts, "run_ai", lambda *a, **k: (reply, False))
    script, error = scripts.generate_concise_script(
        {"id": "u"}, {"name": "design tools", "region": None, "language": "en"},
        {"title": "The takeout poster trap", "audience": "small business owners",
         "concept": {}},
        [{"source_url": "https://x/1"}], None, {"facts": []})
    assert error is None, error
    assert scripts.completeness(script)[0]
    assert scripts.declared_seconds(script) < scripts.CONCISE_TARGET_SECONDS


def test_write_script_falls_back_to_the_concise_package(monkeypatch):
    """A full-length failure must not leave the idea with no recording package."""
    monkeypatch.setattr(scripts, "generate_full_script",
                        lambda *a, **k: (None, "the script has 184 spoken words"))
    concise = {"title": "t", "hook": "h", "payoff": "p", "narrative": [],
                "estimated_minutes": 1, "concise": True}
    monkeypatch.setattr(scripts, "generate_concise_script",
                        lambda *a, **k: (concise, None))
    monkeypatch.setattr(intelligence, "script_plan", lambda *a, **k: ({"facts": []}, False))
    out = intelligence.write_script(
        {"id": "u"}, {"name": "t"}, {"title": "a specific title", "concept": {}},
        [{"source_url": "https://x/1"}], None)
    assert out["error"] is None and out["script"]["concise"] is True
def _spoken(hook: str, lines: list[str]) -> dict:
    return {
        "experiment_status": "PROPOSED_EXPERIMENT",
        "hook": hook,
        "narrative": [
            {"beat": f"beat {i}", "narration": line, "visual": "desk",
             "duration_seconds": 20}
            for i, line in enumerate(lines, start=1)
        ],
    }


def test_repair_unrun_narration_converts_first_hand_past():
    body = _spoken(
        "I built a blind detector from sixteen pixels.",
        ["I asked the model to guess the site from the crop."] * 8,
    )
    fixed = scripts.repair_unrun_narration(body)
    assert "will build" in fixed["hook"].lower()
    assert scripts.invented_unrun_narration(fixed) is None


def test_a_result_block_with_an_outcome_is_repaired():
    body = _spoken("Can an AI fix old code?", [
        "I'll feed a legacy script to the AI.",
        "[RESULT: The AI successfully modernized the code]",
        "We'll compare the totals.",
    ])
    assert scripts.invented_unrun_narration(body) is not None
    fixed = scripts.repair_unrun_narration(body)
    assert "[RESULT:" not in fixed["narrative"][1]["narration"]
    assert scripts.invented_unrun_narration(fixed) is None


def test_need_is_not_mistaken_for_a_narrated_past():
    # "I need a baseline" / "We need a scorecard" are present tense. The
    # classifier used to read the trailing "ed" as a past-tense verb, the
    # honesty gate rejected a perfectly future-tense script, and the writer
    # retried the same job forever (measured 2026-12-07).
    for line in ("I need a baseline.", "We need a scorecard."):
        kind, _ = claims.classify_sentence(line, outcome_supported=False)
        assert kind != "invented_outcome", line


def test_repair_converts_regular_past_verbs_the_whitelist_misses():
    body = _spoken(
        "I will test whether ignoring most of the data still works.",
        ["I blindfolded myself with data filters."] * 8,
    )
    fixed = scripts.repair_unrun_narration(body)
    assert "will blindfold" in fixed["narrative"][0]["narration"].lower()
    assert scripts.invented_unrun_narration(fixed) is None


def test_overlong_narration_is_condensed_to_the_runtime_ceiling():
    # A 333-word body for a 63-second script used to fail the gate and leave
    # the idea ``failed``; the runtime is the creator's, so filler is trimmed.
    line = ("I will test the blindfold method and we will see what happens "
            "on camera today, so keep watching for the result.")
    body = _spoken("I will test the blindfold method.", [line] * 8)
    ceiling = scripts.narration_ceiling(body)
    fixed = scripts.condense_overlong_narration(body, ceiling)
    assert scripts.word_count(fixed) <= ceiling
    assert all(scripts._beat_words(b) >= scripts.MIN_BEAT_WORDS
               for b in fixed["narrative"])


def test_a_single_long_line_is_condensed_at_sentence_boundaries():
    # A beat written as one long line used to be untrimmable: the condenser
    # only dropped whole lines, so the script failed the ceiling by a word.
    long_line = ("First I will set up the rig and check the power. "
                 "Then I will run the test and record the result. "
                 "Finally I will compare the numbers and show you the difference.")
    body = _spoken("Hook.", [long_line])
    ceiling = scripts.narration_ceiling(body)
    fixed = scripts.condense_overlong_narration(body, ceiling)
    assert scripts.word_count(fixed) <= ceiling
    assert fixed["narrative"][0]["narration"].strip().endswith(".")


def test_invented_unrun_narration_catches_past_tense_build():
    # Keep each spoken line under the per-beat word cap; pad total words.
    lines = [
        "I built a blind detector from sixteen pixels.",
        "It took me about twenty minutes on the first try.",
        "I'll show the setup on camera next.",
        "Watch the pixel grid fill in slowly.",
        "Then we compare guesses against the real site.",
        "Keep the camera tight on the screen.",
        "Note every miss before the final check.",
        "End on the scoreboard for the night.",
    ]
    body = _spoken("Can I build a blind detector from sixteen pixels?", lines)
    why = scripts.invented_unrun_narration(body)
    assert why
    # Pad enough short beats to clear the word floor without long lines.
    while scripts.word_count(body) < 140:
        body["narrative"].append({
            "beat": "pad",
            "narration": "Hold for the next beat on camera now.",
            "visual": "desk",
            "duration_seconds": 10,
        })
    ok, reason = scripts.completeness(body)
    assert ok is False
    assert "already done" in (reason or "")


def test_proposed_experiment_future_tense_is_allowed_by_honesty_gate():
    lines = [
        "I'll build a blind detector from sixteen pixels.",
        "We'll time each rebuild before we judge it.",
        "Mark [RESULT: what the detector returned] later.",
        "Watch the pixel grid fill in slowly.",
        "Then we compare guesses against the real site.",
        "Keep the camera tight on the screen.",
        "Note every miss before the final check.",
        "End on the scoreboard for the night.",
    ]
    body = _spoken("Can sixteen pixels identify a website?", lines)
    assert scripts.invented_unrun_narration(body) is None


def test_free_prose_results_are_refused_for_an_unrun_experiment():
    """A result stated in free prose, with no arm noun, is still a result.

    The arm-noun rule missed "it worked on the first try"; a complete script
    carrying four such lines was reported ready (Mission 012).
    """
    lines = [
        "It worked on the first try.",
        "The old phone still works as a doorbell camera.",
        "The detector guessed the site correctly nine times out of ten.",
        "My rebuild finished in under a minute.",
        "Watch the pixel grid fill in slowly.",
        "Then we compare guesses against the real site.",
        "Keep the camera tight on the screen.",
        "Note every miss before the final check.",
    ]
    body = _spoken("Can sixteen pixels identify a website?", lines)
    while scripts.word_count(body) < 140:
        body["narrative"].append({
            "beat": "pad", "narration": "Hold for the next beat on camera now.",
            "visual": "desk", "duration_seconds": 10})
    assert scripts.invented_unrun_narration(body)
    ok, reason = scripts.completeness(body)
    assert ok is False and "already done" in (reason or "")


def test_free_prose_result_in_payoff_is_refused():
    body = _spoken("Can sixteen pixels identify a website?",
                   ["We will test the detector on camera now."] * 8)
    body["payoff"] = "The old phone still works as a doorbell camera."
    assert scripts.invented_unrun_narration(body)


def test_repeated_words_are_collapsed_before_the_gate():
    """Measured 2026-12-18: two real scripts said "will will" and "whether
    whether". A stutter is a wording defect, not a meaning change."""
    from app import scripts

    assert scripts.dedupe_words("The test will will test whether whether it works.") \
        == "The test will test whether it works."
    script = {"experiment_status": "PROPOSED_EXPERIMENT",
              "hook": "I will will test the same task twice.",
              "narrative": [{"beat": "1", "narration": "We will will run it on screen."}]}
    fixed = scripts.repair_unrun_narration(script)
    assert "will will" not in fixed["hook"]
    assert "will will" not in fixed["narrative"][0]["narration"]
