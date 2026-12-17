"""Creative-quality gates, written against real stored candidates.

Every title, premise and evidence title below is quoted verbatim from stored
`topic_candidates` job outputs (job and run ids in the comments) and the
evidence those prompts carried. See docs/creative-quality-review-2026-12-03.md.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import claims, creative, qualification  # noqa: E402

RELEASE = {"id": "e1", "authority": "news", "provider": "socialcrawl",
           "title": "https://www.reddit.com/r/davinciresolve/comments/1yanw3m/davinci_resolve_2121_release_note",
           "url": "https://www.reddit.com/r/davinciresolve/comments/1yanw3m/davinci_resolve_2121_release_note"}
GREEN_Q = {"id": "e3", "authority": "news", "provider": "socialcrawl",
           "title": "https://www.reddit.com/r/davinciresolve/comments/1y83tj1/trying_to_put_image_on_the_green_",
           "url": "https://www.reddit.com/r/davinciresolve/comments/1y83tj1/trying_to_put_image_on_the_green_"}
NODE_VIDEO = {"id": "e8", "authority": "video", "provider": "youtube",
              "title": "Stop Color Grading in the WRONG Order! | Correct DaVinci Resolve Node Tree (Tamil)",
              "url": "https://www.youtube.com/watch?v=x8"}
STUDIO_VIDEO = {"id": "e2", "authority": "video", "provider": "youtube",
                "title": "DaVinci Resolve iPad UPDATE: Studio vs Free? I got you :)",
                "url": "https://www.youtube.com/watch?v=x2"}
MOTION_VIDEO = {"id": "e4", "authority": "video", "provider": "youtube",
                "title": "MotionVFX Officially Ends It With DaVinci Resolve",
                "summary": "MotionVFX is ending support for all of their DaVinci Resolve Products in 90 days.",
                "url": "https://www.youtube.com/watch?v=x4", "published_at": None}
PRINCETON = {"id": "e1", "authority": "authoritative", "provider": "rss",
             "title": "Princeton scientists build a computer with living brain cells that could transform AI",
             "url": "https://news.test/princeton"}


def cand(title, refs=(), status="PROPOSED_EXPERIMENT", **concept):
    base = {
        "premise": "A specific premise that names the friction precisely.",
        "demonstration": "Edit the same clip twice and time each pass on screen.",
        "visible_result": "A two-row table of times, filled in on camera.",
        "unique_contribution": "Run on camera rather than described.",
        "experiment_status": status,
    }
    base.update(concept)
    return {"title": title, "angle": "a", "promise": "A two-row timing table.",
            "audience": "solo editors", "concept": base,
            "evidence_refs": list(refs), "sources": [r["url"] for r in refs]}


# --- formats -------------------------------------------------------------------

def test_listicle_copied_from_an_evidence_video_is_rejected():
    # job c070e1be, run a2fe1bd9
    c = cand("Top 5 Beginner Mistakes in DaVinci Resolve iPad and How to Fix Them",
             [{"id": "e13", "authority": "video", "url": "https://y.test/13",
               "title": "Top 5 Beginner Mistakes DaVinci Resolve iPad!"}])
    codes = creative.defects(c)
    assert "LISTICLE" in codes and "COPIED_CONCEPT" in codes


def test_how_to_without_a_test_is_a_generic_tutorial():
    # job 79cc9f27, run 8b3251e9
    c = cand("How to Use Optical Flow for Stunning Slow Motion Effects in DaVinci Resolve",
             demonstration="The creator will walk through the process of using Optical "
                           "Flow to create a slow motion effect on a real video, explaining each step.")
    assert "GENERIC_TUTORIAL" in creative.defects(c)


def test_restated_release_notes_are_rejected_but_a_changelog_test_is_not():
    # job cdd937bf, run 00698bc7
    notes = cand("DaVinci Resolve 21.21 Release Notes: What's New and How It Affects Your Workflow",
                 demonstration="A step-by-step walkthrough of the new features, comparing them with previous versions.")
    assert "RESTATED_SOURCE" in creative.defects(notes)
    # Same release, run as a test (job 6d205256) — not a restatement.
    tested = cand("Running every Resolve 21.2.1 changelog item on one 4K timeline",
                  demonstration="Apply each listed change to a single 4K timeline and time "
                                "the render before and after every patch.")
    assert "RESTATED_SOURCE" not in creative.defects(tested)


def test_unnamed_new_features_title_is_generic():
    # job 953c6fd7, run 4adbf106
    c = cand("DaVinci Resolve 21.2.1 iPad: testing the new features on a real short-form video")
    assert "GENERIC_TOPIC" in creative.defects(c)


def test_unfilled_template_placeholder_is_not_a_title():
    # Real saved idea, run 0dd7d417 (AI tools explained): the model left its
    # template slot in the title.
    c = cand("The Hidden Feature: What Most Users Miss in [Tool Name]")
    assert "GENERIC_TOPIC" in creative.defects(c)
    # A version number or a normal bracketed word is not a placeholder.
    assert "GENERIC_TOPIC" not in creative.defects(cand("DaVinci Resolve [21.2.1]"))


def test_a_test_wrapper_around_an_existing_video_is_a_copy():
    # job 953c6fd7, run 4adbf106 (saved by the old gates)
    c = cand("DaVinci Resolve node tree: testing the correct order on a real short-form video",
             [NODE_VIDEO, RELEASE])
    assert "COPIED_CONCEPT" in creative.defects(c)
    # job 189beb89, run fad5a8e1 (saved by the old gates)
    c = cand("DaVinci Resolve 21.2.1 iPad: Studio vs Free, and which one actually saves you time on a real edit",
             [RELEASE, STUDIO_VIDEO])
    assert "COPIED_CONCEPT" in creative.defects(c)


# --- fabrication -----------------------------------------------------------------

def test_invented_results_in_titles_are_rejected():
    for title in (
        "I Threw 200 Raw 4K Clips at DaVinci Resolve 21.21 and It Crashed at Clip 143",  # job 1c61a362
        "The green-screen Reddit thread needed 7 layers; 1 node replaced them all",  # job 796c9b66
        "I mapped the 3 X complaints from this morning onto the 21.2.1 changelog and 2 are not listed",  # ed9a283a
        "DaVinci Resolve node tree: the one mistake that ruins your color grade",  # job 677138d4
        "DaVinci Resolve 21.2.1 iPad: the new feature that cuts editing time in half",  # run 2aa4ac9b
    ):
        assert "UNVERIFIED_OUTCOME_CLAIM" in creative.defects(cand(title)), title


def test_invented_personal_experience_is_rejected_unless_supplied():
    # job 8c58d3d9, run 4b989356 (accepted by the old gates)
    title = "I fed one green-screen still through 4 Fusion keyer nodes and zoomed to 300 % on every edge"
    assert "INVENTED_EXPERIENCE" in creative.defects(cand(title))
    assert "INVENTED_EXPERIENCE" not in creative.defects(
        cand(title, status="CREATOR_SUPPLIED_EXPERIENCE"))
    # "my own stream VOD" on a proposal (job 1c61a362)
    assert "INVENTED_EXPERIENCE" in creative.defects(cand(
        "Grading 30 seconds of footage to match a film-noir frame",
        premise="The grade, transplanted onto the creator's own Logitech-cam stream VOD."))


def test_the_same_concept_phrased_as_a_proposal_passes():
    c = cand("Feeding one green-screen still through four Fusion keyer nodes at 300% zoom",
             [GREEN_Q],
             premise="A user compositing a still onto green does not know which keyer leaves a halo.",
             demonstration="Place the same still on a green background, run it through four "
                           "keyer nodes and zoom to 300% on each edge.")
    assert creative.defects(c) == []


def test_invented_version_numbers_are_caught_against_the_evidence():
    records = [dict(STUDIO_VIDEO, summary="the new DaVinci Resolve for iPad Version 21.2.1")]
    bad = cand("Rendering one Fusion comp on Resolve 21.20 and 21.21", [RELEASE])
    assert set(creative.unsupported_versions(bad, records)) == {"21.20", "21.21"}
    good = cand("Rendering one Fusion comp on Resolve 21.2.1", [RELEASE])
    assert creative.unsupported_versions(good, records) == []
    # A measurement is not a version.
    assert creative.unsupported_versions(cand("Histogram shifted 0.3 stops"), records) == []


def test_a_number_the_evidence_states_is_not_an_invented_outcome():
    # job d423eb36, run 4adbf106: "90 days" comes from evidence e4.
    c = cand("MotionVFX support ends in 90 days: testing DaVinci Resolve's native tools as a replacement",
             [MOTION_VIDEO])
    assert "UNVERIFIED_OUTCOME_CLAIM" not in creative.defects(c, [MOTION_VIDEO])


def test_concept_unrelated_to_its_evidence_is_a_mismatch():
    # job d15fd9ab, run 8e19f022 (saved by the old gates)
    c = cand("AI thumbnails vs. human-made: click-through rate test on a real video", [PRINCETON],
             premise="Creators use AI to make thumbnails, but do they actually perform better?",
             demonstration="Create two thumbnails for the same video: one with AI, one by hand.")
    assert "EVIDENCE_MISMATCH" in creative.defects(c)


def test_script_ratio_and_first_hand_claims_are_flagged():
    # script f286dd35 (run 2aa4ac9b) and 7a899ca9 (run 4adbf106)
    text = ("Imagine being able to edit your videos twice as fast as before. "
            "The old workflow took me 15 minutes to complete. "
            "But what if I told you there's a way to cut that time in half?")
    flags = claims.detect_uncited_specifics(text, ["DaVinci Resolve 21.2.1 iPad"])
    flagged = " ".join(f["text"] for f in flags)
    assert "twice as fast" in flagged and "in half" in flagged and "took me 15" in flagged


# --- lenses, scores, duplicates ------------------------------------------------

def test_lenses_are_labelled_from_the_evidence():
    c = cand("DaVinci Resolve native tools vs. MotionVFX plugins: a 90-day replacement test",
             [MOTION_VIDEO, RELEASE],
             demonstration="Edit the same 60-second video twice: once with MotionVFX plugins "
                           "and once with native tools, timing each step.")
    lenses = {l["lens"]: l for l in creative.opportunity_lenses(c)}
    assert lenses["OUTDATED_TUTORIAL"]["evidence_ids"] == ["e4"]
    assert lenses["NEW_CAPABILITY"]["evidence_ids"] == ["e1"]
    assert "PRACTICAL_EXPERIMENT" in lenses
    assert creative.evidence_lens(GREEN_Q) == ["AUDIENCE_QUESTION"]
    # A release-notes post is news, not a viewer question.
    assert "AUDIENCE_QUESTION" not in creative.evidence_lens(RELEASE)
    brief = creative.lens_brief([GREEN_Q, RELEASE, NODE_VIDEO])
    assert "e3 AUDIENCE_QUESTION" in brief and "CONTRADICTORY_ADVICE" in brief
    assert creative.lens_brief([]) == ""


def test_scores_carry_reasons():
    c = cand("Feeding one green-screen still through four Fusion keyer nodes at 300% zoom", [GREEN_Q])
    scores = creative.quality_scores(c)
    assert set(scores) == {"curiosity", "originality", "payoff",
                           "audience_relevance", "feasibility",
                           "reach_potential"}
    assert all(0 <= s["score"] <= 4 and s["reasons"] for s in scores.values())


def test_near_duplicate_premise_against_channel_ideas():
    prior = ["DaVinci Resolve node tree: testing the correct order on a real short-form video",
             "DaVinci Resolve 21.2.1 iPad: the new feature that cuts editing time in half",
             "AI thumbnails vs. human-made: click-through rate test on a real video",
             "DaVinci Resolve native tools vs. MotionVFX plugins: a 90-day replacement test"]
    again = cand("DaVinci Resolve node tree: testing the correct order for color grading on a real vlog")
    dupes = creative.near_duplicates(again, prior)
    assert dupes and dupes[0]["title"] == prior[0]
    fresh = cand("Feeding one green-screen still through four Fusion keyer nodes at 300% zoom")
    assert creative.near_duplicates(fresh, prior) == []
    # Re-scoring an idea that is itself in the list is not a duplicate.
    assert creative.near_duplicates(cand(prior[0]), [prior[0]], skip_identical=True) == []


def test_qualification_gates_a_near_duplicate_and_records_the_lens():
    again = cand("DaVinci Resolve node tree: testing the correct order for color grading on a real vlog")
    again["sources"] = ["https://x.test/1"]
    _editorial, block = qualification.score(
        again, [], [], None,
        ["DaVinci Resolve node tree: testing the correct order on a real short-form video"])
    assert "near_duplicate_premise" in block["gates"]
    assert "creative_quality" in block and "opportunity_lens" in block


def test_stale_recent_discussion_is_unsupported_urgency():
    # job 85096618, run 60156908: "Recent discussions…" citing a 2024 thread.
    c = cand("Sustainable living on a $0 budget")
    c["why_now"] = "Recent discussions on sustainable living question its accessibility."
    c["sources"] = ["https://r.test/1"]
    old = [{"source_url": "https://r.test/1", "published_at": "2024-08-08T00:00:00+00:00"}]
    assert "unsupported_urgency" in qualification.hard_gates(c, None, old)


# --- concept-level originality, research again, triage, tournament, completeness --
#
# Every concept below is quoted verbatim from stored `topic_candidates` outputs
# of the GTA / love-edit runs on the "E2E test 9" and "E2E test 10" channels
# (docs/creative-quality-review-2026-12-03.md, "Why Cyber Monday came back").

GUARDIAN = {"id": "e1", "authority": "news", "provider": "rss",
            "title": "The 300 very best Cyber Monday deals ending tonight – vetted by Guardian US",
            "summary": "Editor’s update: Cyber Monday is over. See 150+ Cyber Monday deals you "
                       "can still snag for the best remaining deals Over Black Friday weekend, "
                       "our editors and product reviewers vett",
            "url": "https://www.theguardian.com/thefilter-us/2026/nov/30/best-black-friday-cyber-monday-deals",
            "published_at": "2026-11-30T23:04:44+00:00"}
LUCIA = {"id": "e2", "authority": "video", "provider": "youtube",
         "title": "It's Just a Game, Right? 💔 | GTA 6 Edit | Love Me Not – Ravyn Lenae (Slowed) #edits #gta6 #lucia",
         "summary": "Game I used: Grand Theft Auto VI (GTA 6) Song I used: Love Me Not – Ravyn Lenae ",
         "url": "https://www.youtube.com/watch?v=F4A--SFvrKM", "published_at": "2026-11-29T13:10:34+00:00"}
JUPITER = {"id": "e3", "authority": "video", "provider": "youtube",
           "title": "Ranking The Best Jupiter 2011 Edits Part 17",
           "summary": "jupiter #jupiter2011 #fyp #caseoh #caseohedits #edit #memes #gta.",
           "url": "https://www.youtube.com/watch?v=Q3Dx-4ZrDfs", "published_at": "2026-11-27T23:00:07+00:00"}
MEMORIES = {"id": "e4", "authority": "video", "provider": "youtube",
            "title": "13 years old Memories..❤️‍🩹 | Gta 6 edit | Song - Love me not (Slowed) #shorts",
            "summary": "13 years old Memories..❤️‍ | Gta 6 edit | Song - Love me not (Slowed) #shorts Ed",
            "url": "https://www.youtube.com/watch?v=3UVkkE565NY", "published_at": "2026-11-27T11:21:18+00:00"}
GTA_EVIDENCE = [GUARDIAN, LUCIA, JUPITER, MEMORIES]


def concept(title, refs, *, premise, demonstration, visible, promise,
            audience_problem="", transformation="", angle="PRACTICAL_EXPERIMENT"):
    return {"title": title, "angle": angle, "promise": promise,
            "audience": "Solo YouTubers and short-form creators",
            "concept": {"premise": premise, "demonstration": demonstration,
                        "visible_result": visible, "audience_problem": audience_problem,
                        "viewer_transformation": transformation,
                        "unique_contribution": "Run on camera rather than described.",
                        "experiment_status": "PROPOSED_EXPERIMENT"},
            "evidence_refs": [dict(r) for r in refs], "sources": [r["url"] for r in refs]}


# run 98b3c8f5 (E2E test 9), and byte-for-byte again in run e8fe7bf2 (E2E test 10)
CYBER_TOOLS = concept(
    "Testing 3 Cyber Monday AI Editing Tools on a Real GTA 6 Edit", [GUARDIAN, LUCIA],
    premise="Solo creators waste time on tools that don't deliver; this video tests three specific "
            "AI editing tools from a vetted list on a real project to see which one actually saves time.",
    demonstration="On camera, I'll take a raw GTA 6 clip and run it through three different AI editing "
                  "tools from the Guardian's Cyber Monday list. I'll time each one, show the output, "
                  "and compare the results.",
    visible="A three-column table showing the time saved, output quality, and cost for each tool, "
            "filled in on camera as I test them.",
    promise="You'll get a side-by-side comparison of three AI editing tools, showing which one cuts "
            "your editing time the most on a real GTA 6 edit.",
    audience_problem="Solo creators are overwhelmed by the sheer number of AI editing tools and don't "
                     "know which ones are worth their time or money.")
# run 8b87acfd: "Research again" on the same channel
CYBER_DEALS = concept(
    "Testing Cyber Monday AI Editing Deals on a Real GTA 6 Clip: Does the Discount Match the Quality?",
    [GUARDIAN, LUCIA], angle="NEW_CAPABILITY",
    premise="Viewers bought AI editing tools during Cyber Monday but don't know if the discounted "
            "features actually work for gaming edits; this video tests the top deals on a real GTA 6 clip.",
    demonstration="Screen recording of three different AI editing tools (from Cyber Monday deals) "
                  "processing the same GTA 6 clip, with a side-by-side comparison of the output "
                  "quality and time taken.",
    visible="A table showing the cost, time saved, and quality score for each of the three AI "
            "editing tools tested.",
    promise="A quality and time comparison of three Cyber Monday AI editing deals applied to a "
            "GTA 6 gameplay clip.",
    audience_problem="Creators are unsure if the AI editing tools they bought during Cyber Monday "
                     "are actually useful for their specific content type.")
# run 8b87acfd, the genuinely new concept the old gates rejected (video-only)
LUCIA_SYNC = concept(
    "Cutting a GTA 6 Lucia Edit to Slowed Music: AI Auto-Sync vs. Manual Keyframing",
    [LUCIA, MEMORIES], angle="MISSING_DEMONSTRATION",
    premise="Solo creators waste hours manually aligning GTA 6 gameplay to slowed songs; this video "
            "tests if AI auto-sync tools can replicate the viral 'Love Me Not' edit style in under "
            "10 minutes.",
    demonstration="Screen recording of an AI auto-sync tool processing a 30-second GTA 6 clip "
                  "against a slowed track, followed by a manual keyframe adjustment of the same "
                  "clip, with a timer running for both.",
    visible="A split-screen showing the AI-generated cut next to the manually adjusted cut, with a "
            "timestamp overlay showing the time taken for each method.",
    promise="A side-by-side comparison of AI auto-sync output versus manual keyframing for a GTA 6 "
            "short, with time-stamped results.")
# run 98b3c8f5, rejected
GTA_VIEWS = concept(
    "Testing 3 GTA 6 Edit Styles to See Which One Gets the Most Views", [LUCIA, JUPITER],
    premise="Most GTA 6 edits don't get views; this video tests three different editing styles to "
            "see which one actually gets the most engagement.",
    demonstration="On camera, I'll create three different GTA 6 edits using different styles (e.g., "
                  "fast cuts, slow motion, color grading) and post them to see which one gets the "
                  "most views.",
    visible="A three-column table showing the view count, engagement rate, and style for each "
            "edit, filled in on camera after 24 hours.",
    promise="You'll get a side-by-side comparison of three GTA 6 edit styles, showing which one "
            "gets the most views.")


def test_the_reworded_cyber_monday_premise_is_the_same_direction():
    # The title check the old gate used scores the pair 0.56, under its 0.6
    # threshold, so "Research again" shipped the same video (run 8b87acfd).
    assert creative.premise_similarity(CYBER_DEALS, CYBER_TOOLS.get("title"))["similarity"] < 0.6
    sim = creative.concept_similarity(CYBER_DEALS, CYBER_TOOLS, topic="Edit Gta")
    assert sim["same_direction"] and sim["shared_evidence"] == 1.0
    assert any("payoff" in r for r in sim["reasons"])
    # A different subject and act is a new direction, with the reason why.
    other = creative.concept_similarity(LUCIA_SYNC, CYBER_TOOLS, topic="Edit Gta")
    assert not other["same_direction"] and other["similarity"] < 0.25


def test_is_new_direction_against_the_channel_ideas():
    verdict = creative.is_new_direction(CYBER_DEALS, [CYBER_TOOLS], topic="Edit Gta")
    assert verdict["new_direction"] is False
    assert verdict["closest"][0]["title"] == CYBER_TOOLS["title"]
    assert "repeats" in verdict["reasons"][0]
    fresh = creative.is_new_direction(LUCIA_SYNC, [CYBER_TOOLS, GTA_VIEWS], topic="Edit Gta")
    assert fresh["new_direction"] is True and fresh["reasons"]
    # The identical concept on another channel (run e8fe7bf2) is no new direction.
    assert creative.is_new_direction(dict(CYBER_TOOLS), [CYBER_TOOLS])["new_direction"] is False


def test_near_duplicate_gate_compares_concepts_when_prior_has_them():
    deals = dict(CYBER_DEALS)
    _editorial, block = qualification.score(deals, [], [], None, [CYBER_TOOLS])
    assert "near_duplicate_premise" in block["gates"]
    assert block["creative_quality"]["near_duplicates"][0]["basis"] == "concept"
    _editorial, block = qualification.score(dict(LUCIA_SYNC), [], [], None, [CYBER_TOOLS])
    assert "near_duplicate_premise" not in block["gates"]


def test_a_shopping_roundup_is_not_a_new_capability():
    # "Editor's update: Cyber Monday is over" was labelled NEW_CAPABILITY and
    # became the only lens the GTA runs could build on.
    assert "NEW_CAPABILITY" not in creative.evidence_lens(GUARDIAN)
    assert creative.lens_brief([GUARDIAN]) == ""


def test_products_said_to_come_from_a_source_that_never_mentions_them():
    findings = creative.explain_defects(CYBER_TOOLS)
    mismatch = [f for f in findings if f["code"] == "EVIDENCE_MISMATCH"]
    assert mismatch and "ai editing" in mismatch[0]["reason"] and mismatch[0]["evidence_ids"] == ["e1"]
    assert "EVIDENCE_MISMATCH" in creative.defects(CYBER_DEALS)
    # A source that does mention what is selected is fine.
    roundup = dict(GUARDIAN, summary="Our pick of AI editing software deals: Descript, CapCut Pro and Runway.")
    ok = concept(CYBER_TOOLS["title"], [roundup, LUCIA], premise=CYBER_TOOLS["concept"]["premise"],
                 demonstration=CYBER_TOOLS["concept"]["demonstration"],
                 visible=CYBER_TOOLS["concept"]["visible_result"], promise=CYBER_TOOLS["promise"])
    assert not [f for f in creative.explain_defects(ok) if f["code"] == "EVIDENCE_MISMATCH"]


def test_an_audience_metric_payoff_is_not_filmable():
    findings = [f for f in creative.explain_defects(GTA_VIEWS) if f["code"] == "IMPLAUSIBLE_PRODUCTION"]
    assert findings and "audience metric" in findings[0]["reason"] and findings[0]["fixable"]
    assert "IMPLAUSIBLE_PRODUCTION" not in creative.defects(LUCIA_SYNC)


def test_montage_is_a_subject_and_a_point_release_implies_its_predecessor():
    # job 1c61a362: the B&W street-photo montage is what the Reddit user asked about.
    c = cand("Recreating a B&W Street Photo Montage in DaVinci Resolve, timed against the Reddit reference")
    assert "GENERIC_TOPIC" not in creative.defects(c)
    assert "GENERIC_TOPIC" in creative.defects(cand("GTA 6 edits montage"))
    # job 6d205256: "21.2 and 21.2.1" — 21.2.1 implies 21.2.
    records = [dict(STUDIO_VIDEO, summary="the new DaVinci Resolve for iPad Version 21.2.1")]
    both = cand("Rendering one Fusion comp on Resolve 21.2 and 21.2.1", [RELEASE])
    assert creative.unsupported_versions(both, records) == []


# Real FIXABLE concept: job 796c9b66, run ceb6cbec.
MOTION_REBUILD = concept(
    "I rebuilt 3 MotionVFX transitions in pure Fusion 89 days before the deadline and timed each one",
    [MOTION_VIDEO, RELEASE], angle="OUTDATED_TUTORIAL",
    premise="The MotionVFX support sunset forces every Resolve editor to decide which effects are "
            "worth rebuilding, and nobody has yet published side-by-side timing data for the "
            "native replacements.",
    demonstration="On camera the creator opens a Resolve timeline with three MotionVFX transitions, "
                  "deletes each one, and rebuilds it with Fusion nodes (Merge, TimeWarp, and a "
                  "custom track-matte chain), recording a stopwatch for every rebuild and comparing "
                  "the output frame-by-frame.",
    visible="A three-row table showing each transition's original name, the Fusion node stack that "
            "replaces it, and the stopwatch time for the rebuild, plus a side-by-side rendered clip "
            "for each.",
    promise="The viewer walks away with three rebuilt transition nodes, the exact time each rebuild "
            "took, and a go/no-go call for every project that still uses MotionVFX.")


def test_triage_separates_fixable_wording_from_a_bad_idea():
    result = creative.triage(MOTION_REBUILD, [MOTION_VIDEO])
    assert result["verdict"] == "FIXABLE"
    assert result["suggested_title"] == ("Rebuilding 3 MotionVFX transitions in pure Fusion 89 days "
                                         "before the deadline and timing each one")
    assert any("I rebuilt" in fix for fix in result["fixes"])
    advice = creative.retry_advice(MOTION_REBUILD, [MOTION_VIDEO])
    assert advice[0].startswith("keep the concept; retitle as a proposal")
    # job 1c61a362: the clause with the invented crash is dropped.
    crash = cand("I Threw 200 Raw 4K Clips at DaVinci Resolve 21.21 and It Crashed at Clip 143", [RELEASE])
    assert creative.proposal_title(crash) == "Throwing 200 Raw 4K Clips at DaVinci Resolve 21.21"
    # A listicle copied from a video is a bad idea, not a wording problem.
    listicle = cand("Top 5 Beginner Mistakes in DaVinci Resolve iPad and How to Fix Them",
                    [{"id": "e13", "authority": "video", "url": "https://y.test/13",
                      "title": "Top 5 Beginner Mistakes DaVinci Resolve iPad!"}])
    assert creative.triage(listicle)["verdict"] == "REJECT"
    # A sourcing gate alone is fixable; a sound concept with nothing wrong is accepted.
    assert creative.triage(LUCIA_SYNC, GTA_EVIDENCE, ["video_only_evidence"])["verdict"] == "FIXABLE"
    assert creative.triage(LUCIA_SYNC, GTA_EVIDENCE)["verdict"] == "ACCEPT"
    assert creative.triage(CYBER_TOOLS, GTA_EVIDENCE)["verdict"] == "REJECT"


def test_research_again_steer_points_away_from_the_repeated_premise():
    rejected = [dict(GTA_VIEWS, gates=["video_only_evidence"],
                     creative_defects=["UNVERIFIED_OUTCOME_CLAIM"])]
    steer = creative.research_again_steer([CYBER_TOOLS], rejected, GTA_EVIDENCE, topic="Edit Gta")
    assert steer["avoid"][0]["title"] == CYBER_TOOLS["title"]
    assert "Guardian's Cyber Monday list" in steer["avoid"][0]["demonstration"]
    assert "rejected" in steer["avoid"][1]["why"]
    # The deals roundup cannot anchor a GTA idea; e3 and e4 were never built on.
    assert [o["id"] for o in steer["off_topic_evidence"]] == ["e1"]
    assert set(steer["unused_evidence_ids"]) == {"e3", "e4"}
    assert steer["unexplored_lenses"] and 2 <= len(steer["questions"]) <= 3
    assert all("e1" not in q for q in steer["questions"])
    prompt = steer["prompt"]
    assert "Do not reuse these premises" in prompt
    # Creative Playbook: concept-level directions to unused archetypes.
    assert "unused archetypes" in prompt and steer["directions"]
    assert all(d["archetype"] not in steer["archetypes_used"] for d in steer["directions"])
    assert "Do not anchor a concept on: e1" in prompt and "Questions to investigate" in prompt
    assert creative.research_again_steer([], [], [])["prompt"].strip().startswith("Research again")


def test_rank_premises_writes_the_strongest_distinct_premise_first():
    ranked = creative.rank_premises([CYBER_DEALS, LUCIA_SYNC, GTA_VIEWS], GTA_EVIDENCE,
                                    prior=[CYBER_TOOLS], topic="Edit Gta")
    assert ranked[0]["title"] == LUCIA_SYNC["title"] and ranked[0]["verdict"] == "ACCEPT"
    assert ranked[-1]["verdict"] == "REJECT"
    assert {"audience_relevance", "curiosity", "originality", "feasibility", "evidence"} <= set(
        ranked[0]["scores"])
    assert all(s["reasons"] for s in ranked[0]["scores"].values())
    deals = next(e for e in ranked if e["title"] == CYBER_DEALS["title"])
    assert deals["scores"]["originality"]["score"] <= 2
    # A rewording of a stronger premise in the same set drops below it.
    twin = dict(LUCIA_SYNC, title="AI Auto-Sync vs. Manual Keyframing on a Slowed GTA 6 Lucia Edit")
    ranked = creative.rank_premises([twin, LUCIA_SYNC], GTA_EVIDENCE, topic="Edit Gta")
    assert ranked[1]["duplicate_of"] is not None


def _finished_idea(**overrides):
    narration = ("This beat walks through the same thirty second clip, first with the automatic "
                 "sync and then by hand, and the timer on screen keeps running so the viewer can "
                 "see exactly where each method spends its time and where it needs a fix. ") * 2
    beats = [{"beat": f"Beat {i}", "narration": narration,
              "visual": "Split-screen of both timelines with a running timer", "duration_seconds": 40}
             for i in range(7)]
    script = {"hook": "Can an auto-sync tool cut a slowed GTA 6 edit as well as keyframes?",
              "narrative": beats, "recording_prep": ["Export the 30-second clip", "Set the timer overlay"],
              "demo_requirements": ["Both timelines visible"], "thumbnail_concept": "Two timelines and a stopwatch",
              "shot_list": ["Timeline A", "Timeline B"], "broll_requirements": ["Screen capture"],
              "alternative_titles": ["Auto-sync vs keyframes", "Slowed GTA 6 edit: two ways"]}
    idea = {**LUCIA_SYNC, "script": script,
            "claims": [{"text": "The song is Love Me Not", "source_ids": ["e2"], "status": "SUPPORTED"}]}
    idea.update(overrides)
    return idea


def test_completeness_names_every_missing_item():
    assert creative.completeness(_finished_idea())["complete"] is True
    empty = creative.completeness({**LUCIA_SYNC, "script": {}})
    assert not empty["complete"]
    assert {m["item"] for m in empty["missing"]} >= {
        "narration", "recording_plan", "thumbnail_concepts", "production_materials"}
    pending = _finished_idea()
    pending["script"] = dict(pending["script"], package_pending=["thumbnail_concept"])
    assert "thumbnail_concepts" in {m["item"] for m in creative.completeness(pending)["missing"]}
    unsourced = _finished_idea(sources=[], claims=[{"text": "It saves 3 hours", "status": "UNSUPPORTED"}])
    reasons = [m["reason"] for m in creative.completeness(unsourced)["missing"] if m["item"] == "evidence_links"]
    assert any("cites no source" in r for r in reasons) and any("cite no evidence" in r for r in reasons)


def test_completeness_refuses_an_invented_outcome():
    # idea f286dd35 (run 2aa4ac9b): a result in the title and in the narration.
    idea = _finished_idea(title="DaVinci Resolve 21.2.1 iPad: the new feature that cuts editing time in half")
    idea["script"]["narrative"][0] = dict(idea["script"]["narrative"][0], narration=(
        idea["script"]["narrative"][0]["narration"] + " The old workflow took me 15 minutes to complete."))
    result = creative.completeness(idea)
    honest = [m["reason"] for m in result["missing"] if m["item"] == "honest_outcome"]
    assert len(honest) == 2 and result["checks"]["honest_outcome"] is False


def test_rank_qualified_scripts_the_strongest_and_never_drops_one():
    from app import intelligence
    early = {"title": "Early idea already on screen", "angle": "a"}
    weak = {"title": "Tips", "angle": "b"}
    strong = {"title": "Timing one iPad export of a 10-minute edit",
              "angle": "c", "promise": "The export minutes, on a timer",
              "concept": {"premise": "Whether one iPad export of a real 10-minute edit finishes "
                                      "before the desktop export, timed on screen.",
                          "demonstration": "Export the same 10-minute edit on the iPad with a timer running.",
                          "visible_result": "A timer beside the finished export",
                          "audience_problem": "Editors do not know if the iPad export is usable.",
                          "experiment_status": "PROPOSED_EXPERIMENT"}}
    out = intelligence._rank_qualified([early, weak, strong], [], [], "video editing", lead=True)
    assert out[0] is strong
    assert len(out) == 3 and {id(c) for c in out} == {id(early), id(weak), id(strong)}
    assert all("premise_rank" in c for c in out)
    assert "audience_relevance" in out[0]["premise_rank"]["reasons"]
    assert "evidence" in out[0]["premise_rank"]["reasons"]
    # One concept is already ordered.
    assert intelligence._rank_qualified([early], [], [], "x", lead=True) == [early]


def test_evidence_score_ranks_an_official_cite_ahead_of_video_only():
    official_rec = {"id": "e1", "authority": "official", "title": "FOMC statement",
                    "url": "https://www.federalreserve.gov/p1",
                    "summary": "FOMC statement: twelve votes set the mortgage rate in one sentence."}
    video_rec = {"id": "e2", "authority": "video", "title": "Fed rates explained",
                 "url": "https://www.youtube.com/watch?v=abc123",
                 "summary": "A video that names the FOMC mortgage sentence but never quotes it."}
    # Premise must not restate the source summary (that zeros originality via
    # COPIED_CONCEPT) — only cite it.
    premise = ("Most explainers talk about 'the Fed' as one person; walk the "
               "named votes on screen and show which line lenders actually use.")
    demo = ("Open the statement PDF, highlight the rate line, cut to a lender "
            "quote screen that moved the same hour.")

    def row(title, ref):
        return {"title": title, "angle": demo, "promise": "A marked-up statement",
                "concept": {"premise": premise, "demonstration": demo,
                            "visible_result": "The marked statement beside the quote",
                            "experiment_status": "OBSERVED_EXTERNAL_RESULT"},
                "evidence_refs": [ref], "sources": [ref["url"]]}

    official = row("Which FOMC line lenders used the hour mortgages jumped", official_rec)
    video = row("Watching a Fed explainer that never opens the statement", video_rec)
    assert creative.evidence_score(official, [official_rec])["score"] > creative.evidence_score(
        video, [video_rec])["score"]
    ranked = creative.rank_premises(
        [video, official], [official_rec, video_rec],
        creator={"niche": "mortgage rates", "audience": "home buyers"})
    assert ranked[0]["title"] == official["title"]
    assert ranked[0]["scores"]["evidence"]["score"] > ranked[1]["scores"]["evidence"]["score"]


def test_rank_qualified_falls_back_to_the_given_order_on_error(monkeypatch):
    from app import creative, intelligence

    def boom(*a, **k):
        raise RuntimeError("ranker failed")
    monkeypatch.setattr(creative, "rank_premises", boom)
    items = [{"title": "a"}, {"title": "b"}, {"title": "c"}]
    assert intelligence._rank_qualified(items, [], [], "t", lead=False) == items


def test_tutorial_and_boring_premises_fail_and_entertaining_ones_pass():
    technical = cand(
        "How PostgreSQL WAL replay works under the hood",
        premise="A technical explanation of how write-ahead log replay works.",
        demonstration="Walk through the internals and explain each step.")
    assert "TECHNICAL_EXPLANATION" in creative.defects(technical)

    summary = cand(
        "A full overview of the new video editor release",
        premise="A product summary of specs and features in the new editor.")
    assert "BORING_SUMMARY" in creative.defects(summary)

    article = cand(
        "Seven tips this article recommends for a faster export",
        premise="The article recommends seven export tips.")
    assert "ARTICLE_RECOMMENDATION" in creative.defects(article)

    trial = cand(
        "I try the new AI video editor",
        premise="I try the new editor and talk through the menus.")
    assert "PREDICTABLE_TRY" in creative.defects(trial)

    tutorial = cand(
        "How to install the proxy workflow step by step",
        demonstration="A step-by-step tutorial on how to use it.")
    assert "GENERIC_TUTORIAL" in creative.defects(tutorial)

    joke = cand(
        "The autocomplete that finishes your insults",
        premise="A phone's autocomplete has been taking the other side of every argument.",
        humor_mechanism="random jokes")
    assert "EMPTY_HUMOR" in creative.defects(joke)

    allowed = cand(
        "I try the toaster that misunderstands the brief",
        premise="The toaster misunderstands a color grade and answers back.",
        humor_mechanism="the toaster thinks it is the colorist")
    assert "PREDICTABLE_TRY" not in creative.defects(allowed)

    entertaining = cand(
        "The autocomplete that finishes your insults",
        premise="A phone's autocomplete has been taking the other side of every argument.",
        demonstration="Type one ordinary sentence and reveal the suggestion that picks a fight.",
        visible_result="The rude suggestion beside the setting that caused it.",
        unique_contribution="Treats the suggestion as a character who misunderstood the sentence.",
        humor_mechanism="the phone thinks it is in the argument",
        archetype="HIDDEN_DISCOVERY",
        effort="quick",
    )
    assert creative.defects(entertaining) == []

    reversal = cand(
        "A toaster grades one photo and the photo grades it back",
        premise="The toaster thinks it is the colorist, and the photo gets the last word.",
        demonstration="Reveal the toaster prompt and the photo's reply on one screen.",
        visible_result="The prompt and the reply, side by side.",
        unique_contribution="The tool and the picture swap who is doing the grading.",
        humor_mechanism="role reversal: the photo judges the toaster",
        archetype="TRANSFORMATION",
        effort="quick",
    )
    assert creative.defects(reversal) == []


def test_channel_creative_dna_replaces_the_default_identity():
    from app import playbook

    default = playbook.creative_dna(None)
    assert default["identity"] == "Making technology unexpectedly entertaining"
    assert "humorous" in default["personality"]
    custom = playbook.creative_dna({
        "creative_dna": {"identity": "from profile"},
        "persona": {"creative_dna": {
            "identity": "Making kitchens unexpectedly entertaining",
            "subject": "cooking",
        }},
    })
    assert custom["identity"] == "Making kitchens unexpectedly entertaining"
    assert custom["subject"] == "cooking"
    assert "playful" in custom["personality"]
    text = creative.concept_instruction({"persona": {"creative_dna": {
        "identity": "Making kitchens unexpectedly entertaining",
    }}})
    assert "Making kitchens unexpectedly entertaining" in text
    assert "Making technology unexpectedly entertaining" not in text
    gates = qualification.hard_gates(
        cand("How PostgreSQL WAL replay works under the hood",
             premise="An explanation of how replay works under the hood."),
        None, [])
    # cand() has no sources, so fabricated_evidence is also present. A
    # technical explainer is a repairable format weakness, not an integrity block.
    assert "technical_explanation" not in gates
    _ed, block = qualification.score(
        cand("How PostgreSQL WAL replay works under the hood",
             premise="An explanation of how replay works under the hood."),
        [], [], None, [])
    assert "technical_explanation" in block["repairable"]


def test_existing_concepts_carry_the_concept_not_only_the_title(monkeypatch):
    from app import ideas, intelligence
    rows = [{"title": "Old idea", "angle": "x", "status": "draft", "promise": "p",
             "sources": ["https://a.example/1", 3],
             "concept": {"premise": "same premise", "demonstration": "demo", "other": "drop"}}]
    monkeypatch.setattr(ideas, "list_ideas", lambda **k: rows if k.get("status") is None else [])
    out = intelligence._existing_concepts({"id": "u"}, "c")
    assert out[0]["concept"] == {"premise": "same premise", "demonstration": "demo"}
    assert out[0]["sources"] == ["https://a.example/1"] and out[0]["promise"] == "p"


def test_a_flat_topic_is_gated_low_curiosity_but_a_real_question_is_not():
    """Owner direction 2026-12-05: any idea, but it must read as a curious video."""
    refs = [{"id": "e1", "authority": "authoritative", "url": "https://a.test/1",
             "title": "Render cache benchmark"}]
    flat = qualification.score(
        cand("Video editing software",
             premise="An overview of video editing software and its features.",
             demonstration="Show the interface.",
             visible_result="A screen recording of menus.",
             unique_contribution="A general introduction."),
        refs, [], None, [])
    assert "low_curiosity" in flat[1]["repairable"]

    curious = qualification.score(
        cand("Why does the same export take twice as long on one drive?",
             premise="Does the same timeline export faster when the render cache "
                     "sits on a second drive than on the system drive?",
             demonstration="Export one identical timeline twice, on camera.",
             visible_result="A two-row table of export times, filled in on camera.",
             unique_contribution="Measured on this machine, not cited."),
        refs, [], None, [])
    assert "low_curiosity" not in curious[1]["repairable"]


def test_a_cited_but_unwatchable_subject_is_gated_no_viewer_experience():
    """Mission 031: citations and relevance are not an interesting viewer experience."""
    refs = [{"id": "e1", "authority": "authoritative", "url": "https://a.test/1",
             "title": "Coding agent troubleshooting guide"}]
    flat = cand("Why AI coding tools fail outside the terminal", refs,
                premise="An explanation of why coding agents depend on a terminal, "
                        "covering the main failure modes.",
                demonstration="Show the documentation and a terminal window.",
                visible_result="A screen recording of the settings page.",
                unique_contribution="A general explanation of the dependency.")
    flat["promise"] = "A clear understanding of the dependency."
    scored = qualification.score(flat, refs, [], None, [])
    assert "no_viewer_experience" in scored[1]["repairable"]

    filmable = qualification.score(
        cand("I removed the terminal from my AI coding agent and timed what broke",
             refs,
             premise="Does an AI coding agent still complete the same task when "
                     "the terminal is taken away?",
             demonstration="Run one identical task with and without a terminal, "
                           "on camera, and time both.",
             visible_result="A two-row table of task success and time, filled in "
                            "on camera.",
             unique_contribution="Measured on this machine, not described."),
        refs, [], None, [])
    assert "no_viewer_experience" not in filmable[1]["repairable"]


def test_a_self_declared_explanation_is_not_excused_by_experiment_status():
    """A small model labels explanations PROPOSED_EXPERIMENT to earn the
    original-experiment exemption. An understanding-only visible result is not
    an observable experiment, so the gate still applies."""
    refs = [{"id": "e1", "authority": "authoritative", "url": "https://a.test/1",
             "title": "Harbor app release"}]
    explanation = cand(
        "Why Apple's New Mac App Could Change Local AI Forever", refs,
        premise="Apple's new Harbor app is making local AI models more accessible — "
                "but what does that mean for developers?",
        demonstration="Exploring Apple's Harbor app and how it handles local AI models.",
        visible_result="Understanding how Harbor could change the way developers "
                       "work with local AI.",
        unique_contribution="A practical look at Apple's new tool.")
    explanation["concept"]["experiment_status"] = "PROPOSED_EXPERIMENT"
    explanation["concept"]["archetype"] = "HIDDEN_DISCOVERY"
    explanation["promise"] = "A clear understanding of what Harbor changes."
    scored = qualification.score(explanation, refs, [], None, [])
    assert "no_viewer_experience" in scored[1]["repairable"]

    observable = cand(
        "Can a model direct a coherent scene from two words?", refs,
        premise="Can a model direct a coherent scene from two words?",
        demonstration="Screen-record the generator and show the render.",
        visible_result="The rendered clip, shown in full.",
        unique_contribution="Tests the floor of the tool, not its showcase.")
    observable["concept"]["experiment_status"] = "PROPOSED_EXPERIMENT"
    observable["concept"]["archetype"] = "absurd_constraint"
    observable["promise"] = "A clear read on what the tool can and cannot do."
    scored_ok = qualification.score(observable, refs, [], None, [])
    assert "no_viewer_experience" not in scored_ok[1]["repairable"]


def test_the_curiosity_gate_has_actionable_advice():
    from app import intelligence

    assert "curious video" in intelligence.REJECTION_ADVICE["low_curiosity"]


def test_reach_potential_is_scored_and_ranks_a_mass_appeal_idea_first():
    """Owner direction 2026-12-05: an idea should have million-view *potential*.

    Scored and used for ranking only — it is an editorial assessment, never a
    prediction and never a promise of a number.
    """
    refs = [{"id": "e1", "authority": "authoritative", "url": "https://a.test/1",
             "title": "Benchmark"}]
    broad = cand("Why does every phone throttle after ten minutes?",
                 premise="Does every phone throttle after ten minutes of "
                         "recording, or is it just this one?",
                 demonstration="Record ten minutes on four phones, on camera.",
                 visible_result="A four-row table of when each phone throttled.",
                 unique_contribution="Tested four phones, not one.")
    niche = cand("A note about one DaVinci Resolve cache setting",
                 premise="An overview of one cache setting in one editor.",
                 demonstration="Show the setting.",
                 visible_result="A screenshot of the setting.",
                 unique_contribution="A single setting.")
    ranked = creative.rank_premises([niche, broad], refs)
    assert ranked[0]["index"] == 1
    scores = creative.quality_scores(broad, refs)
    assert "reach_potential" in scores
    assert scores["reach_potential"]["score"] >= 2


def test_a_title_promising_views_is_a_defect():
    c = cand("This trick got a million views")
    assert "GENERIC_TITLE" in creative.defects(c) or creative.GENERIC_TITLE.search(c["title"])


def test_reach_potential_is_never_presented_as_a_prediction():
    """The score's own reasons must not claim an outcome or a number."""
    refs = [{"id": "e1", "authority": "authoritative", "url": "https://a.test/1",
             "title": "Benchmark"}]
    c = cand("Why does every phone throttle after ten minutes?",
             premise="Does every phone throttle after ten minutes of recording?",
             demonstration="Record on four phones.", visible_result="A table.",
             unique_contribution="Four phones.")
    reasons = " ".join(creative.quality_scores(c, refs)["reach_potential"]["reasons"])
    assert "views" not in reasons.lower()


