"""Creative intelligence: concept completeness, deterministic critic, diversity."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

from app import creative  # noqa: E402

# A proposal: it names what the video will test, not what it found.
SPECIFIC = {
    "title": "Breaking Django migrations five ways on purpose and fixing each one",
    "angle": "deliberately trigger five distinct migration failures and fix each",
    "audience": "Urdu-speaking beginners",
    "promise": "match any migration error to a fix in under three minutes",
    "concept": {
        "audience_problem": "beginners hit the same migration error repeatedly and lose hours",
        "premise": "tutorials only show a clean migration, so a beginner has no model of a broken state",
        "demonstration": "trigger five distinct failures, show the exact error, run the fix, confirm with showmigrations",
        "visible_result": "a five-row table of error, cause, fix command and stopwatch",
        "viewer_transformation": "the viewer can read any migration error and apply a fix",
        "unique_contribution": "breaks a working project five times in one sitting, in Urdu",
    },
}

# The same concept, titled as if the experiment had already been run.
ASSERTED = {
    **SPECIFIC,
    "title": "I broke Django migrations 5 ways and fixed each one in under 3 minutes",
}

GENERIC = {
    "title": "Python Interview Questions and Answers for Beginners",
    "angle": "learn common interview questions",
    "audience": "beginners",
    "promise": "you'll learn to answer common questions",
    "concept": {
        "audience_problem": "beginners need practice",
        "premise": "beginners need a structured way to practice",
        "demonstration": "a video tutorial with explanations",
        "visible_result": "a comprehensive video",
        "viewer_transformation": "you'll gain confidence",
        "unique_contribution": "a comprehensive resource",
    },
}


def test_specific_title_scores_higher_than_a_broad_subject():
    assert creative.title_specificity(SPECIFIC["title"]) >= 3
    assert creative.title_specificity(GENERIC["title"]) <= 1


def test_developed_concept_has_no_deterministic_defect():
    assert creative.defects(SPECIFIC) == []


def test_broad_subject_is_rejected_even_with_the_fields_filled():
    defects = creative.defects(GENERIC)
    assert "GENERIC_TOPIC" in defects
    assert "WEAK_VIEWER_PROMISE" in defects
    assert "NO_DIFFERENTIATION" in defects


def test_missing_concept_is_a_generic_topic():
    defects = creative.defects({"title": "A guide to Python", "angle": "x", "promise": "y"})
    assert "GENERIC_TOPIC" in defects


def test_clickbait_title_without_a_demonstration_is_flagged():
    candidate = {
        "title": "I measured which ORM is 10x faster",
        "angle": "a comparison",
        "promise": "know which to pick",
        "concept": {
            "audience_problem": "a real friction",
            "premise": "a specific premise",
            "demonstration": "",
            "visible_result": "",
            "viewer_transformation": "pick the faster one",
            "unique_contribution": "measured on real data",
        },
    }
    assert "CLICKBAIT_MISMATCH" in creative.defects(candidate)


def test_copied_concept_is_flagged_against_existing_titles():
    defects = creative.defects(SPECIFIC, existing_titles=[SPECIFIC["title"]])
    assert "COPIED_CONCEPT" in defects


def test_diversity_flags_near_duplicate_titles():
    a = {"title": "I broke Django migrations 5 ways", "concept": {"demonstration": "trigger five failures"}}
    b = {"title": "I broke Django migrations 5 ways again", "concept": {"demonstration": "trigger five failures"}}
    report = creative.diversity([a, b, SPECIFIC])
    assert report["near_duplicates"]
    assert report["diverse"] is False


def test_concept_score_is_a_distinct_signal():
    assert creative.concept_score(SPECIFIC) == 4
    assert creative.concept_score(GENERIC) <= 1


def test_proposed_experiment_with_an_asserted_outcome_is_pending():
    candidate = {
        **ASSERTED,
        "concept": {**ASSERTED["concept"], "experiment_status": "PROPOSED_EXPERIMENT"},
    }
    assert creative.outcome_pending(candidate) is True


def test_verified_or_observed_outcomes_are_not_pending():
    for status in ("VERIFIED_COMPLETED_EXPERIMENT", "OBSERVED_EXTERNAL_RESULT",
                   "CREATOR_SUPPLIED_EXPERIENCE"):
        candidate = {
            **ASSERTED,
            "concept": {**ASSERTED["concept"], "experiment_status": status},
        }
        assert creative.outcome_pending(candidate) is False


def test_an_invented_outcome_is_rejected_before_a_script_is_paid_for():
    # The pattern from a real owner run: "I dropped Resolve … and 2 settings
    # broke my export" on an experiment nobody had run.
    assert "UNVERIFIED_OUTCOME_CLAIM" in creative.defects(ASSERTED)
    verified = {**ASSERTED, "concept": {**ASSERTED["concept"],
                                        "experiment_status": "VERIFIED_COMPLETED_EXPERIMENT"}}
    assert "UNVERIFIED_OUTCOME_CLAIM" not in creative.defects(verified)


def test_numbers_and_question_marks_are_not_specificity():
    plain = "Why Django migrations fail on a database restored from a backup"
    dressed = "Why 7 Django migrations fail on a database restored from a backup?"
    assert creative.title_specificity(plain) == creative.title_specificity(dressed)


def test_a_proposal_scores_like_a_claimed_result():
    # The scoring must not push the model toward stating results it lacks.
    proposal = "Breaking Django migrations five ways on purpose and fixing each one"
    claimed = "I broke Django migrations five ways and fixed each one"
    assert creative.title_specificity(proposal) >= creative.title_specificity(claimed)


def test_named_subject_detection():
    assert creative.names_subject("Rendering a DaVinci Resolve timeline on a laptop")
    assert creative.names_subject("Why the ORM issues an extra query")
    assert creative.names_subject("moving a project from Django 3 to Django 5")
    assert not creative.names_subject("this one simple editing trick")
    # Title Case capitalises every word, so it alone is not a named subject.
    assert not creative.names_subject("The Secret Editing Trick Pros Use")


def test_a_proposal_without_an_asserted_result_is_not_pending():
    candidate = {
        "title": "A practical way to check Django migrations before deploying",
        "concept": {"visible_result": "a short checklist", "experiment_status": "PROPOSED_EXPERIMENT"},
    }
    assert creative.outcome_pending(candidate) is False


def test_merge_defects_unions_deterministic_and_model_reasons():
    merged = creative.merge_defects(SPECIFIC, ["REPETITIVE_FORMAT"])
    assert merged == ["REPETITIVE_FORMAT"]


def test_critique_merges_a_model_defect(monkeypatch):
    def fake_run_ai(user, page, kind, system, prompt, schema, model=None,
                    durable=False, **kwargs):
        return {"criticisms": [{"index": 0, "defect": "NO_DIFFERENTIATION",
                                "reason": "the premise is not specific"}]}, False

    monkeypatch.setattr(creative, "run_ai", fake_run_ai)
    criticisms, fallback = creative.critique({}, [SPECIFIC], [])
    assert fallback is False
    assert criticisms[0]["defect"] == "NO_DIFFERENTIATION"


def test_the_generation_contract_requires_the_viewer_experience_fields():
    text = creative.concept_instruction(None)
    for question in ("SEE", "HAPPENS", "CHANGES", "CURIOUS", "SURPRISING",
                     "PAYOFF", "physically"):
        assert question in text, question
    for field in ("surprise", "creator_action"):
        assert field in creative.CONCEPT_FIELDS


def test_same_experience_separates_a_rewording_from_a_new_treatment():
    a = {"title": "Why quantum code fails without debugging",
         "concept": {"premise": "Quantum error rates are too high to run a useful algorithm today.",
                     "demonstration": "Run the same circuit on a simulator and a real device.",
                     "visible_result": "The hardware result diverges from the ideal one.",
                     "mechanism": "side_by_side_comparison"}}
    reworded = {"title": "Why quantum code breaks without a debugger",
                "concept": dict(a["concept"])}
    assert creative.same_experience(a, reworded)["same_experience"] is True

    different = {"title": "Watching a qubit lose its state",
                 "concept": {"premise": "Decoherence happens faster than people expect.",
                             "demonstration": "Record survival probability while the temperature rises.",
                             "visible_result": "A curve drops to zero on screen.",
                             "mechanism": "live_measurement"}}
    verdict = creative.same_experience(a, different)
    assert verdict["same_experience"] is False
    assert verdict["mechanism"] != "live_measurement"
