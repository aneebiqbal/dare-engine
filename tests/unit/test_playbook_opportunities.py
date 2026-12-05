"""Creative Playbook, playbook gates and Today's Best Opportunities.

Titles and hooks are quoted from stored real model output (jobs d3aff3d8 /
run 845b7f4d, 8659293b, 68396dca, 28007838, 11fe2501, 92dca31a); see
docs/creative-playbook.md.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from app import creative, daily_pipeline, intelligence, opportunities, playbook  # noqa: E402

VIDEO_MUDDY = {"id": "e12", "authority": "video", "url": "https://y.test/muddy",
               "title": "Why Your Colors Look Muddy.", "published_at": "2026-11-27"}


def cand(title, hook="", archetype=None, **concept):
    base = {"premise": "A specific premise that names the friction precisely.",
            "demonstration": "", "visible_result": "", "experiment_status": "PROPOSED_EXPERIMENT"}
    base.update(concept)
    if archetype:
        base["archetype"] = archetype
    return {"title": title, "hook": hook, "angle": "a", "promise": "A fixed clip.",
            "audience": "solo editors", "concept": base, "evidence_refs": [], "sources": []}


# --- the playbook itself ------------------------------------------------------------

def test_creative_dna_is_editable_and_mechanisms_match_the_lab():
    from app import invention

    book = playbook.as_dict()
    assert book["creative_dna"]["identity"] == "Making technology unexpectedly entertaining"
    assert [item["id"] for item in book["mechanisms"]] == list(invention.MECHANISMS)
    assert playbook.mechanism_named("a funny misunderstanding in the kitchen")
    assert not playbook.mechanism_named("a product overview of the editor")


def test_every_principle_is_labelled_and_platform_guidance_has_an_official_url():
    book = playbook.as_dict()
    assert book["version"] == playbook.PLAYBOOK_VERSION
    assert len(playbook.ARCHETYPES) == 12
    for p in book["principles"]:
        assert p["label"] in playbook.LABELS
        if p["label"] in ("PLATFORM_GUIDANCE", "CREATOR_REPORTED"):
            assert p["sources"], p["id"]
        if p["label"] == "PLATFORM_GUIDANCE":
            assert all("support.google.com/youtube" in s["url"] or "blog.youtube" in s["url"]
                       for s in p["sources"]), p["id"]
    for url in ("answer/12340300", "answer/9314415", "answer/16391400", "answer/15575509"):
        assert any(url in s["url"] for s in book["sources"]), url


def test_docs_name_the_same_version_and_every_principle():
    doc = (ROOT / "docs" / "creative-playbook.md").read_text()
    assert playbook.PLAYBOOK_VERSION in doc
    for pid, *_ in playbook.PRINCIPLES:
        assert f"**{pid}**" in doc, pid


# --- the owner's three complaints, on real stored concepts -----------------------------

def test_spoiled_hook_and_forced_comparison_on_the_ai_colour_grading_concept():
    c = cand("I test AI color grading on a 5-minute clip and compare it to manual grading",
             hook="AI can't replace your color grading skills.",
             demonstration="Grade a 5-minute clip with an AI tool, then grade it manually, "
                           "and compare both side by side.",
             visible_result="Both grades side by side.")
    codes = creative.defects(c)
    assert "SPOILED_HOOK" in codes and "FORCED_COMPARISON" in codes
    assert playbook.estimate_effort(c)["effort"] == "heavy"
    assert creative.triage(c)["verdict"] == "REJECT"


def test_broad_question_answered_with_a_stopwatch_is_a_forced_comparison():
    c = cand("Is Video Editing Still Worth Pursuing in 2026? I Test the Time It Takes to "
             "Edit a Video with and Without AI Tools")
    assert "a broad question" in playbook.forced_comparison(c)


def test_news_item_worn_as_a_title_is_flagged():
    for title in ("DaVinci Resolve 21.2.1 on iPad: I edit a full short-form video without a laptop",
                  "ICE's social media monitoring plan: protecting open-source projects from "
                  "government surveillance",
                  "DWP cyber incident: testing open-source identity providers against the UK's "
                  "failed legacy stack"):
        assert playbook.news_as_title({"title": title}), title
    assert not playbook.news_as_title({"title": "Why Resolve's Color Warper hides a second "
                                                "hue curve"})


def test_a_hook_that_asks_or_promises_a_fix_is_not_spoiled():
    assert not playbook.spoiled_hook(cand("Can one node fix muddy skin tones?",
                                          hook="Can one node really do it?"))
    assert not playbook.spoiled_hook(cand(
        "I fix muddy colors in a 10-second clip using a single node in DaVinci Resolve",
        hook="Your colors look muddy because you're missing this one step."))


def test_a_quick_craft_fix_is_not_a_generic_tutorial_and_needs_no_test():
    # job d3aff3d8 #1, rejected in the owner's clean run only by video_only_evidence
    c = cand("I fix muddy colors in a 10-second clip using a single node in DaVinci Resolve",
             archetype="PRACTICAL_SOLUTION",
             audience_problem="Beginners don't know how to fix muddy colors without "
                              "overcomplicating their workflow.",
             demonstration="Apply a single node to a muddy clip and show the before-and-after "
                           "difference.",
             visible_result="A side-by-side comparison of the original and corrected clip.")
    c["evidence_refs"] = [VIDEO_MUDDY]
    c["sources"] = [VIDEO_MUDDY["url"]]
    assert creative.payoff_device(c) == "fix"
    assert "GENERIC_TUTORIAL" not in creative.defects(c, [VIDEO_MUDDY])
    assert creative.concept_is_sound(c, [VIDEO_MUDDY])
    assert playbook.estimate_effort(c)["effort"] == "quick"
    assert not playbook.is_factual(c)


def test_a_walkthrough_where_nothing_happens_is_still_a_generic_tutorial():
    c = cand("How to Use Optical Flow for Stunning Slow Motion Effects in DaVinci Resolve",
             demonstration="The creator will walk through the process of using Optical Flow "
                           "to create a slow motion effect on a real video, explaining each step.",
             visible_result="A slow motion clip.")
    assert "GENERIC_TUTORIAL" in creative.defects(c)


def test_effort_counts_gear_named_by_the_interest_as_owned():
    c = cand("NitroSense GPU usage bar stays blank on RTX 4050", archetype="PRACTICAL_SOLUTION",
             demonstration="Force-refresh the sensor data on an RTX 4050.")
    assert not playbook.estimate_effort(c, {"equipment": "a laptop"},
                                        "NitroSense software RTX 4050")["needs"]
    assert playbook.estimate_effort(c, {"equipment": "a laptop"})["effort"] != "quick"


# --- research again: concept-level new directions --------------------------------------

def test_research_again_directs_each_candidate_to_an_unused_archetype():
    prior = [{"title": "I test AI color grading on a 5-minute clip and compare it to manual "
                       "grading", "concept": {"archetype": "USEFUL_EXPERIMENT"}},
             {"title": "I fix muddy colors in one node", "concept": {"archetype":
                                                                    "PRACTICAL_SOLUTION"}}]
    evidence = [{"id": "e1", "authority": "video", "title": "Why Your Colors Look Muddy.",
                 "url": "https://y.test/1"},
                {"id": "e2", "authority": "video", "title": "https://www.youtube.com/watch?v=x",
                 "url": "https://www.youtube.com/watch?v=x"}]
    steer = creative.research_again_steer(prior, [], evidence, "Color Grade")
    used = set(steer["archetypes_used"])
    assert {"USEFUL_EXPERIMENT", "PRACTICAL_SOLUTION"} <= used
    assert steer["directions"] and all(d["archetype"] not in used for d in steer["directions"])
    # A bare video link never seeds a direction or a question.
    assert all("e2" not in d["evidence_ids"] for d in steer["directions"])
    assert "('')" not in steer["prompt"]
    assert "unused archetypes" in steer["prompt"]


def test_research_again_prompt_drops_the_verbatim_title_list():
    steer = intelligence.build_steer(["Claude Code agent builders vs. chat users"], [], None)
    steer["research_again"] = creative.research_again_steer(
        [{"title": "Claude Code agent builders vs. chat users"}], [], [], "AI agents")
    text = intelligence.steer_prompt(steer)
    assert "Already proposed for this channel" not in text
    assert "Do not reuse these premises" in text


def test_a_chosen_opportunity_seeds_the_child_run():
    steer = intelligence.build_steer([], [], {"opportunity": {
        "title": "Why Resolve hides a second hue curve", "premise": "p",
        "archetype": "HIDDEN_DISCOVERY"}})
    text = intelligence.steer_prompt(steer)
    assert "Candidate 1 develops exactly it" in text and "HIDDEN_DISCOVERY" in text


# --- Today's Best Opportunities ---------------------------------------------------------

INTERESTS = [{"id": "i-a", "label": "Color Grade", "topic_id": "t-a"},
             {"id": "i-b", "label": "AI agents and automation", "topic_id": "t-b"}]
EVIDENCE = {
    "i-a": [{"title": "Why Your Colors Look Muddy.", "authority": "video",
             "source_url": "https://y.test/muddy", "published_at": "2026-11-27",
             "summary": "Muddy colours explained"},
            {"title": "https://x.com/someone/status/1", "authority": "news",
             "source_url": "https://x.com/someone/status/1", "summary": ""}],
    "i-b": [{"title": "https://www.reddit.com/r/AI_Agents/comments/1yb41cg/"
                      "what_is_the_most_valuable_thing_your_ai_agent_has/",
             "authority": "news", "source_url": "https://www.reddit.com/r/AI_Agents/comments/"
                                                "1yb41cg/what_is_the_most_valuable_thing_your_ai_agent_has/",
             "published_at": "2026-12-02", "summary": ""},
            {"title": "The 300 very best Cyber Monday deals ending tonight", "authority": "news",
             "source_url": "https://g.test/deals", "summary": "deals"}],
}


def test_pack_keeps_a_frustration_when_videos_would_fill_it():
    videos = [
        {"title": f"Resolve tutorial {i}", "authority": "video", "provider": "youtube",
         "source_url": f"https://www.youtube.com/watch?v={i}",
         "summary": "A colour page walkthrough"}
        for i in range(6)
    ]
    problem = {
        "title": "How do I stop Resolve from crushing the blacks?",
        "authority": "social", "provider": "reddit",
        "source_url": "https://www.reddit.com/r/editors/comments/1/crushing",
        "summary": "I can't get the skin tones back.",
    }
    pack = opportunities.build_pack(
        [{"id": "i-a", "label": "Color Grade", "topic_id": "t-a"}],
        {"i-a": videos + [problem]}, [], [])
    assert any("crushing the blacks" in e["title"] for e in pack["evidence"])
    prompt = opportunities.slate_prompt(pack, "Channel niche: colour grading\n")
    assert "audience frustration" in prompt.lower()
    assert "technical article is not the video" in prompt
    assert len(prompt) < 4500, len(prompt)


def test_pack_skips_bare_links_reads_reddit_slugs_and_drops_shopping_roundups():
    pack = opportunities.build_pack(INTERESTS, EVIDENCE, ["An earlier idea"], [])
    ids = {e["id"]: e for e in pack["evidence"]}
    assert set(ids) == {"a1", "b1"}
    assert ids["b1"]["title"].startswith("Thread: what is the most valuable")
    prompt = opportunities.slate_prompt(pack, "Channel niche: colour grading\n")
    assert "https://" not in prompt and "PRACTICAL_SOLUTION" in prompt
    assert "An earlier idea" in prompt
    assert len(prompt) < 4000, len(prompt)


def _raw(letter, archetype, title, effort="quick", hook="What changes when you try it?",
         demo="Apply one node to a muddy clip and show the before-and-after difference.",
         payoff="The fixed clip next to the muddy one.", why="Editors whose footage looks muddy.",
         premise=None, sources=None):
    return {"interest": letter, "archetype": archetype, "title": title, "hook": hook,
            "premise": premise or f"{title}: the one thing a viewer remembers.",
            "why_now": "evergreen", "why_care": why,
            "why_keep_watching": "Each wrong guess is ruled out on screen.",
            "demonstration": demo, "payoff": payoff,
            "contribution": "Shows the exact node values on a real clip.",
            "thumbnail": "Muddy frame split against a clean one.", "effort": effort,
            "source_ids": sources or [f"{letter}1"]}


def _assessed(raws):
    pack = opportunities.build_pack(INTERESTS, EVIDENCE, [], [])
    return opportunities.assess(raws, pack, None, []), pack


def test_slate_keeps_distinct_producible_cards_and_explains_fewer():
    raws = [
        _raw("a", "PRACTICAL_SOLUTION", "One node that clears muddy skin tones in DaVinci Resolve"),
        # The same video again with another title: one family.
        _raw("a", "PRACTICAL_SOLUTION", "Clearing muddy skin tones with a single Resolve node"),
        # The owner's forced comparison: rejected.
        _raw("a", "USEFUL_EXPERIMENT",
             "I test AI color grading on a 5-minute clip and compare it to manual grading",
             effort="heavy", hook="AI can't replace your color grading skills.",
             demo="Grade a 5-minute clip with AI, then manually, and compare both side by side.",
             payoff="Both grades side by side."),
        _raw("b", "HIDDEN_DISCOVERY",
             "The agent output Reddit's AI_Agents thread values most is not code",
             demo="Read the top replies of the thread on screen and sort them into a chart.",
             payoff="A chart of what people say agents saved them, by type."),
    ]
    assessed, pack = _assessed(raws)
    picked, dropped, reason = opportunities.select(assessed)
    titles = [p["candidate"]["title"] for p in picked]
    # One of the two muddy-tone titles survives: they are one video.
    assert (raws[0]["title"] in titles) != (raws[1]["title"] in titles)
    assert raws[2]["title"] not in titles
    assert any("the same video as" in d["dropped"] or "variant of" in d["dropped"]
               for d in dropped)
    assert any("failed the creative gates" in d["dropped"] for d in dropped)
    assert len(picked) < opportunities.CARDS_MIN and reason and "proposed" in reason
    card = opportunities.card(picked[0], pack)
    for field in ("working_title", "premise", "why_now", "why_care", "original_contribution",
                  "evidence", "production_difficulty", "recording_effort",
                  "thumbnail_direction", "next_action"):
        assert card[field], field
    assert card["evidence"][0]["published_at"]


def test_slate_spreads_interests_and_archetypes():
    raws = [_raw("a", arch, f"Colour card {n} about {arch.lower().replace('_', ' ')} "
                             f"in DaVinci Resolve number {n}",
                 demo=f"Trace step {n} of the grade and reveal where the {arch.lower()} "
                      "happens on screen.",
                 payoff=f"A one-page reference chart for case {n}.",
                 premise=f"Distinct premise {n} about {arch.lower()} with its own subject {n}x")
            for n, arch in enumerate(("PRACTICAL_SOLUTION", "HIDDEN_DISCOVERY",
                                      "MISSING_RESOURCE", "TRANSFORMATION"), 1)]
    raws += [_raw("b", "UNANSWERED_QUESTION",
                  "What AI agent users in the AI_Agents thread call their most valuable output",
                  demo="Read the thread's top replies on screen and map them by type.",
                  payoff="A one-page map of answers by type.")]
    assessed, _pack = _assessed(raws)
    picked, _dropped, _reason = opportunities.select(assessed, limit=6, minimum=5)
    per_interest = {}
    for p in picked:
        per_interest[p["interest"]["id"]] = per_interest.get(p["interest"]["id"], 0) + 1
    # Two per interest while another interest can fill the slot; then relaxed.
    assert per_interest.get("i-b") == 1
    archetypes = [p["archetype"] for p in picked]
    assert len(archetypes) == len(set(archetypes))


def test_daily_pipeline_parks_on_a_generating_slate_and_reports_a_finished_one(monkeypatch):
    calls = {"start": 0}
    state = {"value": "generating"}

    def start_slate(user, channel_id, report_id=None):
        calls["start"] += 1
        return {"id": "s1", "state": "generating"}

    monkeypatch.setattr(opportunities, "start_slate", start_slate)
    monkeypatch.setattr(opportunities, "load_slate",
                        lambda sid: {"id": sid, "state": state["value"], "detail": "d",
                                     "reason_fewer": None})
    monkeypatch.setattr(opportunities, "advance", lambda s: s)
    rep = {"id": "r1", "channel_id": "c1",
           "deadline_at": "2999-01-01T00:00:00+00:00"}
    ck = {}
    assert daily_pipeline._step_opportunities(rep, ck, {"id": "u"}) is None
    assert ck["opportunities"]["slate_id"] == "s1"
    state["value"] = "done"
    assert daily_pipeline._step_opportunities(rep, ck, {"id": "u"}) == "report"
    assert calls["start"] == 1, "a parked parent never starts a second slate"
    assert daily_pipeline.STAGES.index("opportunities") == daily_pipeline.STAGES.index("select") + 1


def test_daily_pipeline_never_waits_past_its_deadline_for_the_slate(monkeypatch):
    monkeypatch.setattr(opportunities, "load_slate",
                        lambda sid: {"id": sid, "state": "generating"})
    monkeypatch.setattr(opportunities, "advance", lambda s: s)
    rep = {"id": "r1", "channel_id": "c1", "deadline_at": "2000-01-01T00:00:00+00:00"}
    ck = {"opportunities": {"slate_id": "s1", "requested_at": "2999-01-01T00:00:00+00:00"}}
    assert daily_pipeline._step_opportunities(rep, ck, {"id": "u"}) == "report"
    assert any("still being written" in n for n in ck["notes"])


def test_generation_schema_asks_for_the_playbook_fields_without_extra_cost():
    item = intelligence.CANDIDATE_GENERATE_SCHEMA["properties"]["candidates"]["items"]
    assert {"archetype", "why_keep_watching", "effort"} <= set(item["required"])
    assert "viewer_transformation" not in item["required"]
    # The enum is deliberately absent from the generation contract: an unknown
    # code ("MYTH_TESTING", measured 2026-12-05) used to invalidate the whole
    # reply and the run saved zero ideas. `playbook.archetype_of` maps it later.
    assert "enum" not in item["properties"]["archetype"]


def test_title_overclaim_and_an_invented_habit_are_caught():
    # Real qwen3.8:27b-mlx output on the new prompt, 2026-12-03.
    hype = cand("The 5-Minute AI Agent That Replaces Your Entire DevOps Pipeline",
                hook="You can build it in 5 minutes.")
    assert "SPOILED_HOOK" in creative.defects(hype)
    habit = cand("The 'New to Color Grading' Reddit Thread: 3 Mistakes I See Every Week")
    assert "INVENTED_EXPERIENCE" in creative.defects(habit)