def _with_hook(candidate: dict, hook: str) -> dict:
    """`cand()` takes concept fields; the pipeline's hook is a top-level field."""
    out = dict(candidate)
    out["hook"] = hook
    return out


def test_the_hook_counts_as_the_question_not_only_the_premise():
    """Measured 2026-12-05: the model put the question in the hook and a flat
    statement in the premise, and scoring only the premise gave all 12 stored
    concepts curiosity 0 — so the gate rejected everything and burned two extra
    model rounds."""
    flat = _with_hook(
        cand("AI probes", premise="How an AI probe is built and what it reports."),
        "A look at AI probes.")
    assert creative.quality_scores(flat)["curiosity"]["score"] == 0

    questioned = _with_hook(
        cand("AI probes", premise="How an AI probe is built and what it reports."),
        "Why does your AI probe change when you ask a different question?")
    assert creative.quality_scores(questioned)["curiosity"]["score"] >= 1


def test_the_calibrated_floor_keeps_a_real_question_and_rejects_a_subject():
    refs = [{"id": "e1", "authority": "authoritative", "url": "https://a.test/1",
             "title": "Probe study"}]
    asked = qualification.score(
        _with_hook(cand("Why does your probe change with the question?",
                        premise="What an AI probe reports and how it is built."),
                   "Why does your AI probe change when you ask a different question?"),
        refs, [], None, [])
    assert "low_curiosity" not in asked[1]["repairable"]
    flat = qualification.score(
        _with_hook(cand("AI probes",
                        premise="How an AI probe is built and what it reports."),
                   "A look at AI probes."),
        refs, [], None, [])
    assert "low_curiosity" in flat[1]["repairable"]


