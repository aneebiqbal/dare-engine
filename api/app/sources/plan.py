"""Research planning: what to ask the audience sources about a topic.

A topic name ("Video editing") is not a question. The plan turns it into
targeted audience queries, one family per *lens* (the kinds of problem a
creator can turn into an entertaining, useful video):

    frustration           what annoys people, crashes, "why is X so ..."
    slow_task             what takes too long
    confusion             beginner confusion, "difference between"
    pro_complaint         what experienced users complain about
    expensive_tool        paid tools people want accessible alternatives to
    outdated_tutorial     tutorials/answers broken by a newer version
    misunderstood_feature what a feature actually does
    repetitive_task       repetitive work worth automating
    unusual_problem       odd, entertaining problems
    never_demonstrated    "is it possible to ..." / no tutorial shows it

Each lens has deterministic, short search terms (Stack Exchange and GitHub
search match words, not sentences), plus local filter words used on feeds
(forum feeds are filtered locally: their search endpoints are disallowed).
The model may add tool names and sub-tasks (at most ONE small call,
``model_terms``); the deterministic plan always works without it.
"""
from __future__ import annotations

import re

from . import catalog

# lens -> (search terms for Stack Exchange / GitHub, local filter words, problem kind)
LENSES: dict[str, dict] = {
    "frustration": {
        "terms": ("crash", "keeps crashing", "freezes"),
        "filter": ("frustrat", "annoying", "crash", "freez", "hate", "stuck", "keeps",
                   "won't", "doesn't work", "not working", "broken", "glitch"),
        "kind": "frustration",
        "question": "What keeps breaking or annoying people?",
    },
    "slow_task": {
        "terms": ("slow", "takes forever", "render time"),
        "filter": ("slow", "takes forever", "takes too long", "hours", "speed up", "faster",
                   "render time", "lag", "performance", "proxy"),
        "kind": "slow_task",
        "question": "What takes too long?",
    },
    "confusion": {
        "terms": ("beginner", "difference between", "confused"),
        "filter": ("beginner", "new to", "first time", "confus", "difference between",
                   "which should", "don't understand", "newbie", "confusing"),
        "kind": "confusion",
        "question": "What confuses beginners?",
    },
    "pro_complaint": {
        "terms": ("workflow", "professional", "client"),
        "filter": ("professional", "client", "deadline", "colorist",
                   "colourist", "broadcast"),
        "kind": "frustration",
        "question": "What do experienced users complain about?",
    },
    "expensive_tool": {
        "terms": ("free alternative", "subscription", "alternative"),
        "filter": ("free alternative", "alternative to", "subscription", "expensive",
                   "price", "paid", "license", "cheaper", "free version", "open source"),
        "kind": "expensive_tool",
        "question": "Which expensive tools do people want accessible alternatives to?",
    },
    "outdated_tutorial": {
        "terms": ("no longer", "new version", "outdated"),
        "filter": ("no longer", "new version", "outdated", "after update", "after updating",
                   "deprecated", "removed in", "changed in", "since version"),
        "kind": "outdated_tutorial",
        "question": "Which tutorials or answers broke with a newer version?",
    },
    "misunderstood_feature": {
        "terms": ("what does", "why does", "how does"),
        "filter": ("what does", "why does", "how does", "what exactly", "meaning of",
                   "purpose of", "actually do"),
        "kind": "misunderstood_feature",
        "question": "Which features do people misunderstand?",
    },
    "repetitive_task": {
        "terms": ("batch", "automate", "every time"),
        "filter": ("batch", "automat", "every time", "repetitive", "bulk",
                   "multiple files", "many files", "one by one", "tedious", "manually"),
        "kind": "repetitive_task",
        "question": "What repetitive work is worth automating?",
    },
    "unusual_problem": {
        "terms": ("weird", "strange", "unexpected"),
        "filter": ("weird", "strange", "unexpected", "bizarre", "funny", "mysterious",
                   "randomly", "ghost", "impossible"),
        "kind": "unusual_problem",
        "question": "Which unusual, entertaining problems come up?",
    },
    "never_demonstrated": {
        "terms": ("is it possible", "no tutorial", "how to"),
        "filter": ("is it possible", "no tutorial", "can't find", "cannot find",
                   "any way to", "possible to", "step-by-step", "step by step",
                   "walkthrough"),
        # Asked for and not found: a confusion kind, with its own opportunity
        # wording (audience_problems.opportunity).
        "kind": "confusion",
        "question": "What has never been demonstrated well?",
    },
}

KINDS = ("frustration", "confusion", "slow_task", "expensive_tool", "outdated_tutorial",
         "misunderstood_feature", "repetitive_task", "unusual_problem")

# Budget of requests one plan may spend per source (free sources have real
# limits: Stack Exchange 300/day per IP, GitHub search 10/minute unauthenticated).
MAX_SE_SEARCHES = 7
MAX_SE_ANSWER_CALLS = 2
MAX_GITHUB_SEARCHES = 3
MAX_FEEDS = 4

_STOP = {"the", "a", "an", "and", "or", "of", "for", "to", "in", "on", "with", "how",
         "what", "why", "is", "are", "my", "your", "best"}


def core_terms(name: str) -> str:
    words = [w for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9+#.\-]*", name or "")
             if w.lower() not in _STOP]
    return " ".join(words[:4])


