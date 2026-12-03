"""Render the sample production-dossier PDFs in this folder.

    .venv/bin/python docs/screens/pdf/generate_samples.py [stored_idea.json]

* ``dossier-urdu-fixture.pdf`` and ``dossier-mixed-fixture.pdf`` come from the
  TEST FIXTURES below (hand-written, clearly labelled; not stored ideas).
* ``dossier-english-stored.pdf`` is rendered from a snapshot of a real stored
  idea (``{"idea": ..., "records": ..., "channel": ...}``) when its path is
  given; it is skipped otherwise.

Each PDF is converted to PNG pages with ``pdftoppm`` when it is installed.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

# The image copies shared/llm.py and shared/key_crypto.py under these names.
import importlib.util as _ilu  # noqa: E402

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

from app import dossier, pdf  # noqa: E402

FIXTURE_CHANNEL = {"display_name": "TEST FIXTURE · Pindi Coding Club"}


def urdu_fixture() -> dict:
    """TEST FIXTURE: an Urdu-language script (Arabic script throughout)."""
    return {
        "id": "fixture-urdu", "run_id": None, "current_version": 2,
        "status": "candidate",
        "title": "جینگو مائیگریشن کی پانچ عام غلطیاں اور ان کا آسان حل",
        "audience": "اردو بولنے والے نئے پروگرامر",
        "why_now": "یہی غلطی اس ہفتے کئی نئے پروجیکٹس میں دہرائی گئی ہے۔",
        "hook": "یہ وہ غلطی ہے جو ہر نئے پروگرامر کو پریشان کرتی ہے — اور اس کا حل ایک کمانڈ ہے۔",
        "promise": "تین منٹ میں کسی بھی مائیگریشن کی غلطی کو پہچان کر ٹھیک کرنا",
        "platform": "youtube_long",
        "sources": [],
        "concept": {
            "audience_problem": "نئے پروگرامر بار بار ایک ہی مائیگریشن کی غلطی میں پھنس جاتے ہیں۔",
            "premise": "زیادہ تر ٹیوٹوریل صرف صاف ستھری مائیگریشن دکھاتے ہیں۔",
            "demonstration": "ایک چلتے ہوئے پروجیکٹ کو جان بوجھ کر پانچ بار توڑنا اور ہر بار ٹھیک کرنا",
            "viewer_transformation": "ناظر ہر غلطی کا پیغام پڑھ کر خود حل تلاش کر سکے گا۔",
            "unique_contribution": "اردو میں، اصلی ٹرمینل پر، بغیر کسی کٹ کے",
            "experiment_status": "PROPOSED_EXPERIMENT",
        },
        "script": {
            "hook": "یہ وہ غلطی ہے جو ہر نئے پروگرامر کو پریشان کرتی ہے — اور اس کا حل ایک کمانڈ ہے۔",
            "alternative_hooks": ["کیا آپ کی مائیگریشن بھی اچانک رک گئی ہے؟"],
            "estimated_minutes": 7, "production_effort": "medium",
            "narrative": [
                {"beat": "تعارف", "duration_seconds": 20,
                 "narration": "السلام علیکم! آج ہم ایک درست پروجیکٹ کو پانچ بار توڑیں گے۔ ہر بار غلطی کا پیغام پڑھیں گے اور اسے ٹھیک کریں گے۔ ویڈیو کے آخر تک آپ کے پاس ایک جدول ہوگا جس میں ہر غلطی، اس کی وجہ اور اس کا حل لکھا ہوگا۔",
                 "visual": "ٹرمینل میں سرخ رنگ کی غلطی کا پیغام، قریب سے"},
                {"beat": "پہلی غلطی: ٹیبل پہلے سے موجود ہے", "duration_seconds": 75,
                 "narration": "پہلی غلطی سب سے عام ہے۔ ڈیٹا بیس میں ٹیبل پہلے سے موجود ہے مگر مائیگریشن کو اس کا علم نہیں۔ ہم مائیگریشن کو جعلی طور پر لاگو شدہ نشان زد کریں گے، پھر دوبارہ چلائیں گے اور دیکھیں گے کہ اب سب ٹھیک ہے۔",
                 "visual": "دو اسکرینیں: بائیں طرف ڈیٹا بیس، دائیں طرف مائیگریشن فائل"},
                {"beat": "دوسری غلطی: متضاد مائیگریشنز", "duration_seconds": 90,
                 "narration": "دوسری غلطی تب آتی ہے جب دو شاخوں میں الگ الگ مائیگریشن بن جائیں۔ ہم دونوں کو ملا کر ایک نئی مائیگریشن بنائیں گے۔ یاد رکھیں، ملانے سے پہلے دونوں فائلیں ضرور پڑھیں۔",
                 "visual": "گٹ کی دو شاخوں کا خاکہ"},
                {"beat": "نتیجہ", "duration_seconds": 30,
                 "narration": "اب آپ کے پاس پانچ غلطیوں کا مکمل جدول ہے۔ اگلی بار جب ٹرمینل سرخ ہو، گھبرائیں نہیں — جدول دیکھیں اور حل لاگو کریں۔",
                 "visual": "پانچ قطاروں کا جدول: غلطی، وجہ، حل"},
            ],
            "payoff": "اب آپ کے پاس پانچ غلطیوں کا مکمل جدول ہے۔",
            "shot_list": [
                "ٹرمینل میں سرخ رنگ کی غلطی کا پیغام، قریب سے",
                "گٹ کی دو شاخوں کا خاکہ",
                "کی بورڈ پر ہاتھ، اوپر سے",
            ],
            "broll_requirements": ["کوڈ ایڈیٹر میں فائل کھولنے کا منظر", "ڈیٹا بیس ٹول کی جھلک"],
            "demo_requirements": ["ایک چلتا ہوا جینگو پروجیکٹ", "ایک خالی ڈیٹا بیس"],
            "thumbnail_concept": "سرخ غلطی کا پیغام اور اس کے ساتھ سبز حل",
            "alternative_titles": ["مائیگریشن کی غلطیاں: پانچ حل", "جینگو مائیگریشن ٹوٹ گئی؟"],
        },
        "claims": [
            {"text": "ٹیبل پہلے سے موجود ہونے کی غلطی سب سے عام ہے۔", "status": "UNSUPPORTED",
             "reason": "the cited evidence does not rank the errors", "source_ids": ["e1"]},
            {"text": "مائیگریشن کو جعلی طور پر لاگو شدہ نشان زد کیا جا سکتا ہے۔", "status": "SUPPORTED",
             "source_ids": ["e2"]},
        ],
        "qualification": {"classification": "PRACTICAL_PROBLEM"},
        "editorial": {"score": 70, "coverage": 0.5, "uncertainty": 0.3},
        "angles": [],
    }


def mixed_fixture() -> dict:
    """TEST FIXTURE: an Urdu script with English technical terms, plus
    English beats that quote Urdu — the common mixed-language case."""
    idea = urdu_fixture()
    idea["id"] = "fixture-mixed"
    idea["title"] = "Django migrations ki 5 ghaltiyan — پانچ غلطیاں، ایک حل"
    idea["audience"] = "Urdu-speaking beginners who code in English"
    script = idea["script"]
    script["hook"] = "آج ہم Django migrations کو پانچ طریقوں سے توڑیں گے — and fix each one live."
    script["narrative"] = [
        {"beat": "Cold open", "duration_seconds": 20,
         "narration": "Here is the exact error: django.db.utils.ProgrammingError. اس ویڈیو میں ہم اسے تین منٹ میں ٹھیک کریں گے۔",
         "visual": "terminal close-up with the red error"},
        {"beat": "پہلی غلطی: table already exists", "duration_seconds": 75,
         "narration": "پہلے ہم python manage.py migrate --fake چلائیں گے، پھر showmigrations سے تصدیق کریں گے کہ [X] نشان لگ گیا ہے۔",
         "visual": "split screen: database on the left, migration file on the right"},
        {"beat": "The merge conflict", "duration_seconds": 90,
         "narration": "When two branches each add a migration, Django refuses to run. ہم makemigrations --merge سے ایک نئی فائل بنائیں گے اور دونوں کو پڑھیں گے۔",
         "visual": "git branch diagram"},
        {"beat": "نتیجہ / Payoff", "duration_seconds": 30,
         "narration": "Five errors, five fixes — اب یہ جدول آپ کا ہے۔ Pin it next to your terminal.",
         "visual": "five-row table: error, cause, fix"},
    ]
    script["shot_list"] = ["terminal close-up with the red error", "git branch diagram",
                           "ہاتھ کی بورڈ پر، اوپر سے"]
    script["alternative_titles"] = ["5 Django migration errors (Urdu)", "مائیگریشن کی غلطیاں: پانچ حل"]
    idea["claims"] = [
        {"text": "migrate --fake marks a migration as applied without running its SQL.",
         "status": "SUPPORTED", "source_ids": ["e1"]},
        {"text": "یہ غلطی 80 فیصد نئے پروجیکٹس میں آتی ہے۔", "status": "UNSUPPORTED",
         "reason": "the claim contains a statistic the citation does not contain",
         "source_ids": ["e2"]},
    ]
    return idea


def fixture_records() -> list[dict]:
    """TEST FIXTURE evidence (labelled e1, e2 in this order)."""
    return [
        {"title": "TEST FIXTURE · Django docs: migrate --fake", "source_url": "https://docs.djangoproject.com/en/stable/ref/django-admin/#migrate"},
        {"title": "TEST FIXTURE · Forum thread on migration errors", "source_url": "https://forum.example.test/t/migrations"},
    ]


def _render(idea: dict, *, channel: dict | None, records: list[dict], name: str) -> pathlib.Path:
    doc = dossier.build(idea, channel=channel, records=records)
    data = pdf.render(doc, records=records, claims=idea.get("claims"))
    out = HERE / name
    out.write_bytes(data)
    if shutil.which("pdftoppm"):
        for old in HERE.glob(out.stem + "-*.png"):
            old.unlink()
        subprocess.run(["pdftoppm", "-r", "70", "-png", str(out), str(HERE / out.stem)],
                       check=True)
    return out


def main(argv: list[str]) -> None:
    made = [
        _render(urdu_fixture(), channel=FIXTURE_CHANNEL, records=fixture_records(),
                name="dossier-urdu-fixture.pdf"),
        _render(mixed_fixture(), channel=FIXTURE_CHANNEL, records=fixture_records(),
                name="dossier-mixed-fixture.pdf"),
    ]
    if len(argv) > 1:
        snap = json.loads(pathlib.Path(argv[1]).read_text())
        made.append(_render(snap["idea"], channel=snap.get("channel"),
                            records=snap.get("records") or [],
                            name="dossier-english-stored.pdf"))
    for path in made:
        print(path.relative_to(ROOT), path.stat().st_size, "bytes")


if __name__ == "__main__":
    main(sys.argv)