# --- Mission 031.1: the independent viewer critic ---------------------------------

def test_the_viewer_critic_refuses_an_explanation_dressed_as_an_experiment():
    """The edition's lead scored editorial 87.5 and was an explanation: "Exploring
    Apple's Harbor app". A declared PROPOSED_EXPERIMENT archetype did not make it
    a video, so the critic is a separate read from the declared status."""
    explanation = cand(
        "Why Apple's New Mac App Could Change Local AI Forever",
        premise="Apple's new Harbor app is making local AI models more accessible — "
                "but what does that mean for developers?",
        demonstration="Exploring Apple's Harbor app and how it handles local AI models.",
        visible_result="Understanding how Harbor could change the way developers "
                       "work with local AI.",
        unique_contribution="A practical look at Apple's new tool.",
        promise="A clear understanding of what Harbor changes for developers.")
    explanation["promise"] = "A clear understanding of what Harbor changes for developers."
    critic = creative.viewer_critic(explanation)
    assert critic["watchable"] is False
    assert "payoff" in critic["critical"]
    assert critic["verdict"] == "WEAK"

    real = cand(
        "I Made an AI Watch My Most Boring Gameplay and It Found the Only Fun Second",
        premise="Can a local model find the one watchable second in ten hours of "
                "boring gameplay?",
        demonstration="Feed a real ten-hour capture to the local model, then play "
                      "its three proposed clips back to back.",
        visible_result="Three rendered clips, shown in full, with the model's scores.",
        unique_contribution="The picks are played, not described.",
        surprise="The model's top pick is the quietest minute, not the boss fight.",
        creator_action="Open the model, drag the capture in, press run, play the clips.")
    critic_real = creative.viewer_critic(real)
    assert critic_real["watchable"] is True
    assert "visual_interest" not in critic_real["critical"]


