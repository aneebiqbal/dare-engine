"""Blind creative comparison: the reviewer must not see which variant made what."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "blind_creative_compare.py"


def _write(path: pathlib.Path, ideas: list[dict]) -> str:
    path.write_text(json.dumps(ideas))
    return str(path)


def test_ballot_hides_the_variants_and_tally_recovers_them(tmp_path):
    before = _write(tmp_path / "before.json", [
        {"title": "Before idea", "hook": "h", "concept": {"premise": "p"}}])
    after = _write(tmp_path / "after.json", [
        {"title": "After idea", "hook": "h", "concept": {"premise": "p"}}])
    ballot = tmp_path / "ballot.json"
    subprocess.run([sys.executable, str(SCRIPT), "ballot", before, after,
                    "--topic", "t", "--seed", "7", "--out", str(ballot)],
                   check=True, capture_output=True)

    body = json.loads(ballot.read_text())
    assert len(body["pairs"]) == 1 and len(body["pairs"][0]["ideas"]) == 2
    # The reviewer's copy carries no variant label; the ballot keeps the map.
    review = json.loads(ballot.with_name("ballot-review.json").read_text())
    assert all("variant" not in idea for pair in review["pairs"]
               for idea in pair["ideas"])
    assert {idea["variant"] for pair in body["pairs"] for idea in pair["ideas"]} == {
        "before", "after"}

    votes = tmp_path / "votes.json"
    winner = next(idea for pair in body["pairs"] for idea in pair["ideas"]
                  if idea["variant"] == "after")
    votes.write_text(json.dumps({winner["id"]: {"winner": True, "curiosity": 4}}))
    out = subprocess.run([sys.executable, str(SCRIPT), "tally", str(ballot),
                          "--votes", str(votes)],
                         check=True, capture_output=True, text=True).stdout
    tally = json.loads(out)["tally"]
    assert tally["after"]["wins"] == 1 and tally["after"]["win_rate"] == 1.0
    assert tally["after"]["means"]["curiosity"] == 4.0


def test_the_two_variants_are_shuffled_independently(tmp_path):
    before = _write(tmp_path / "b.json", [{"title": f"b{i}"} for i in range(6)])
    after = _write(tmp_path / "a.json", [{"title": f"a{i}"} for i in range(6)])
    orders = set()
    for seed in range(1, 12):
        ballot = tmp_path / f"ballot{seed}.json"
        subprocess.run([sys.executable, str(SCRIPT), "ballot", before, after,
                        "--seed", str(seed), "--out", str(ballot)],
                       check=True, capture_output=True)
        body = json.loads(ballot.read_text())
        orders.add(tuple(idea["variant"] for pair in body["pairs"]
                         for idea in pair["ideas"]))
    assert len(orders) > 1, "the ballot order never varied across seeds"
