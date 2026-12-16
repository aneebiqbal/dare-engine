"""Mission 013 creator-execution intelligence: deterministic, no model, no DB."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = str(ROOT / "api")
if API not in sys.path:
    sys.path.insert(0, API)

from app import creator_execution as ce  # noqa: E402


def idea(**kw):
    base = {
        "id": "i-1", "title": "The $7 plug that lies about its power",
        "angle": "Plug a cheap smart plug into a power meter and read the number.",
        "promise": "You can see the real draw before you buy.",
        "concept": {
            "premise": "A $7 smart plug claims a maximum load it cannot handle.",
            "demonstration": "Open the plug's app, set the limit, then measure it.",
            "visible_result": "The meter reading against the claimed limit.",
            "experiment_status": "PROPOSED_EXPERIMENT",
        },
        "production_effort": "low",
        "script": {},
    }
    base.update(kw)
    return base


def test_prefs_defaults_and_beginner_clamps():
    prefs = ce.normalize_prefs(None)
    assert prefs["mode"] == "standard"
    assert prefs["face_camera"] == "optional"
    beginner = ce.normalize_prefs({"recording": {"mode": "beginner",
                                                  "comfortable_speaking_seconds": 40,
                                                  "max_preparation_minutes": 60}})
    assert beginner["mode"] == "beginner"
    assert beginner["comfortable_speaking_seconds"] == 15
    assert beginner["max_preparation_minutes"] == 15


def test_prefs_unwraps_persona_value_shape():
    prefs = ce.normalize_prefs({"persona": {"recording": {"language": {"value": "ur"}}}})
    assert prefs["language"] == "ur"


def test_prefs_ignore_null_values_instead_of_the_string_none():
    prefs = ce.normalize_prefs({"recording": {"speaking_style": None,
                                               "preferred_video_length": None}})
    assert prefs["speaking_style"] == "conversational"
    assert prefs["preferred_video_length"] == "30-60s"


def test_filmability_films_a_simple_desk_demo():
    film = ce.filmability(idea(), {"persona": {"recording": {"mode": "beginner",
                                                         "face_camera": "avoid"}}})
    assert film["film_today"] or film["verdict"] == "film_this_week"
    assert film["format"]["id"] in {f["id"] for f in ce.FORMATS}
    assert film["face_camera"] == "not_needed"
    assert film["prep_minutes"] > 0 and film["record_minutes"] > 0 and film["edit_minutes"] > 0
    assert film["first_action"]["kind"] in ("link", "record")
    assert len(film["approaches"]) == 4


def test_equipment_is_a_hard_gate_not_an_average():
    blocked = idea(concept={"premise": "Fly a drone over the lab to compare setups.",
                            "demonstration": "Drone footage of two benches.",
                            "visible_result": "An aerial shot."})
    film = ce.filmability(blocked, None)
    assert film["verdict"] == "future_project"
    assert any(g["code"] == "needs_equipment" for g in film["hard_gates"])
    assert film["score"] < 50


def test_generic_packaging_is_a_hard_gate():
    film = ce.filmability(idea(title="10 tips every beginner should know"), None)
    assert any(g["code"] == "generic_premise" for g in film["hard_gates"])


def test_format_follows_the_concept():
    assert ce.choose_format(idea(concept={"premise": "Build a tiny annoying timer",
                                          "demonstration": "Write it and run it."})) == "make_reveal"
    assert ce.choose_format(idea(concept={"premise": "Try the 5 minute challenge",
                                          "demonstration": "Set a timer and attempt it."},
                                 mechanism="five_minute_challenge")) == "challenge"


def test_action_plan_never_states_a_result():
    plan = ce.action_plan(idea())
    assert plan["objective"]
    assert "will see" in " ".join(b["say"] for b in plan["branches"]) or plan["branches"]
    text = json_text(plan)
    assert "it works" in text and "it fails" in text
    assert plan["tools"]


def json_text(value):
    import json

    return json.dumps(value, ensure_ascii=False).lower()


def test_implementation_prompt_only_for_software():
    assert ce.implementation_prompt(idea(concept={"premise": "Build a tiny plugin",
                                                  "demonstration": "Code it and run it."}),
                                    ["Code editor"]) is not None
    assert ce.implementation_prompt(idea(concept={"premise": "Compare two cables",
                                                  "demonstration": "Measure both."}),
                                    []) is None


def test_alternatives_keep_meaning_and_offer_none():
    line = "We will utilize the demonstration to approximately measure the result."
    alt = ce.alternatives(line, {"improvisation_comfort": "low", "language": "en"})
    assert alt["exact"] == line
    assert "use" in alt["simpler"] and "about" in alt["simpler"]
    assert alt["points"]
    assert alt["improv"]
    assert alt["none"] == ""
    assert alt["default"] == "exact"


def test_scene_alternatives_from_narration_lines():
    scene = ce.scene_alternatives({"narration": "First line here.\nSecond line here."}, None)
    assert len(scene["lines"]) == 2
    assert scene["lines"][0]["exact"] == "First line here."


def test_simple_edit_orders_clips_and_labels_ends():
    script = {"narrative": [
        {"beat": "Hook", "role": "curiosity", "duration_seconds": 5,
         "narration": "Open this.", "visual": "The plug on screen"},
        {"beat": "Result", "role": "payoff", "duration_seconds": 8,
         "narration": "That is the lie.", "visual": "The meter reading"},
    ]}
    clips = ce.simple_edit(script, idea())
    assert [c["clip"] for c in clips] == [1, 2]
    assert clips[0]["source"] == "Opening line"
    assert clips[-1]["source"] == "Result"
    assert clips[0]["caption"]


def test_shelf_groups_duplicates_and_shortlists_filmable():
    a = idea(id="a", title="The cheap smart plug lie", angle="Measure it.")
    b = idea(id="b", title="Cheap smart plug lie", angle="Measure the draw.")
    c = idea(id="c", title="A drone tour of the lab",
             concept={"premise": "Fly a drone.", "demonstration": "Drone footage.",
                      "visible_result": "Aerial."})
    shelf = ce.audit_shelf([a, b, c], {"persona": {"recording": {"mode": "beginner"}}})
    assert shelf["duplicates"] >= 1
    assert shelf["preserved"] is True
    ids = {row["id"] for row in shelf["shortlist"]}
    assert "c" not in ids
    assert "a" in ids or "b" in ids


def test_pick_all_future_is_not_offered_as_today():
    future = idea(id="x", title="A drone tour of the lab", production_effort="high",
                  concept={"premise": "Fly a drone.", "demonstration": "Drone footage.",
                           "visible_result": "Aerial."})
    out = ce.pick_of_the_day([future], None)
    assert out["pick"] is None
    assert out["alternatives"] == []
    assert out["future_projects"] == 1
    assert out["future_sample"][0]["id"] == "x"
    assert "not offered as today" in out["why"]


def test_filmability_reads_concept_and_script_from_stored_row():
    row = idea(script={"narrative": [
        {"beat": "Hook", "narration": "Open this.", "visual": "The screen",
         "duration_seconds": 20},
    ], "estimated_minutes": 1, "production_effort": "low"})
    film = ce.filmability(row, None)
    assert not any(g["code"] == "no_demonstration" for g in film["hard_gates"])
    assert film["format"]["id"]


def test_pick_of_the_day_one_plus_two_and_never_impractical_when_filmable():
    filmable = idea(id="f", title="Measure the plug", production_effort="low")
    future = idea(id="x", title="A drone tour of the lab", production_effort="high",
                  concept={"premise": "Fly a drone.", "demonstration": "Drone footage.",
                           "visible_result": "Aerial."})
    out = ce.pick_of_the_day([filmable, future, idea(id="g")],
                             {"persona": {"recording": {"mode": "beginner"}}})
    assert out["pick"]["id"] == "f"
    assert len(out["alternatives"]) <= 2
    assert all(row["id"] != "x" for row in out["alternatives"])
    assert out["future_projects"] >= 1


def test_pick_breaks_a_filmability_tie_on_the_editorial_score():
    low = idea(id="low", title="Same plug, weaker edit", production_effort="low",
               _editorial_score=2.0)
    high = idea(id="high", title="Same plug, stronger edit", production_effort="low",
                _editorial_score=8.0)
    out = ce.pick_of_the_day([low, high], None)
    assert out["pick"]["id"] == "high"
    assert [row["id"] for row in out["alternatives"]] == ["low"]



def test_format_library_covers_the_full_a_to_h_set():
    library = ce.format_library()
    assert [f["letter"] for f in library] == list("ABCDEFGH")
    assert all(f["label"] and f["description"] for f in library)
    assert ce._FORMATS[ce._FORMAT_ALIASES["show_and_tell"]] == \
        ce._FORMATS["visual_explanation"]


def test_format_is_chosen_per_mechanism_and_falls_back_to_visual_explanation():
    assert ce.choose_format(idea(concept={"premise": "Compare two cables",
                                          "demonstration": "Measure both."})) == "comparison"
    assert ce.choose_format(idea(concept={"premise": "Push it past the limit",
                                          "demonstration": "Keep the failure on tape."},
                                 mechanism="capture_failure")) == "mini_story"
    # No cue and no mechanism: the least demanding format, deterministically.
    assert ce.choose_format(idea(concept={"premise": "zzz",
                                          "demonstration": "qqq"})) == "visual_explanation"


def test_similarity_distinguishes_variant_from_repeated_subject():
    a = idea(id="a", title="A keyboard that types too hard",
             angle="Type a sentence and throw it.",
             concept={"premise": "A keyboard that throws letters off screen.",
                      "mechanism": "build_ridiculous"})
    same = idea(id="b", title="A keyboard that attacks you while you type",
                angle="Type a sentence and throw it.",
                concept={"premise": "A keyboard that throws letters off screen.",
                         "mechanism": "build_ridiculous"})
    other = idea(id="c", title="A toaster that burns every slice",
                 angle="Put bread in and read the smoke.",
                 concept={"premise": "A toaster with one setting: charcoal.",
                          "mechanism": "annoying_tool"})
    assert ce.classify_similarity(a, same) == "near_duplicate"
    assert ce.classify_similarity(a, other) == "new_mechanism"


def test_a_rewrite_of_the_same_experience_is_still_a_duplicate():
    """Different wording does not establish originality.

    The two titles share no words, but the premise, demonstration and visible
    result are the same experience, so the shelf must group them.
    """
    a = idea(id="a", title="Measure the standby power of a cheap plug",
             concept={"premise": "A plug claims zero watts on standby.",
                          "demonstration": "Measure the standby draw.",
                          "visible_result": "A number on the meter.",
                          "mechanism": "misconception"})
    b = idea(id="b", title="Does this adapter really use nothing?",
             concept={"premise": "A plug claims zero watts on standby.",
                          "demonstration": "Measure the standby draw.",
                          "visible_result": "A number on the meter.",
                          "mechanism": "misconception"})
    assert ce.classify_similarity(a, b) == "near_duplicate"


def test_filmability_answers_why_interesting_what_you_see_and_prep():
    row = idea(id="why", title="The cheap smart plug lie",
               hook="The number is not zero.",
               concept={"premise": "A plug claims zero watts on standby.",
                        "demonstration": "Measure the standby draw.",
                        "visible_result": "A number on the meter."})
    film = ce.filmability(row, None)
    assert "zero watts" in film["why_interesting"]
    assert "meter" in film["viewer_sees"].lower()
    assert film["prep_ready"] in (True, False)
    assert film["prep_notes"]["tools"]
    assert film["recording_approach"] and film["recording_approach"]["label"]


# --- Mission 023 §3: the face-camera requirement comes from the concept -------

def test_screen_invention_is_not_recommended_with_a_face_camera():
    row = idea(title="The email that became a meeting",
               concept={"premise": "A send button that schedules meetings instead.",
                        "demonstration": "Press SEND EMAIL; the calendar fills with meetings.",
                        "visible_result": "A calendar full of meetings about meetings."})
    film = ce.filmability(row, None)
    assert film["face_camera"] == "not_needed"
    assert film["recording_approach"]["id"] == "C"
    assert film["approaches"][0]["id"] == "C"


def test_an_explicit_face_cue_requires_a_face():
    row = idea(concept={"premise": "I explain the trick to camera.",
                        "demonstration": "Talking head, then the screen capture.",
                        "visible_result": "A clear explanation."})
    film = ce.filmability(row, None)
    assert film["face_camera"] == "required"
    assert film["approaches"][0]["id"] == "A"


def test_creator_required_camera_wins_over_screen_content():
    row = idea(concept={"premise": "A screen-only invention.",
                        "demonstration": "Click through the demo on screen.",
                        "visible_result": "The result on screen."})
    film = ce.filmability(row, {"persona": {"recording": {"face_camera": "required"}}})
    assert film["face_camera"] == "required"


def test_avoiding_camera_gates_a_concept_that_explicitly_needs_one():
    row = idea(concept={"premise": "A talking-head explainer.",
                        "demonstration": "I speak directly to the viewer.",
                        "visible_result": "A clear explanation."})
    film = ce.filmability(row, {"persona": {"recording": {"face_camera": "avoid"}}})
    assert any(g["code"] == "face_camera_conflict" for g in film["hard_gates"])


# --- Mission 025: a screen-only concept is never told to look into the lens ---

def test_a_screen_only_concept_is_not_told_to_look_into_the_lens():
    from app import scripts

    card = scripts.scene_direction({"beat": "The send", "role": "curiosity"},
                                   0, 4, face="not_needed")
    assert "lens" not in card["action"].lower()
    assert "screen" in card["action"].lower()


def test_a_face_concept_keeps_the_lens_direction():
    from app import scripts

    card = scripts.scene_direction({"role": "curiosity"}, 0, 1, face="required")
    assert "lens" in card["action"].lower()