def test_a_simulation_claiming_proof_is_a_hard_gate():
    """A simulation is legitimate; presenting it as proof of real software
    behaviour is not. The class is declared, and the claim is read literally."""
    simulation = cand(
        "I Simulated a 10x Faster Render and the Numbers Prove It",
        premise="Does a simulated GPU pipeline render faster?",
        demonstration="Draw a simulated pipeline and animate the render time.",
        visible_result="An animated chart that proves the new pipeline is 10x faster.",
        unique_contribution="A simulation of the pipeline.",
        experiment_class="ILLUSTRATIVE_SIMULATION",
        experiment_status="PROPOSED_EXPERIMENT")
    assert creative.experiment_class(simulation) == "ILLUSTRATIVE_SIMULATION"
    assert creative.simulation_presented_as_proof(simulation) is True
    scored = qualification.score(simulation, [PRINCETON], [], None, [])
    assert "simulation_as_proof" in scored[1]["gates"]

    labelled = cand(
        "What a 10x Faster Render Would Look Like (A Simulation)",
        premise="Does a simulated GPU pipeline render faster?",
        demonstration="Draw a simulated pipeline and animate a hypothetical render time.",
        visible_result="An animated chart of a hypothetical render time.",
        unique_contribution="Shows the shape of the trade-off, not a measurement.",
        experiment_class="ILLUSTRATIVE_SIMULATION")
    assert creative.simulation_presented_as_proof(labelled) is False


