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
                           "audience_relevance", "feasibility"}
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