def build(topic: dict, *, extra_terms: list[str] | None = None) -> dict:
    """The deterministic research plan for one topic.

    Returns ``{topic, subjects, profile, lenses: [{lens, kind, question,
    queries: [{source, site?, q, sort}]}], requests: {source: n},
    filters: {lens: [...]}, feeds, repos}``. ``extra_terms`` (tool names or
    sub-tasks, e.g. from ``model_terms``) widen the GitHub and feed queries."""
    name = str(topic.get("name") or "")
    keywords = [str(k) for k in (topic.get("keywords") or []) if k]
    profile = catalog.merged(name, *keywords)
    core = core_terms(name)
    sites = list(profile["se_sites"])
    # On a subject's own site the subject is implied: "slow" on video.SE is
    # about video. On a general site (superuser, stackoverflow) the core terms
    # must travel with the lens term.
    own_sites = [s for s in sites if s not in ("superuser", "stackoverflow")]
    general = [s for s in sites if s in ("superuser", "stackoverflow")]
    lenses_out: list[dict] = []
    se_budget = MAX_SE_SEARCHES
    gh_budget = MAX_GITHUB_SEARCHES
    # Lens order is the order requests are spent in: the most productive
    # lenses for creators first.
    order = ("slow_task", "frustration", "confusion", "repetitive_task", "expensive_tool",
             "outdated_tutorial", "misunderstood_feature", "never_demonstrated",
             "unusual_problem", "pro_complaint")
    # One "most-voted questions" sweep of the subject's own site covers every
    # lens at once (local classification sorts it into lenses).
    sweep = []
    if own_sites:
        sweep.append({"source": "stackexchange", "site": own_sites[0], "q": None,
                      "tagged": None, "sort": "votes", "lens": None})
        se_budget -= 1
    elif general and core:
        sweep.append({"source": "stackexchange", "site": general[0], "q": core,
                      "tagged": None, "sort": "votes", "lens": None})
        se_budget -= 1
    if general and own_sites and core:
        # One cross-check on the general site with the subject's own words.
        sweep.append({"source": "stackexchange", "site": general[0], "q": core,
                      "tagged": None, "sort": "votes", "lens": None})
        se_budget -= 1
    for lens in order:
        spec = LENSES[lens]
        queries: list[dict] = []
        if se_budget > 0:
            term = spec["terms"][0]
            if own_sites:
                site = own_sites[(len(lenses_out)) % len(own_sites)]
                queries.append({"source": "stackexchange", "site": site, "q": term,
                                "tagged": None, "sort": "relevance", "lens": lens})
            elif general and core:
                queries.append({"source": "stackexchange", "site": general[0],
                                "q": f"{core} {term}", "tagged": None,
                                "sort": "relevance", "lens": lens})
            if queries:
                se_budget -= 1
        if gh_budget > 0 and profile["repos"] and lens in (
                "slow_task", "frustration", "repetitive_task"):
            queries.append({"source": "github", "repos": list(profile["repos"])[:5],
                            "q": spec["terms"][0], "sort": "reactions", "lens": lens})
            gh_budget -= 1
        lenses_out.append({"lens": lens, "kind": spec["kind"], "question": spec["question"],
                           "queries": queries, "filter": list(spec["filter"])})
    extra = [t for t in (extra_terms or []) if isinstance(t, str) and t.strip()][:6]
    requests = {
        "stackexchange": MAX_SE_SEARCHES - se_budget,
        "stackexchange_answers": min(MAX_SE_ANSWER_CALLS, len(sites)),
        "github": MAX_GITHUB_SEARCHES - gh_budget,
        "forum": min(MAX_FEEDS, len(profile["feeds"])),
    }
    return {
        "topic": name, "core": core, "subjects": profile["subjects"],
        "audience": profile.get("audience") or "",
        "profile": {k: (list(v) if isinstance(v, tuple) else v) for k, v in profile.items()},
        "sweep": sweep, "lenses": lenses_out, "requests": requests,
        "feeds": list(profile["feeds"])[:MAX_FEEDS], "repos": list(profile["repos"])[:5],
        "extra_terms": extra,
        "method": "deterministic lens templates"
                  + (" + model-suggested terms" if extra else ""),
    }


def filter_terms(plan: dict) -> list[str]:
    """Words that make a feed item relevant to this plan: the topic's core
    words, its tools and any extra terms."""
    terms = [w for w in (plan.get("core") or "").split() if len(w) >= 3]
    terms += list((plan.get("profile") or {}).get("tools") or [])
    terms += list((plan.get("profile") or {}).get("match") or [])
    terms += list(plan.get("extra_terms") or [])
    seen: list[str] = []
    for t in terms:
        if t and t.lower() not in [s.lower() for s in seen]:
            seen.append(t)
    return seen


MODEL_SYSTEM = (
    "You help plan audience research. Answer with JSON only. Name real, widely "
    "used tools and concrete sub-tasks for the subject. Never invent products."
)
MODEL_SCHEMA = {
    "type": "object",
    "properties": {
        "tools": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
        "subtasks": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
    },
    "required": ["tools", "subtasks"],
}


def model_terms(user: dict, topic: dict) -> tuple[list[str], bool]:
    """At most ONE small model call: tool names and sub-tasks for the topic.

    Returns (terms, used_model). Any failure returns ([], False): the plan is
    deterministic without it. Terms are search words only — never evidence."""
    try:
        from ..ai import run_ai

        result, fallback = run_ai(
            user, "research", "audience_plan", MODEL_SYSTEM,
            f"Subject: {str(topic.get('name') or '')[:120]}\n"
            "List up to 6 tools people use for it and up to 6 concrete sub-tasks "
            "(2-4 words each) where people commonly get stuck.",
            MODEL_SCHEMA,
        )
    except Exception:  # noqa: BLE001 - optional
        return [], False
    if fallback or not isinstance(result, dict):
        return [], False
    out: list[str] = []
    for field in ("tools", "subtasks"):
        for value in result.get(field) or []:
            text = " ".join(str(value).split())[:40]
            if 2 <= len(text) and re.fullmatch(r"[\w .+#'\-/]+", text) and text not in out:
                out.append(text)
    return out[:8], bool(out)