def test_only_a_real_experiment_class_is_excused_from_the_viewer_experience_gate():
    """The exemption is not a declared archetype. A visual explanation that only
    promises an understanding is gated; a real tool experiment is not."""
    explanation = cand(
        "A Clear Picture of How Local Models Work",
        premise="How local models work and what they change for developers.",
        demonstration="Explain the pipeline with diagrams.",
        visible_result="Understanding of how the pipeline works.",
        unique_contribution="A clear explanation.",
        experiment_class="VISUAL_EXPLANATION")
    explanation["concept"]["experiment_status"] = "PROPOSED_EXPERIMENT"
    explanation["concept"]["archetype"] = "HIDDEN_DISCOVERY"
    scored = qualification.score(explanation, [PRINCETON], [], None, [])
    assert "no_viewer_experience" in scored[1]["repairable"]

    real = cand(
        "I Ran the Same Model on Three Machines and Timed Every Token",
        premise="Does a local model run faster on the machine that made it?",
        demonstration="Run the same prompt on three machines and read the token rate "
                      "from the terminal.",
        visible_result="A three-row table of measured token rates.",
        unique_contribution="Measured on camera, not quoted.",
        experiment_class="REAL_TOOL_EXPERIMENT")
    scored_ok = qualification.score(real, [PRINCETON], [], None, [])
    assert "no_viewer_experience" not in scored_ok[1]["repairable"]
