"""Channel onboarding intelligence.

Every endpoint answers immediately from curated, deterministic content that is
derived only from what the creator selected, and is labelled ``curated``. When
the stack runs in ``REMOTE_WORKER`` mode a typed inference job is also queued
for the creator's own paired device; the client upgrades when that job
finishes. Nothing here blocks on a model, falls back to a paid provider, or
presents an editorial starting point as observed demand.
"""
from __future__ import annotations

import json
import re

from fastapi import APIRouter, HTTPException, Request

from . import db, execution, remote_inference
from .config import settings
from .users import current_user
from .worker_protocol import ONLINE_WINDOW_SECONDS as ONLINE_SECONDS

router = APIRouter()

CURATED_NOTE = (
    "Curated starting points, not research: nothing here is measured demand "
    "or a growth prediction."
)
PROVENANCES = (
    "USER_SELECTED",
    "USER_SUPPLIED",
    "AI_SUGGESTED",
    "PUBLIC_CHANNEL_OBSERVED",
    "RESEARCH_SUPPORTED",
    "UNVERIFIED_HYPOTHESIS",
)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:60]


# --- curated catalogue -----------------------------------------------------
# niche: (label, what it asks of the creator, forward-looking?)
# Forward-looking entries are editorial assumptions and are only ever labelled
# EMERGING_OPPORTUNITY / LONG_TERM_HYPOTHESIS, never as observed demand.

def _n(label: str, asks: str, forward: bool = False) -> dict:
    return {"id": _slug(label), "label": label, "asks": asks, "forward": forward}


CATALOGUE: list[dict] = [
    {"id": "technology", "label": "Technology", "niches": [
        _n("Programming tutorials", "you need working code you can show and explain"),
        _n("AI tools explained", "tools change quickly, so videos date fast", True),
        _n("Consumer tech reviews", "you need access to the devices you review"),
        _n("Software engineering careers", "it rests on real experience of the job"),
        _n("Cybersecurity basics", "claims need careful sourcing and responsible framing"),
        _n("Open-source projects", "you need time to actually use the projects"),
        _n("Home lab and self-hosting", "you need hardware to demonstrate on"),
        _n("Developer productivity", "advice lands best when you show your own workflow"),
        _n("AI agents and automation", "the field is unsettled and examples break often", True),
        _n("Tech news analysis", "it requires a steady schedule and reliable sources"),
    ]},
    {"id": "education", "label": "Education", "niches": [
        _n("Study techniques", "advice should match published learning research"),
        _n("Mathematics explained", "worked examples take time to prepare"),
        _n("Language learning", "you need real proficiency or an honest learner's framing"),
        _n("Exam preparation", "syllabuses differ by country and change yearly"),
        _n("History explainers", "every episode needs checked sources"),
        _n("Learning with AI tutors", "practice is still forming, so guidance may change", True),
        _n("Teaching for teachers", "it rests on classroom experience"),
        _n("University and admissions guidance", "rules vary by country and year"),
        _n("Online course reviews", "you need to actually complete the courses"),
    ]},
    {"id": "gaming", "label": "Gaming", "niches": [
        _n("Game guides and walkthroughs", "you need many hours in each game"),
        _n("Game reviews", "you need to buy or receive the games"),
        _n("Speedrunning", "it demands a high skill level in one game"),
        _n("Indie game discovery", "you need time to find and play small releases"),
        _n("Game design analysis", "it needs careful capture and scripting"),
        _n("Esports commentary", "it follows a live calendar you do not control"),
        _n("Retro gaming", "you need the hardware or legal access to the games"),
        _n("Gaming hardware and setups", "you need access to the equipment"),
        _n("Cloud and handheld gaming", "platforms and pricing are still shifting", True),
    ]},
    {"id": "finance", "label": "Finance", "niches": [
        _n("Personal budgeting", "advice must be general, never personal financial advice"),
        _n("Investing basics", "it needs disclaimers and careful, sourced claims"),
        _n("Retirement planning", "rules are country-specific and change"),
        _n("Tax explainers", "rules are country-specific and change every year"),
        _n("Financial independence", "it works best with honest numbers of your own"),
        _n("Economics explained", "it needs data sources and neutral framing"),
        _n("Debt and credit", "viewers may be in hardship, so tone matters"),
        _n("Side income analysis", "income claims need evidence"),
        _n("Digital payments and fintech", "products and regulation are still changing", True),
    ]},
    {"id": "business", "label": "Business", "niches": [
        _n("Starting a small business", "it rests on experience or well-sourced cases"),
        _n("Marketing fundamentals", "examples should be real and attributable"),
        _n("E-commerce operations", "platform rules change often"),
        _n("Freelancing", "it works best from your own practice"),
        _n("Company case studies", "each one needs solid public sources"),
        _n("Sales skills", "advice lands best with real examples"),
        _n("Solo businesses run with AI", "methods are unproven and change fast", True),
        _n("Leadership and management", "it rests on experience managing people"),
        _n("Startup funding explained", "terms differ by market"),
    ]},
    {"id": "science", "label": "Science", "niches": [
        _n("Physics explained", "accuracy needs checking against primary sources"),
        _n("Space and astronomy", "news items need verification before recording"),
        _n("Biology and nature", "visuals are hard to source legally"),
        _n("Chemistry demonstrations", "experiments need safety and equipment"),
        _n("Research papers explained", "you must read the papers, not the headlines"),
        _n("Climate and energy", "it needs data sources and careful framing", True),
        _n("Science history", "each story needs checked sources"),
        _n("Everyday science questions", "simple questions still need correct answers"),
        _n("Engineering explained", "diagrams and animation take production time"),
    ]},
    {"id": "lifestyle", "label": "Lifestyle", "niches": [
        _n("Minimalism and decluttering", "it works best shown in your own space"),
        _n("Home organisation", "you need spaces to film"),
        _n("Travel planning", "it needs trips or carefully sourced information"),
        _n("Personal routines", "it is personal, so decide what you keep private"),
        _n("Sustainable living", "claims about impact need sources"),
        _n("Living alone and moving abroad", "it rests on your own experience"),
        _n("Slow living", "the pace of output is part of the format"),
        _n("Budget living", "prices are local and change"),
        _n("Remote-work lifestyle", "norms are still settling", True),
    ]},
    {"id": "food", "label": "Food", "niches": [
        _n("Home cooking recipes", "you need a kitchen you can film in"),
        _n("Baking", "recipes need testing before recording"),
        _n("Budget meals", "prices are local and change"),
        _n("Regional cuisines", "it rests on real familiarity with the cuisine"),
        _n("Meal prep", "it needs planning and storage to show results"),
        _n("Food science", "explanations need checked sources"),
        _n("Restaurant and street food", "you need to travel and pay for the food"),
        _n("Kitchen equipment reviews", "you need access to the equipment"),
        _n("Plant-based cooking", "recipes need testing before recording"),
    ]},
    {"id": "entertainment", "label": "Entertainment", "niches": [
        _n("Film analysis", "clips need fair-use care"),
        _n("TV series breakdowns", "it follows release schedules you do not control"),
        _n("Music commentary", "music use is tightly restricted by copyright"),
        _n("Pop culture explainers", "topics age quickly"),
        _n("Comedy sketches", "it needs writing and performing"),
        _n("Book reviews", "you need to read the books"),
        _n("Animation and anime", "clips need fair-use care"),
        _n("Behind the scenes of productions", "it needs reliable sources"),
        _n("AI-assisted storytelling", "tools and audience expectations are unsettled", True),
    ]},
    {"id": "documentary", "label": "Documentary", "niches": [
        _n("True stories and investigations", "every claim needs a source"),
        _n("History documentaries", "archive footage has licensing limits"),
        _n("Business collapses and scandals", "claims about people need strong sourcing"),
        _n("Engineering and megaprojects", "visuals are hard to source"),
        _n("Crime and justice", "it needs legal care and sensitivity"),
        _n("Geography and places", "it needs maps, footage or travel"),
        _n("Biographies", "claims about people need strong sourcing"),
        _n("Internet culture history", "sources disappear and must be archived"),
        _n("Technology and society", "it deals with open questions, not settled facts", True),
    ]},
    {"id": "health-fitness", "label": "Health & fitness", "niches": [
        _n("Strength training", "form advice should come from real competence"),
        _n("Running", "it rests on your own training"),
        _n("Nutrition basics", "claims need published evidence, never medical advice"),
        _n("Home workouts", "you need space to film movement"),
        _n("Mobility and stretching", "it should be demonstrated safely"),
        _n("Sleep and recovery", "claims need published evidence"),
        _n("Mental wellbeing", "it is sensitive and never a substitute for care"),
        _n("Sport-specific training", "it demands real knowledge of the sport"),
        _n("Wearables and health data", "devices and their accuracy keep changing", True),
    ]},
    {"id": "productivity", "label": "Productivity", "niches": [
        _n("Note-taking systems", "it works best shown in your own notes"),
        _n("Time management", "advice should be tried, not just repeated"),
        _n("Focus and deep work", "claims should match published research"),
        _n("Productivity apps", "apps change, so videos date"),
        _n("Habits", "it works best with honest results of your own"),
        _n("Personal knowledge management", "the audience is specialised"),
        _n("Working with AI assistants", "workflows are still changing fast", True),
        _n("Planning and goal setting", "it rests on your own practice"),
        _n("Desk and workspace setups", "you need a space and equipment to show"),
    ]},
    {"id": "careers", "label": "Careers", "niches": [
        _n("Job search and CVs", "norms differ by country and industry"),
        _n("Interview preparation", "it works best with real hiring experience"),
        _n("Career changes", "it rests on your own or well-sourced stories"),
        _n("Remote work", "norms are still settling", True),
        _n("Salary negotiation", "numbers are local and need sources"),
        _n("Graduate careers", "advice differs by country and field"),
        _n("Workplace skills", "advice lands best with real examples"),
        _n("Working abroad", "visa rules change and are country-specific"),
        _n("Careers alongside AI", "this is speculation and must be framed as such", True),
    ]},
    {"id": "art-design", "label": "Art & design", "niches": [
        _n("Drawing fundamentals", "you need to show your own work in progress"),
        _n("Digital illustration", "it needs a tablet or drawing software"),
        _n("Graphic design", "examples should be your own or clearly credited"),
        _n("UI and UX design", "it works best with real project experience"),
        _n("Photography", "you need a camera and subjects"),
        _n("3D and motion design", "rendering takes hardware and time"),
        _n("Design critique", "work by others needs fair, credited treatment"),
        _n("Typography", "the audience is specialised"),
        _n("Generative tools in design", "tools, rights and norms are unsettled", True),
    ]},
]
_BY_ID = {c["id"]: c for c in CATALOGUE}
_BY_LABEL = {c["label"].lower(): c for c in CATALOGUE}


def category_for(value: str) -> dict | None:
    value = (value or "").strip()
    return _BY_ID.get(value) or _BY_ID.get(_slug(value)) or _BY_LABEL.get(value.lower())


def _category_label(value: str) -> str:
    cat = category_for(value)
    return cat["label"] if cat else (value or "").strip()[:80]


def _labels(values) -> list[str]:
    out: list[str] = []
    for item in values or []:
        label = item.get("label") if isinstance(item, dict) else item
        label = str(label or "").strip()[:120]
        if label and label not in out:
            out.append(label)
    return out[:12]


def _niche_labels(category: str, niches) -> list[str]:
    """Resolve niche ids to labels; unknown values are the creator's own text."""
    cat = category_for(category)
    known = {n["id"]: n["label"] for n in (cat["niches"] if cat else [])}
    return [known.get(label, known.get(_slug(label), label)) for label in _labels(niches)]


# --- curated niches --------------------------------------------------------

HORIZONS = ("now", "2027", "2030")


def curated_niches(category: str, horizon: str = "now", selected=None) -> list[dict]:
    return curated_niches_multi([category], horizon, selected)


def curated_niches_multi(categories, horizon: str = "now", selected=None) -> list[dict]:
    """Merge curated niches across one or more broad categories (deduped by id)."""
    horizon = horizon if horizon in HORIZONS else "now"
    chosen = {_slug(x) for x in _labels(selected)}
    out = []
    seen = set()
    for category in categories or []:
        cat = category_for(str(category or "").strip())
        if not cat:
            continue
        for niche in cat["niches"]:
            if niche["id"] in chosen or niche["id"] in seen:
                continue
            seen.add(niche["id"])
            if niche["forward"] and horizon != "now":
                if horizon == "2027":
                    kind = "EMERGING_OPPORTUNITY"
                    why = (f"An editorial assumption that this may matter more by 2027; "
                           f"it is not observed demand. Consider that {niche['asks']}.")
                else:
                    kind = "LONG_TERM_HYPOTHESIS"
                    why = (f"A long-range hypothesis for 2030, unproven and worth "
                           f"researching before you commit. Consider that {niche['asks']}.")
            elif niche["forward"]:
                kind = "EMERGING_OPPORTUNITY"
                why = (f"A newer area offered as an assumption, not observed demand. "
                       f"Consider that {niche['asks']}.")
            else:
                kind = "EVERGREEN_OPPORTUNITY"
                why = (f"A long-standing subject in {cat['label']}, offered as a starting "
                       f"point rather than measured demand. Consider that {niche['asks']}.")
            out.append({
                "id": niche["id"], "label": niche["label"], "why": why,
                "opportunity_type": kind, "horizon": horizon, "source": "curated",
                "category_id": cat["id"], "category_label": cat["label"],
            })
    if horizon != "now":
        out.sort(key=lambda n: n["opportunity_type"] == "EVERGREEN_OPPORTUNITY")
    return out


# --- question bank ---------------------------------------------------------
# content types: (label, production mode). The mode drives the later
# "what can you realistically produce" options, so they follow the answers.

MODES = {
    "camera": "On-camera recording",
    "screen": "Screen recording",
    "voice": "Voice-over with visuals",
    "hands": "Hands-on / overhead filming",
    "field": "Filming on location",
    "live": "Live or lightly edited capture",
}

BANK: dict[str, dict] = {
    "technology": {
        "content": [("Coding tutorials and walkthroughs", "screen"), ("Tool and product reviews", "camera"),
                    ("Concept explainers with diagrams", "voice"), ("Build-in-public project logs", "screen"),
                    ("News and release analysis", "camera"), ("Career and industry commentary", "camera")],
        "experience": ["I work in software or IT professionally", "I build projects on my own",
                       "I am learning and can document it"],
        "goals": ["Teach a technical skill", "Build a professional reputation", "Document what I build"],
    },
    "education": {
        "content": [("Lesson-style explainers", "voice"), ("Worked examples and problem solving", "screen"),
                    ("Study advice to camera", "camera"), ("Exam walkthroughs", "screen"),
                    ("Short concept recaps", "voice"), ("Reviews of courses and resources", "camera")],
        "experience": ["I teach or tutor this subject", "I studied it formally",
                       "I am a student documenting what I learn"],
        "goals": ["Help students pass a specific exam", "Explain a subject clearly", "Support my teaching or tutoring"],
    },
    "gaming": {
        "content": [("Guides and walkthroughs", "screen"), ("Reviews and first impressions", "screen"),
                    ("Commentary over gameplay", "screen"), ("Edited highlights and montages", "screen"),
                    ("Design analysis essays", "voice"), ("Livestream recaps", "live")],
        "experience": ["I play at a high or competitive level", "I play widely and follow releases",
                       "I am a casual player with a point of view"],
        "goals": ["Help players improve", "Cover the games I love", "Build a community around one game"],
    },
    "finance": {
        "content": [("Concept explainers with charts", "voice"), ("Spreadsheet and calculation walkthroughs", "screen"),
                    ("To-camera explanations", "camera"), ("Analysis of public reports and data", "screen"),
                    ("Budget and plan breakdowns", "screen"), ("Reader-question answers", "camera")],
        "experience": ["I work in finance or accounting", "I manage my own money carefully",
                       "I am learning about money and can document it"],
        "goals": ["Improve financial literacy", "Explain how money topics work in my country",
                  "Document my own financial journey"],
    },
    "business": {
        "content": [("Company case studies", "voice"), ("How-to guides for operators", "screen"),
                    ("To-camera lessons from experience", "camera"), ("Interviews with founders or operators", "camera"),
                    ("Behind the scenes of my own business", "field"), ("Framework explainers", "voice")],
        "experience": ["I run or have run a business", "I work in a business role",
                       "I study businesses and can analyse them"],
        "goals": ["Share operating lessons", "Attract clients or customers", "Analyse how companies work"],
    },
    "science": {
        "content": [("Animated or diagram explainers", "voice"), ("Paper and study breakdowns", "voice"),
                    ("Demonstrations and experiments", "hands"), ("To-camera explanations", "camera"),
                    ("Question-and-answer episodes", "camera"), ("Field or lab visits", "field")],
        "experience": ["I work or research in a scientific field", "I studied science formally",
                       "I am an enthusiast who reads the sources"],
        "goals": ["Make research understandable", "Answer everyday science questions", "Correct common misconceptions"],
    },
    "lifestyle": {
        "content": [("Day-in-the-life vlogs", "field"), ("How-to guides for the home", "hands"),
                    ("To-camera reflections", "camera"), ("Before-and-after projects", "hands"),
                    ("Travel and place guides", "field"), ("Voice-over visual diaries", "voice")],
        "experience": ["I have lived this way for years", "I recently changed how I live",
                       "I am trying it and documenting the process"],
        "goals": ["Share a way of living", "Document a personal change", "Give practical everyday help"],
    },
    "food": {
        "content": [("Step-by-step recipe videos", "hands"), ("Technique lessons", "hands"),
                    ("To-camera tasting and reviews", "camera"), ("Food science explainers", "voice"),
                    ("Market, restaurant or street-food visits", "field"), ("Weekly meal-prep sessions", "hands")],
        "experience": ["I cook or bake professionally", "I am an experienced home cook",
                       "I am learning to cook and can document it"],
        "goals": ["Teach people to cook at home", "Preserve and share a cuisine", "Help people eat well on a budget"],
    },
    "entertainment": {
        "content": [("Video essays", "voice"), ("Reviews and reactions", "camera"),
                    ("Breakdowns and theories", "voice"), ("Sketches or performed pieces", "camera"),
                    ("News and release round-ups", "camera"), ("Ranked lists and retrospectives", "voice")],
        "experience": ["I work in film, music or media", "I am a long-time, well-read fan",
                       "I am a newer fan with a point of view"],
        "goals": ["Offer thoughtful criticism", "Entertain", "Build a community around what I love"],
    },
    "documentary": {
        "content": [("Narrated archive-based documentaries", "voice"), ("Investigations from public records", "voice"),
                    ("On-location reporting", "field"), ("Interview-led stories", "camera"),
                    ("Explainer-style mini documentaries", "voice"), ("Map and timeline pieces", "voice")],
        "experience": ["I have journalism or research training", "I have made long-form video before",
                       "I am a careful researcher starting out"],
        "goals": ["Tell well-sourced true stories", "Explain how something came to be", "Investigate a subject in depth"],
    },
    "health-fitness": {
        "content": [("Follow-along sessions", "camera"), ("Technique and form demonstrations", "camera"),
                    ("Evidence explainers", "voice"), ("Training logs and progress updates", "field"),
                    ("To-camera advice", "camera"), ("Programme walkthroughs", "screen")],
        "experience": ["I am a qualified coach or health professional", "I have trained consistently for years",
                       "I am starting out and documenting progress"],
        "goals": ["Help people train safely", "Explain what the evidence says", "Document my own training"],
    },
    "productivity": {
        "content": [("System and workflow walkthroughs", "screen"), ("App tutorials", "screen"),
                    ("To-camera advice", "camera"), ("Experiments on myself with results", "camera"),
                    ("Setup and workspace tours", "field"), ("Research-based explainers", "voice")],
        "experience": ["I coach or train others in this", "I have refined my own system for years",
                       "I am experimenting and can document it"],
        "goals": ["Share a working system", "Test methods and report honestly", "Help people use their tools better"],
    },
    "careers": {
        "content": [("To-camera career advice", "camera"), ("CV and application walkthroughs", "screen"),
                    ("Mock interviews and breakdowns", "camera"), ("Interviews with people in a role", "camera"),
                    ("Industry explainers", "voice"), ("Day-in-the-job videos", "field")],
        "experience": ["I hire or recruit professionally", "I have built a career in one field",
                       "I am early in my career and documenting it"],
        "goals": ["Help people get hired", "Explain an industry from the inside", "Document my own career path"],
    },
    "art-design": {
        "content": [("Process videos and timelapses", "hands"), ("Software tutorials", "screen"),
                    ("Fundamentals lessons", "hands"), ("Critiques and redesigns", "screen"),
                    ("To-camera talks about the craft", "camera"), ("Studio or sketchbook tours", "field")],
        "experience": ["I work as an artist or designer", "I practise seriously alongside other work",
                       "I am learning and sharing my progress"],
        "goals": ["Teach a craft", "Show my work and process", "Build a portfolio audience"],
    },
}
_GENERIC = {
    "content": [("To-camera explanations", "camera"), ("Screen-recorded walkthroughs", "screen"),
                ("Voice-over explainers", "voice"), ("Hands-on demonstrations", "hands"),
                ("Filmed on location", "field")],
    "experience": ["I do this professionally", "I have practised it for years",
                   "I am learning and can document it"],
    "goals": ["Teach what I know", "Document my own progress", "Build a community"],
}
_SHARED_GOALS = ["Earn income from the channel eventually", "Explore without a fixed goal yet"]
_CAPACITY = [
    ("up-to-2h", "Up to 2 hours a week"),
    ("3-5h", "3 to 5 hours a week"),
    ("6-10h", "6 to 10 hours a week"),
    ("10h-plus", "More than 10 hours a week"),
]
_CAPACITY_HINT = {
    "camera": "recording to camera with light editing",
    "screen": "screen recording with light editing",
    "voice": "scripted voice-over; sourcing visuals takes most of the time",
    "hands": "set-up, filming and clean-up for hands-on work",
    "field": "travel and filming on location",
    "live": "live capture with minimal editing",
}
LANGUAGES = [("en", "English"), ("es", "Spanish"), ("pt", "Portuguese"), ("fr", "French"),
             ("de", "German"), ("ar", "Arabic"), ("hi", "Hindi")]
QUESTION_IDS = ("content_type", "experience", "capacity", "language_region", "goal")


def _bank(category: str) -> dict:
    cat = category_for(category)
    return BANK.get(cat["id"]) if cat and cat["id"] in BANK else _GENERIC


def _opt(label: str, **extra) -> dict:
    return {"id": _slug(label), "label": label, **extra}


def _answer(answers: dict, qid: str) -> list[str]:
    value = (answers or {}).get(qid)
    if value is None:
        return []
    if not isinstance(value, list):
        value = [value]
    return [str(v).strip()[:300] for v in value if str(v or "").strip()]


def _selected_modes(category: str, answers: dict) -> list[str]:
    """Production modes implied by the content types the creator picked."""
    by_id = {_slug(label): mode for label, mode in _bank(category)["content"]}
    modes: list[str] = []
    for value in _answer(answers, "content_type"):
        mode = by_id.get(value) or by_id.get(_slug(value))
        if mode and mode not in modes:
            modes.append(mode)
    return modes


def _is_beginner(category: str, answers: dict) -> bool:
    learner = _slug(_bank(category)["experience"][2])
    return learner in {_slug(v) for v in _answer(answers, "experience")}


def build_questions(category: str, niches, answers: dict | None) -> list[dict]:
    """The full contextual question set for these selections (at most five)."""
    answers = answers or {}
    bank = _bank(category)
    label = _category_label(category) or "this subject"
    focus = ", ".join(_niche_labels(category, niches)[:2]) or label
    beginner = _is_beginner(category, answers)
    modes = _selected_modes(category, answers)

    capacity = []
    for index, (cid, text) in enumerate(_CAPACITY):
        option = {"id": cid, "label": text}
        # The only recommendation made: someone starting out is better served
        # by a pace they can keep than by an ambitious one they abandon.
        if beginner and index == 0:
            option["recommended"] = True
        capacity.append(option)
    capacity_prompt = "How much time can you realistically give this each week?"
    if modes:
        hints = "; ".join(_CAPACITY_HINT[m] for m in modes[:2])
        capacity_prompt += f" Your formats involve {hints}."

    goals = [_opt(g) for g in bank["goals"]] + [_opt(g) for g in _SHARED_GOALS]
    if beginner:
        # A learner cannot honestly sell expertise yet; that option is not offered.
        goals = [g for g in goals if "reputation" not in g["label"].lower()
                 and "clients" not in g["label"].lower()]

    return [
        {"id": "content_type",
         "prompt": f"What kind of {label.lower()} videos about {focus} do you want to make?",
         "multi": True, "options": [_opt(text, mode=mode) for text, mode in bank["content"]],
         "allow_custom": True, "allow_skip": True},
        {"id": "experience",
         "prompt": f"What is your real experience with {focus}?",
         "multi": False,
         "options": [_opt(text) for text in bank["experience"]]
                    + [_opt("I research it but have no hands-on experience")],
         "allow_custom": True, "allow_skip": True},
        {"id": "capacity", "prompt": capacity_prompt, "multi": False,
         "options": capacity, "allow_custom": True, "allow_skip": True},
        {"id": "language_region",
         "prompt": "Which language will you record in, and for which region? "
                   "Add the country or region as your own answer.",
         "multi": True, "options": [{"id": code, "label": name} for code, name in LANGUAGES],
         "allow_custom": True, "allow_skip": True},
        {"id": "goal", "prompt": f"What do you want this {label.lower()} channel to do?",
         "multi": True, "options": goals, "allow_custom": True, "allow_skip": True},
    ]


# --- adaptive follow-up bank ------------------------------------------------
# After the core round, the interview continues with questions picked by what
# is still unknown about this creator. Each question is built from the earlier
# answers (formats decide the equipment options, weekly time decides the
# cadence and length options, a second language opens a language-strategy
# question, an income goal opens a monetisation question). Anything the
# creator's profile, the channel's saved persona or the public channel already
# answers is never asked again.

ROUND_SIZE = 5
MAX_INTERVIEW_QUESTIONS = 14

AUDIENCES: dict[str, list[str]] = {
    "technology": ["Developers early in their career", "Experienced engineers", "Non-technical people curious about tech", "Students learning to code"],
    "education": ["School students", "University students", "Adult self-learners", "Teachers and tutors"],
    "gaming": ["New players of a specific game", "Competitive players", "Players looking for what to play next", "Fans of game design and history"],
    "finance": ["People managing money for the first time", "Investors with some experience", "Small-business owners", "People planning for retirement"],
    "business": ["First-time founders", "Freelancers and solo operators", "Managers and team leads", "People curious how companies work"],
    "science": ["Curious general viewers", "School and university students", "Enthusiasts who read the papers", "Teachers looking for explainers"],
    "lifestyle": ["People starting a life change", "People living this way already", "Families and shared households", "People moving to a new place"],
    "food": ["Beginner home cooks", "Confident home cooks wanting technique", "People cooking on a budget", "Food lovers curious about cuisines"],
    "entertainment": ["Casual fans", "Dedicated fans who want depth", "People deciding what to watch, read or play", "Fellow creators and critics"],
    "documentary": ["Curious general viewers", "History and true-story enthusiasts", "Students researching a subject", "People who follow investigations"],
    "health-fitness": ["Complete beginners to training", "Regular trainees wanting progress", "People returning after a break", "Athletes in one sport"],
    "productivity": ["Students", "Knowledge workers", "Freelancers and self-employed people", "People overwhelmed by their tools"],
    "careers": ["Students and graduates", "People changing careers", "Mid-career professionals", "People applying for jobs abroad"],
    "art-design": ["Beginners learning to draw or design", "Working artists and designers", "Hobbyists who create for fun", "Clients and people hiring creatives"],
}
_GENERIC_AUDIENCES = ["Complete beginners", "People with some experience who want depth",
                      "Professionals in the field", "Students"]

AVOIDS: dict[str, list[str]] = {
    "technology": ["Unreleased products and rumours", "Security exploits in detail"],
    "education": ["Doing homework for students", "Exam papers I cannot share legally"],
    "gaming": ["Spoilers", "Gambling and loot-box promotion"],
    "finance": ["Specific buy or sell recommendations", "Cryptocurrency speculation"],
    "business": ["Get-rich-quick schemes", "Naming individuals without sources"],
    "science": ["Medical advice", "Unreviewed preprints presented as settled"],
    "lifestyle": ["Showing my home address or location", "My children or family on camera"],
    "food": ["Diet or weight-loss claims", "Alcohol"],
    "entertainment": ["Spoilers", "Gossip about private lives"],
    "documentary": ["Graphic violence", "Living private individuals"],
    "health-fitness": ["Supplements and sponsorships", "Diagnosis or medical advice"],
    "productivity": ["Hustle culture and overwork", "Paid app promotions"],
    "careers": ["Naming my current employer", "Salary figures without sources"],
    "art-design": ["Copying other artists' styles", "Generative-AI art"],
}
_SHARED_AVOIDS = ["Showing my face on camera", "Politics", "Sponsored content"]

_EQUIPMENT_BY_MODE = {
    "camera": ["A camera or phone that films well", "An external microphone", "Lights"],
    "screen": ["Screen-recording software", "A good microphone"],
    "voice": ["A good microphone", "Editing software for visuals", "Access to stock footage or archive"],
    "hands": ["A tripod or overhead rig", "Lights"],
    "field": ["A portable camera or phone gimbal", "A wireless microphone", "Budget to travel"],
    "live": ["A streaming setup", "A capture card"],
}
_TONES = ["Calm and explanatory", "Energetic and entertaining", "Analytical and data-led",
          "Personal and candid", "Humorous", "Serious and investigative"]
_LEVELS = [("beginner", "Beginner: new to the subject"),
           ("intermediate", "Intermediate: knows the basics"),
           ("advanced", "Advanced: wants expert depth"),
           ("mixed", "Mixed levels")]
_DURATIONS = [("shorts", "Shorts under a minute"), ("3-8min", "3 to 8 minutes"),
              ("8-15min", "8 to 15 minutes"), ("15-30min", "15 to 30 minutes"),
              ("30min-plus", "More than 30 minutes")]
_CADENCES = [("monthly", "About once a month"), ("fortnightly", "Every two weeks"),
             ("weekly", "Once a week"), ("twice-weekly", "Twice a week"),
             ("several-weekly", "Several times a week")]
_MONETISATION = ["Ad revenue", "Sponsorships", "My own products or courses",
                 "Services or clients", "Memberships or donations"]
_LANGUAGE_STRATEGY = ["Separate videos for each language", "One language with subtitles",
                      "Mix languages within a video", "A separate channel per language"]
_INCOME_GOAL = _slug(_SHARED_GOALS[0])

# What each question settles, in the words a prompt (and the creator) reads.
DIMENSION_LABELS = {
    "content_type": "the kind of videos", "experience": "their real experience",
    "capacity": "weekly time", "language_region": "language and region",
    "goal": "the channel's goal", "primary_focus": "which niche leads",
    "audience": "who the videos are for", "audience_knowledge_level": "the audience's level",
    "expertise_areas": "what they know first-hand", "differentiation": "what sets them apart",
    "equipment": "equipment", "preferred_duration": "video length",
    "publishing_cadence": "how often they publish", "tone": "tone",
    "avoid_subjects": "subjects to avoid", "language_strategy": "how they handle several languages",
    "monetisation": "how the channel should earn",
}


def _language_ids(answers: dict) -> list[str]:
    ids = dict(LANGUAGES)
    names = {name.lower(): code for code, name in LANGUAGES}
    out = []
    for value in _answer(answers, "language_region"):
        code = value if value in ids else names.get(value.lower())
        if code and code not in out:
            out.append(code)
    return out


def _capacity_rank(answers: dict) -> int | None:
    """0..3 for the selected weekly-time bucket, None when unknown or custom."""
    ids = [cid for cid, _ in _CAPACITY]
    for value in _answer(answers, "capacity"):
        if value in ids:
            return ids.index(value)
        slug = _slug(value)
        for index, (cid, text) in enumerate(_CAPACITY):
            if slug == _slug(text):
                return index
    return None


def _is_experienced(category: str, answers: dict) -> bool:
    exp = _bank(category)["experience"]
    chosen = {_slug(v) for v in _answer(answers, "experience")}
    return bool(chosen & {_slug(exp[0]), _slug(exp[1])})


def _q(qid: str, prompt: str, options, multi: bool, **extra) -> dict:
    opts = [o if isinstance(o, dict) else _opt(o) for o in options]
    return {"id": qid, "prompt": prompt, "multi": multi, "options": opts,
            "allow_custom": True, "allow_skip": True, "source": "curated",
            "adaptive": True, **extra}


def build_followups(category: str, niches, answers: dict | None) -> list[dict]:
    """Adaptive questions whose wording and options follow the earlier answers.

    Questions that only make sense after a particular answer (a second
    language, an income goal, real experience) appear only once it is given.
    """
    answers = answers or {}
    cat = category_for(category)
    cat_id = cat["id"] if cat else ""
    label = _category_label(category) or "this subject"
    labels = _niche_labels(category, niches)
    focus = ", ".join(labels[:2]) or label
    modes = _selected_modes(category, answers)
    rank = _capacity_rank(answers)
    out: list[dict] = []

    if len(labels) >= 2:
        out.append(_q("primary_focus", "You picked several niches. Which one should lead the channel?",
                      labels[:6], False))
    out.append(_q("audience", f"Who are your {focus} videos mainly for?",
                  AUDIENCES.get(cat_id, _GENERIC_AUDIENCES), True))
    out.append(_q("audience_knowledge_level",
                  "How much do your viewers already know when they start watching?",
                  [{"id": i, "label": t} for i, t in _LEVELS], False))
    if _is_experienced(category, answers):
        out.append(_q("expertise_areas",
                      f"Which parts of {focus} can you speak about from first-hand experience?",
                      labels[:4] + ["The tools and workflows I use every day",
                                    "Mistakes I have made and fixed",
                                    "How it works inside an organisation"], True))
    diff = ["Clearer explanations than most", "Deeper research with sources",
            "Real experiments and results", "A personal story people can follow"]
    if _is_experienced(category, answers):
        diff.insert(0, "First-hand professional experience")
    elif _is_beginner(category, answers):
        diff.insert(0, "Learning in public, honestly")
    regions = [v for v in _answer(answers, "language_region") if not _language_ids({"language_region": [v]})]
    if regions:
        diff.append(f"A focus on {regions[0][:60]}")
    out.append(_q("differentiation", "What will viewers get from you that they do not get elsewhere?",
                  diff, False))
    equipment: list[str] = []
    for mode in modes or list(_EQUIPMENT_BY_MODE):
        for item in _EQUIPMENT_BY_MODE[mode]:
            if item not in equipment:
                equipment.append(item)
    out.append(_q("equipment", "What do you already have to make these videos?",
                  equipment[:7] + ["Only a phone for now"], True))
    durations = list(_DURATIONS)
    if rank is not None and rank <= 1:
        durations = durations[:3]  # a small weekly budget rarely sustains long episodes
    out.append(_q("preferred_duration", "How long should a typical video be?",
                  [{"id": i, "label": t} for i, t in durations], True))
    cadences = list(_CADENCES)
    if rank is not None:
        cadences = cadences[: 2 + rank + (1 if rank >= 2 else 0)]
    out.append(_q("publishing_cadence",
                  "How often do you want to publish?"
                  + (" These options fit the weekly time you chose." if rank is not None else ""),
                  [{"id": i, "label": t} for i, t in cadences], False))
    out.append(_q("tone", "How should your videos feel?", _TONES, True))
    out.append(_q("avoid_subjects", "Is there anything you never want to cover or show?",
                  AVOIDS.get(cat_id, []) + _SHARED_AVOIDS, True))
    if len(_language_ids(answers)) >= 2:
        out.append(_q("language_strategy", "You chose more than one language. How will you handle that?",
                      _LANGUAGE_STRATEGY, False))
    if _INCOME_GOAL in {_slug(v) for v in _answer(answers, "goal")}:
        out.append(_q("monetisation", "How would you like the channel to earn?", _MONETISATION, True))
    return out


def all_questions(category: str, niches, answers: dict | None) -> list[dict]:
    return build_questions(category, niches, answers) + build_followups(category, niches, answers)


# --- what is already known ----------------------------------------------------

# persona field -> the question that field answers
_PERSONA_TO_QID = {
    "expertise": "experience", "formats": "content_type", "recording_constraints": "capacity",
    "goals": "goal", "audience": "audience", "audience_knowledge_level": "audience_knowledge_level",
    "tone": "tone", "equipment": "equipment", "avoid_subjects": "avoid_subjects",
    "preferred_duration": "preferred_duration", "differentiation": "differentiation",
    "publishing_cadence": "publishing_cadence", "expertise_areas": "expertise_areas",
    "language_strategy": "language_strategy", "monetisation": "monetisation",
    "primary_focus": "primary_focus",
}
# Confirmed, approved and edited answers are the creator's. Inferred and rejected
# fields are settled too: the review can approve, edit or reject them, and the
# interview does not ask the same question again.
_CREATOR_PROVENANCE = (None, "USER_SELECTED", "USER_SUPPLIED", "confirmed", "approved", "edited")
_INFERRED_PROVENANCE = ("AI_SUGGESTED", "inferred", "model_inference")


def _values(value) -> list[str]:
    if value in (None, "", [], {}):
        return []
    if isinstance(value, dict):
        return []
    if not isinstance(value, list):
        value = [value]
    return [str(v).strip()[:300] for v in value if str(v or "").strip()]


def _language_answer(language, region=None) -> list[str]:
    out = []
    codes = dict(LANGUAGES)
    names = {name.lower(): code for code, name in LANGUAGES}
    for value in _values(language):
        base = value.split("-")[0].split("_")[0].lower()
        code = value if value in codes else names.get(value.lower()) or (base if base in codes else None)
        out.append(code or value)
    out += [v for v in _values(region) if v not in out]
    return out


def _capacity_from_minutes(minutes) -> str | None:
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        return None
    if minutes <= 0:
        return None
    for limit, cid in ((120, "up-to-2h"), (300, "3-5h"), (600, "6-10h")):
        if minutes <= limit:
            return cid
    return "10h-plus"


def known_answers(profile: dict | None = None, persona: dict | None = None,
                  channel_public: dict | None = None) -> dict:
    """{qid: {"values": [...], "source": ...}} for what is already answered.

    The creator's own statements, an approved or edited field, and a rejected
    field are not asked again. An AI suggestion is also not asked again: the
    persona review is where it is approved, edited or rejected. Public channel
    facts settle the language question only.
    Priority: channel persona > profile > public channel.
    """
    known: dict[str, dict] = {}

    def put(qid: str, values: list[str], source: str) -> None:
        if values and qid not in known:
            known[qid] = {"values": values[:12], "source": source}

    for field, raw in (persona or {}).items():
        wrapped = isinstance(raw, dict) and "value" in raw
        value = raw.get("value") if wrapped else raw
        provenance = raw.get("provenance") if wrapped else None
        qid = "language_region" if field == "language" else _PERSONA_TO_QID.get(field)
        if provenance == "rejected":
            if qid and qid not in known:
                known[qid] = {"values": [], "source": "rejected"}
            continue
        if provenance not in _CREATOR_PROVENANCE and provenance not in _INFERRED_PROVENANCE:
            continue
        source = "inferred" if provenance in _INFERRED_PROVENANCE else "channel_persona"
        if field == "language":
            region = (persona or {}).get("region")
            region_value = region.get("value") if isinstance(region, dict) else region
            put("language_region", _language_answer(value, region_value), source)
        elif field in _PERSONA_TO_QID:
            put(_PERSONA_TO_QID[field], _values(value), source)
    profile = profile or {}
    if profile.get("language") or profile.get("region"):
        put("language_region", _language_answer(profile.get("language"), profile.get("region")),
            "profile")
    put("experience", _values(profile.get("expertise")), "profile")
    put("content_type", _values(profile.get("preferred_formats")), "profile")
    put("goal", _values(profile.get("goals")), "profile")
    put("audience", _values(profile.get("audience")), "profile")
    put("avoid_subjects", _values(profile.get("avoid_topics")), "profile")
    capacity = _capacity_from_minutes(profile.get("weekly_recording_minutes"))
    if capacity:
        put("capacity", [capacity], "profile")
    public = channel_public if isinstance(channel_public, dict) else {}
    if public.get("default_language"):
        put("language_region", _language_answer(public["default_language"], public.get("country")),
            "public_channel")
    return known


def effective_answers(answers: dict | None, known: dict | None) -> dict:
    """The interview's answers plus what the creator already stated elsewhere.

    Public channel facts are NOT merged: build_persona labels those itself as
    PUBLIC_CHANNEL_OBSERVED, and merging would relabel them as selections.
    """
    out = dict(answers or {})
    for qid, item in (known or {}).items():
        if qid not in out and item.get("source") in ("profile", "channel_persona"):
            out[qid] = list(item["values"])
    return out


def next_questions(category: str, niches, answers: dict | None,
                   known: dict | None = None, skipped=None) -> dict:
    """The next round: at most ``ROUND_SIZE`` questions about what is unknown.

    The core round (formats, experience, time, language, goal) comes first;
    after it, adaptive follow-ups built from those answers. A question is never
    returned when this interview, the profile or the channel already answers
    it, or when the creator skipped it.
    """
    answers = answers or {}
    known = known or {}
    effective = effective_answers(answers, known)
    settled = set(effective) | set(known) | {str(s) for s in (skipped or [])}
    asked = len({qid for qid in set(answers) | {str(s) for s in (skipped or [])}})
    unknown = [q for q in all_questions(category, niches, effective) if q["id"] not in settled]
    core = [q for q in unknown if not q.get("adaptive")]
    pending = core or unknown
    room = max(0, MAX_INTERVIEW_QUESTIONS - asked)
    batch = pending[:min(ROUND_SIZE, room)]
    return {
        "questions": batch, "done": not batch,
        "round": "core" if core else ("followup" if batch else "complete"),
        "unknown": [q["id"] for q in unknown],
        "known": {qid: {"values": item["values"], "source": item["source"],
                        "label": DIMENSION_LABELS.get(qid, qid)}
                  for qid, item in known.items() if qid not in answers},
    }


def _resolve_answer(category: str, niches, answers: dict, qid: str) -> tuple[list[str], str | None]:
    """(labels, provenance) for one answered question; ([], None) when unanswered."""
    values = _answer(answers, qid)
    if not values:
        return [], None
    question = next((q for q in all_questions(category, niches, answers) if q["id"] == qid), None)
    options = {o["id"]: o["label"] for o in (question or {}).get("options", [])}
    labels, custom = [], False
    for value in values:
        if value in options:
            labels.append(options[value])
        elif _slug(value) in options:
            labels.append(options[_slug(value)])
        else:
            labels.append(value)
            custom = True
    return labels, ("USER_SUPPLIED" if custom else "USER_SELECTED")


# --- curated scenarios -----------------------------------------------------

SCENARIO_FIELDS = (
    "concept", "audience", "positioning", "primary_niche", "supporting_niches",
    "pillars", "formats", "differentiation", "example_videos", "effort",
    "production_requirements", "advantages", "limitations",
)
_ARCHETYPES = ("specialist", "foundations", "journal", "questions")


def _scenario(archetype: str, primary: str, others: list[str], ctx: dict) -> dict:
    formats = ctx["formats"]
    experience = ctx["experience"]
    capacity = ctx["capacity"]
    supporting = others[:2]
    lead_format = formats[0] if formats else None
    requirements = [MODES[m] for m in ctx["modes"]]
    if capacity:
        requirements.append(f"Time you selected: {capacity}")
    base = {
        "id": f"cur-{archetype}-{_slug(primary)}",
        "source": "curated",
        "primary_niche": primary,
        "supporting_niches": supporting,
        "formats": formats,
        "production_requirements": requirements,
        "effort": capacity,  # only what the creator said they can give
    }
    if archetype == "specialist":
        base.update({
            "concept": f"A focused channel on {primary}",
            "audience": f"People who already care about {primary} and want depth",
            "positioning": f"One subject, covered thoroughly: {primary}",
            "pillars": [f"{primary}: core topics", f"{primary}: common mistakes",
                        f"{primary}: what is changing"],
            "differentiation": "Depth on a single subject instead of broad coverage",
            "example_videos": [f"The parts of {primary} most people get wrong",
                               f"{primary}: a complete walkthrough of one real example"],
            "advantages": ["A clear promise a viewer understands at once",
                           "Each video builds on the last"],
            "limitations": ["A narrow subject can run short of topics",
                            "Depth requires real command of the subject"],
        })
    elif archetype == "foundations":
        base.update({
            "concept": f"{primary} from the ground up",
            "audience": f"People who are new to {primary}",
            "positioning": f"The starting point for someone beginning {primary}",
            "pillars": [f"{primary}: first principles", f"{primary}: step-by-step basics"]
                       + [f"How {s} connects" for s in supporting[:1]],
            "differentiation": "Assumes no prior knowledge and follows a deliberate order",
            "example_videos": [f"{primary}: where to start",
                               f"Five terms in {primary} explained plainly"],
            "advantages": ["Beginner material stays useful for a long time",
                           "Topics follow a natural sequence"],
            "limitations": ["Beginner subjects are widely covered already",
                            "Viewers may move on once they know the basics"],
        })
    elif archetype == "journal":
        base.update({
            "concept": f"A working journal of {primary}",
            "audience": f"People doing or learning {primary} alongside you",
            "positioning": f"What actually happens when you practise {primary}, recorded as it happens",
            "pillars": ["Progress updates", "What worked and what did not"]
                       + [f"Experiments in {s}" for s in supporting[:1]],
            "differentiation": "First-hand and specific rather than general advice",
            "example_videos": [f"What I worked on in {primary} this week",
                               f"A mistake I made with {primary}, and the fix"],
            "advantages": ["Needs little separate research: the work is the material",
                           "Honest about being in progress"],
            "limitations": ["Depends on you having ongoing work to show",
                            "Harder for a new viewer to join mid-way"],
        })
    else:
        both = f"{primary} and {supporting[0]}" if supporting else primary
        base.update({
            "concept": f"Answering real questions about {both}",
            "audience": f"People with a specific question about {both}",
            "positioning": f"One clear question about {both} answered per video",
            "pillars": [f"{primary}: frequently asked questions", "Myths and misconceptions"]
                       + [f"{s}: frequently asked questions" for s in supporting[:1]],
            "differentiation": "Each video answers one stated question, with sources",
            "example_videos": [f"A common question about {primary}, answered with sources",
                               f"Is the usual advice about {primary} actually right?"],
            "advantages": ["Each video stands alone", "Short videos are feasible"],
            "limitations": ["You need a supply of real questions, which takes research",
                            "Less continuity between videos"],
        })
    if experience:
        base["differentiation"] += f". Built on what you told us: {experience}"
    if lead_format:
        base["positioning"] += f", mainly as {lead_format.lower()}"
    return base


def curated_scenarios(category: str, niches, answers: dict | None,
                      exclude=None, count: int | None = None) -> list[dict]:
    """Compose scenarios only from the creator's own selections."""
    answers = answers or {}
    labels = _niche_labels(category, niches)
    if not labels:
        return []
    formats, _ = _resolve_answer(category, niches, answers, "content_type")
    experience, _ = _resolve_answer(category, niches, answers, "experience")
    capacity, _ = _resolve_answer(category, niches, answers, "capacity")
    ctx = {
        "formats": formats, "modes": _selected_modes(category, answers),
        "experience": experience[0] if experience else None,
        "capacity": capacity[0] if capacity else None,
    }
    archetypes = list(_ARCHETYPES)
    if _is_beginner(category, answers):
        # Someone learning cannot honestly lead with depth; start with the
        # formats that suit a learner.
        archetypes = ["journal", "foundations", "questions", "specialist"]
    excluded = {str(x) for x in (exclude or [])}
    want = max(3, min(4, int(count or 4)))
    out: list[dict] = []
    # Round-robin so the first set differs in both archetype and primary niche.
    for offset in range(len(labels)):
        for index, archetype in enumerate(archetypes):
            primary = labels[(index + offset) % len(labels)]
            others = [x for x in labels if x != primary]
            scenario = _scenario(archetype, primary, others, ctx)
            if scenario["id"] in excluded or scenario["concept"] in excluded:
                continue
            if any(s["id"] == scenario["id"] for s in out):
                continue
            out.append(scenario)
            if len(out) >= want:
                return out
    return out


# --- persona ---------------------------------------------------------------

PERSONA_FIELDS = (
    "expertise", "niche", "audience", "audience_knowledge_level", "language",
    "region", "tone", "formats", "production_capabilities", "equipment",
    "interests", "avoid_subjects", "goals", "preferred_duration",
    "differentiation", "recording_constraints",
)
# Asked by the adaptive follow-ups; null until the creator answers them.
PERSONA_EXTRA_FIELDS = ("publishing_cadence", "expertise_areas", "language_strategy",
                        "monetisation")


def _field(value, provenance: str | None) -> dict:
    if value in (None, "", [], {}):
        return {"value": None, "provenance": None}
    return {"value": value, "provenance": provenance}


def _cadence(capacity: list[str], publishing: list[str]) -> dict | None:
    """Only what the creator chose; a frequency is never derived from time."""
    out = {}
    if capacity:
        out["weekly_time"] = capacity[0]
    if publishing:
        out["publishing"] = publishing[0]
    return out or None


def build_persona(category: str, niches, answers: dict | None, scenarios=None,
                  channel_public: dict | None = None) -> dict:
    """Assemble the persona. A field nobody supplied stays ``value: null``:
    no experience, demographic, tone or equipment is ever inferred."""
    answers = answers or {}
    public = channel_public if isinstance(channel_public, dict) else {}
    labels = _niche_labels(category, niches)
    scenario = next((s for s in (scenarios or []) if isinstance(s, dict)), {}) or {}
    scenario_prov = "AI_SUGGESTED" if scenario.get("source") == "ai" else "USER_SELECTED"

    def from_answer(qid: str, single: bool = False) -> dict:
        values, prov = _resolve_answer(category, niches, answers, qid)
        if not values:
            return _field(None, None)
        return _field(values[0] if single else values, prov)

    def from_scenario(key: str) -> dict:
        return _field(scenario.get(key), scenario_prov)

    def supplied(qid: str, single: bool = True) -> dict:
        values = _answer(answers, qid)
        if not values:
            return _field(None, None)
        return _field(values[0] if single else values, "USER_SUPPLIED")

    def joined(qid: str) -> dict:
        """A multi-select answer as one readable string (prompts read text)."""
        values, prov = _resolve_answer(category, niches, answers, qid)
        values = [v for v in values if v != "not_sure"]
        return _field("; ".join(values) if values else None, prov)

    def answered(qid: str) -> bool:
        return any(v != "not_sure" for v in _answer(answers, qid))

    # Language and region: the language options are selected; anything else in
    # that answer is the creator's own text and is kept as the region.
    lang_ids = dict(LANGUAGES)
    lang_names = {name.lower(): name for name in lang_ids.values()}
    languages, regions = [], []
    for value in _answer(answers, "language_region"):
        if value in lang_ids:
            languages.append(lang_ids[value])
        elif value.lower() in lang_names:
            languages.append(lang_names[value.lower()])
        else:
            regions.append(value)
    if languages:
        language = _field(languages if len(languages) > 1 else languages[0], "USER_SELECTED")
    elif answers.get("language"):
        language = supplied("language")
    elif public.get("default_language"):
        language = _field(public["default_language"], "PUBLIC_CHANNEL_OBSERVED")
    else:
        language = _field(None, None)
    if regions:
        region = _field(regions[0], "USER_SUPPLIED")
    elif answers.get("region"):
        region = supplied("region")
    elif public.get("country"):
        region = _field(public["country"], "PUBLIC_CHANNEL_OBSERVED")
    else:
        region = _field(None, None)

    focus, focus_prov = _resolve_answer(category, niches, answers, "primary_focus")
    if focus:
        # The creator's own choice of lead niche wins over a scenario's.
        primary, primary_prov = focus[0], focus_prov
    else:
        primary = scenario.get("primary_niche") or (labels[0] if labels else None)
        primary_prov = scenario_prov if scenario.get("primary_niche") else "USER_SELECTED"
    modes = [MODES[m] for m in _selected_modes(category, answers)]
    persona = {
        "expertise": from_answer("experience", single=True),
        "niche": _field(primary, primary_prov),
        "audience": joined("audience") if answered("audience") else from_scenario("audience"),
        "audience_knowledge_level": (
            from_answer("audience_knowledge_level", single=True)
            if answered("audience_knowledge_level")
            else from_scenario("audience_knowledge_level")
        ),
        "language": language,
        "region": region,
        "tone": joined("tone") if answered("tone") else from_scenario("tone"),
        "formats": from_answer("content_type"),
        "production_capabilities": _field(modes, "USER_SELECTED"),
        "equipment": from_answer("equipment"),
        "interests": _field(labels, "USER_SELECTED"),
        "avoid_subjects": from_answer("avoid_subjects"),
        "goals": from_answer("goal"),
        "preferred_duration": (
            joined("preferred_duration") if answered("preferred_duration")
            else from_scenario("preferred_duration")
        ),
        "differentiation": (
            from_answer("differentiation", single=True) if answered("differentiation")
            else from_scenario("differentiation")
        ),
        "recording_constraints": from_answer("capacity", single=True),
        "publishing_cadence": from_answer("publishing_cadence", single=True),
        "expertise_areas": from_answer("expertise_areas"),
        "language_strategy": from_answer("language_strategy", single=True),
        "monetisation": from_answer("monetisation"),
    }
    if public.get("display_name"):
        persona["channel_name"] = _field(public["display_name"], "PUBLIC_CHANNEL_OBSERVED")
    if public.get("description"):
        persona["channel_description"] = _field(public["description"], "PUBLIC_CHANNEL_OBSERVED")

    capacity, _ = _resolve_answer(category, niches, answers, "capacity")
    formats, _ = _resolve_answer(category, niches, answers, "content_type")
    pillars = [str(p) for p in (scenario.get("pillars") or []) if str(p).strip()][:6]
    strategy = {
        "category": _category_label(category) or None,
        "primary_niche": primary,
        "supporting_niches": scenario.get("supporting_niches")
                             or [x for x in labels if x != primary][:3],
        "concept": scenario.get("concept"),
        "positioning": scenario.get("positioning"),
        "pillars": pillars,
        "formats": scenario.get("formats") or formats,
        # Cadence is only recorded when the creator chose a weekly time budget;
        # a publishing frequency is never assumed from it.
        "cadence": _cadence(capacity, _resolve_answer(category, niches, answers,
                                                      "publishing_cadence")[0]),
        "scenario_id": scenario.get("id"),
        "scenario_source": scenario.get("source") or None,
    }
    interests: list[dict] = []
    seen: set[str] = set()
    for label in labels + pillars:
        key = label.lower()
        if key in seen:
            continue
        seen.add(key)
        interests.append({
            "label": label,
            "question": f"What is changing in {label}, and what do viewers still "
                        f"find confusing about it?",
        })
    return {"persona": persona, "strategy": strategy,
            "suggested_interests": interests[:10], "provenances": list(PROVENANCES)}


# --- AI jobs ---------------------------------------------------------------
#
# The chain, end to end:
#   1. A route builds the curated answer and, when the creator's own device is
#      online, queues ONE typed job on `jobs` (kind = capability =
#      TEXT_INFERENCE | CREATIVE_INFERENCE, user_id = the creator, payload =
#      {system, prompt, schema, kind: onboarding_*, model, ...}).
#   2. `local/worker_client.py` claims by (user_id, capability), sends
#      system + prompt + "Return JSON only. Schema: ..." to the local model and
#      completes with result = {kind, model, output} where `output` is the raw
#      model text (capped at 8000 characters by the client).
#   3. `GET /onboarding/jobs/{id}` parses that text tolerantly (code fences,
#      prose around the object, a bare array, a truncated tail), validates each
#      item against the schema, drops anything that asserts demand or invents
#      the creator's experience or audience demographics, and returns the
#      contract shape with the model the worker reported.

SYSTEM = (
    "You help a creator plan a YouTube channel. Use only the selections given. "
    "You have no data about search demand, trends or audiences: never claim "
    "observed demand, never promise growth, never use the word 'guaranteed', "
    "and never invent the creator's experience, credentials, age, gender, "
    "income or any audience demographics. Phrase reasons as considerations. "
    "Reply with exactly one JSON object and nothing else: no markdown, no code "
    "fence, no commentary before or after it."
)
_STR = {"type": "string", "minLength": 1, "maxLength": 400}
_STR_LIST = {"type": "array", "items": _STR, "maxItems": 8}
# A model has no evidence, so it may never assert current demand.
AI_OPPORTUNITY_TYPES = ("EMERGING_OPPORTUNITY", "EVERGREEN_OPPORTUNITY", "LONG_TERM_HYPOTHESIS")
_NICHE_ITEM = {
    "type": "object", "required": ["label", "why", "opportunity_type"],
    "properties": {
        "label": {"type": "string", "minLength": 2, "maxLength": 120},
        "why": _STR,
        "opportunity_type": {"enum": list(AI_OPPORTUNITY_TYPES)},
        "horizon": {"enum": list(("now", "2027", "2030"))},
    },
}
NICHES_SCHEMA = {
    "type": "object", "required": ["niches"],
    "properties": {"niches": {"type": "array", "minItems": 1, "maxItems": 12,
                              "items": _NICHE_ITEM}},
}
_SCENARIO_ITEM = {
    "type": "object",
    "required": ["concept", "audience", "positioning", "primary_niche", "pillars",
                 "formats", "differentiation", "example_videos", "effort",
                 "production_requirements", "advantages", "limitations"],
    "properties": {
        "concept": _STR, "audience": _STR, "positioning": _STR, "primary_niche": _STR,
        "supporting_niches": _STR_LIST, "pillars": _STR_LIST, "formats": _STR_LIST,
        "differentiation": _STR, "example_videos": _STR_LIST, "effort": _STR,
        "production_requirements": _STR_LIST, "advantages": _STR_LIST,
        "limitations": _STR_LIST,
    },
}
SCENARIOS_SCHEMA = {
    "type": "object", "required": ["scenarios"],
    "properties": {"scenarios": {"type": "array", "minItems": 1, "maxItems": 4,
                                 "items": _SCENARIO_ITEM}},
}
_QUESTION_ITEM = {
    "type": "object", "required": ["prompt", "options"],
    "properties": {
        "prompt": {"type": "string", "minLength": 8, "maxLength": 240},
        "multi": {"type": "boolean"},
        "options": {"type": "array", "minItems": 2, "maxItems": 6,
                    "items": {"type": "string", "minLength": 1, "maxLength": 120}},
    },
}
QUESTIONS_SCHEMA = {
    "type": "object", "required": ["questions"],
    "properties": {"questions": {"type": "array", "minItems": 1, "maxItems": 2,
                                 "items": _QUESTION_ITEM}},
}
KNOWLEDGE_LEVELS = ("beginner", "intermediate", "advanced", "mixed")
# The only persona fields a model may propose. Everything else (experience,
# language, region, equipment, formats, goals, constraints) is the creator's.
AI_PERSONA_FIELDS = ("audience", "audience_knowledge_level", "tone",
                     "preferred_duration", "differentiation")
PERSONA_SCHEMA = {
    "type": "object",
    "properties": {
        "audience": _STR, "audience_knowledge_level": {"enum": list(KNOWLEDGE_LEVELS)},
        "tone": _STR, "preferred_duration": _STR, "differentiation": _STR,
        "interests": {"type": "array", "maxItems": 6, "items": {
            "type": "object", "required": ["label"],
            "properties": {"label": {"type": "string", "minLength": 2, "maxLength": 120},
                           "question": _STR},
        }},
    },
}
JOB_KINDS = {
    "onboarding_niches": NICHES_SCHEMA, "onboarding_questions": QUESTIONS_SCHEMA,
    "onboarding_scenarios": SCENARIOS_SCHEMA, "onboarding_persona": PERSONA_SCHEMA,
}
_LIST_KEY = {"onboarding_niches": "niches", "onboarding_questions": "questions",
             "onboarding_scenarios": "scenarios"}
_ITEM_SCHEMA = {"onboarding_niches": _NICHE_ITEM, "onboarding_questions": _QUESTION_ITEM,
                "onboarding_scenarios": _SCENARIO_ITEM}
_BANNED = re.compile(
    r"guarantee|proven demand|high demand|in demand|trending now|will go viral|"
    r"fast[- ]growing|rapidly growing|booming|exploding", re.I)
# Audience demographics the model cannot know.
_DEMOGRAPHIC = re.compile(
    r"\baged?\s*\d|\b\d{2}\s*(?:-|–|to)\s*\d{2}\b|\b\d+\s*%|year[- ]olds?\b|"
    r"\bmillennials?\b|\bgen[- ]?[xyz]\b|\bboomers?\b|\bmales?\b|\bfemales?\b|"
    r"\bhigh[- ]income\b|\blow[- ]income\b|\bearning (?:over|under|more|less)\b", re.I)
# Experience or credentials attributed to the creator that they never supplied.
_EXPERIENCE = re.compile(
    r"\b\d+\+?\s*years?(?:'|’)?(?: of)?\s+(?:experience|expertise|in the (?:industry|field))|"
    r"\b(?:decade|decades) of (?:experience|expertise)|"
    r"\bas an? (?:expert|veteran|seasoned|certified|qualified|licensed|award[- ]winning)\b|"
    r"\byour (?:degree|phd|certification|credentials|qualifications)\b", re.I)
# A follow-up question may not ask for personal data.
_PERSONAL_QUESTION = re.compile(
    r"\bhow old\b|\byour age\b|\bgender\b|\bincome\b|\bsalary\b|\bethnic|\breligio|"
    r"\bmarital\b|\bhome address\b|\bphone number\b", re.I)
_SHORT_TYPES = {"EMERGING": "EMERGING_OPPORTUNITY", "EVERGREEN": "EVERGREEN_OPPORTUNITY",
                "LONG_TERM": "LONG_TERM_HYPOTHESIS", "LONG-TERM": "LONG_TERM_HYPOTHESIS"}

_JSON_RULES = (
    "\n\nOutput rules: reply with exactly one JSON object, no markdown and no code "
    "fence. Use exactly the keys shown, in English unless the creator's language "
    "answer says otherwise. Keep every string under 160 characters and every list "
    "to at most 3 items. Use only what the creator told you above; where something "
    "is unknown, do not guess it. Never state the creator's years of experience, "
    "credentials, age or the audience's age, gender or income.\nJSON shape: "
)
_SHAPES = {
    "onboarding_niches": (
        '{"niches":[{"label":"...","why":"one sentence, a consideration","opportunity_type":'
        '"EVERGREEN_OPPORTUNITY|EMERGING_OPPORTUNITY|LONG_TERM_HYPOTHESIS"}]}'),
    "onboarding_questions": (
        '{"questions":[{"prompt":"...?","multi":false,"options":["...","...","..."]}]}'),
    "onboarding_scenarios": (
        '{"scenarios":[{"concept":"...","audience":"...","positioning":"...",'
        '"primary_niche":"...","supporting_niches":["..."],"pillars":["..."],'
        '"formats":["..."],"differentiation":"...","example_videos":["..."],'
        '"effort":"...","production_requirements":["..."],"advantages":["..."],'
        '"limitations":["..."]}]}'),
    "onboarding_persona": (
        '{"audience":"...","audience_knowledge_level":"beginner|intermediate|advanced|mixed",'
        '"tone":"...","preferred_duration":"...","differentiation":"...",'
        '"interests":[{"label":"...","question":"...?"}]}'),
}


def build_prompt(kind: str, context: str, task: str) -> str:
    """Creator context + task + the strict JSON contract for this job kind."""
    return f"{context}\n\n{task}{_JSON_RULES}{_SHAPES[kind]}"


def parse_model_output(raw, list_key: str | None = None) -> dict:
    """The model's text -> one JSON object.

    Tolerates what local chat models actually return: a ```json fence, prose
    before or after the object, a `<think>` preamble, a bare array for a schema
    that wraps one array, and an answer cut off mid-array (only the items that
    are complete are kept; nothing is repaired or invented).
    """
    text = re.sub(r"<think>.*?</think>", "", str(raw or ""), flags=re.S | re.I).strip()
    fence = re.search(r"```[a-zA-Z0-9_-]*\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    elif text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z0-9_-]*", "", text).strip()
    decoder = json.JSONDecoder()
    values, index = [], 0
    while index < len(text) and len(values) < 40:
        if text[index] in "{[":
            try:
                value, end = decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                index += 1
                continue
            values.append(value)
            index += end
            continue
        index += 1
    if not values:
        raise ValueError("the model returned no JSON")
    first = values[0]
    if isinstance(first, dict) and (list_key is None or list_key in first):
        return first
    if list_key:
        if isinstance(first, list):
            return {list_key: first}
        # A truncated wrapper: the complete inner objects are still real output.
        items = [v for v in values if isinstance(v, dict)]
        if items:
            return {list_key: items}
    if isinstance(first, dict):
        return first
    raise ValueError("the model returned a non-object JSON value")


def _clip(value, limit: int = 400):
    return value.strip()[:limit] if isinstance(value, str) else value


def _as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    return [v for v in value if isinstance(v, str) and v.strip()] if isinstance(value, list) else []


def _text_of(value) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _invents_experience(text: str, context: str) -> bool:
    """True when the text attributes experience the creator did not supply."""
    known = (context or "").lower()
    return any(m.group(0).lower() not in known for m in _EXPERIENCE.finditer(text or ""))


def _valid(item: dict, schema: dict) -> bool:
    import jsonschema

    try:
        jsonschema.validate(item, schema)
    except jsonschema.ValidationError:
        return False
    return True


def _shape_niches(items: list, horizon: str, context: str) -> list[dict]:
    out, seen = [], set()
    for item in items[:12]:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("opportunity_type") or "").strip().upper().replace(" ", "_")
        item = {"label": _clip(item.get("label"), 120), "why": _clip(item.get("why")),
                "opportunity_type": _SHORT_TYPES.get(kind, kind)}
        # CURRENT_OBSERVED_OPPORTUNITY (or anything else) fails the enum: a
        # model has no evidence and the item is dropped, never relabelled.
        if not _valid(item, _NICHE_ITEM):
            continue
        blob = f"{item['label']} {item['why']}"
        if _BANNED.search(blob) or _invents_experience(blob, context):
            continue
        ident = "ai-" + _slug(item["label"])
        if ident in seen:
            continue
        seen.add(ident)
        out.append({"id": ident, "label": item["label"], "why": item["why"],
                    "opportunity_type": item["opportunity_type"],
                    "horizon": horizon, "source": "ai"})
    return out


def _shape_scenarios(items: list, context: str) -> list[dict]:
    out, seen = [], set()
    strings = ("concept", "audience", "positioning", "primary_niche",
               "differentiation", "effort")
    for raw in items[:12]:
        if not isinstance(raw, dict) or len(out) >= 4:
            continue
        item = {}
        for field in SCENARIO_FIELDS:
            value = raw.get(field)
            if field in strings:
                if isinstance(value, list):
                    value = "; ".join(str(v) for v in value if v)
                item[field] = _clip(value)
            else:
                item[field] = [_clip(v) for v in _as_list(value)][:8]
        if not _valid(item, _SCENARIO_ITEM):
            continue
        blob = " ".join(_text_of(item[f]) for f in SCENARIO_FIELDS)
        if (_BANNED.search(blob) or _invents_experience(blob, context)
                or _DEMOGRAPHIC.search(item["audience"])):
            continue
        ident = "ai-" + _slug(item["concept"])
        if ident in seen:
            continue
        seen.add(ident)
        out.append({**item, "id": ident, "source": "ai"})
    return out


def _shape_questions(items: list) -> list[dict]:
    out, seen = [], set()
    for raw in items:
        if not isinstance(raw, dict) or len(out) >= 2:
            continue
        options = []
        for option in raw.get("options") or []:
            label = option.get("label") if isinstance(option, dict) else option
            label = _clip(label, 120)
            if isinstance(label, str) and label and label not in options:
                options.append(label)
        item = {"prompt": _clip(raw.get("prompt"), 240), "options": options[:6],
                "multi": bool(raw.get("multi"))}
        if not _valid(item, _QUESTION_ITEM):
            continue
        blob = item["prompt"] + " " + " ".join(item["options"])
        if _PERSONAL_QUESTION.search(blob) or _BANNED.search(blob):
            continue
        ident = "ai-" + _slug(item["prompt"])
        if ident in seen or ident[3:] in QUESTION_IDS:
            continue
        seen.add(ident)
        out.append({"id": ident, "prompt": item["prompt"], "multi": item["multi"],
                    "options": [{"id": _slug(o), "label": o} for o in item["options"]],
                    "allow_custom": True, "allow_skip": True, "optional": True,
                    "source": "ai"})
    return out


def merge_persona_ai(base: dict, proposal: dict, context: str = "") -> tuple[dict, list[str]]:
    """Fill ONLY empty AI-proposable fields, tagged AI_SUGGESTED.

    A field the creator selected or wrote is never touched, a field outside
    `AI_PERSONA_FIELDS` is never written, and anything the model did not
    supply (or supplied with invented experience or demographics) stays null.
    """
    out = json.loads(json.dumps(base or {}))
    persona = out.setdefault("persona", {})
    filled: list[str] = []
    for field in AI_PERSONA_FIELDS:
        current = persona.get(field) or {}
        if current.get("value") not in (None, "", [], {}):
            continue  # the creator's selection (or a chosen scenario) wins
        value = _clip(proposal.get(field))
        if not isinstance(value, str) or not value:
            continue
        if field == "audience_knowledge_level":
            value = value.lower()
            if value not in KNOWLEDGE_LEVELS:
                continue
        if _BANNED.search(value) or _invents_experience(value, context):
            continue
        if field == "audience" and _DEMOGRAPHIC.search(value):
            continue
        persona[field] = {"value": value, "provenance": "AI_SUGGESTED"}
        filled.append(field)
    interests = list(out.get("suggested_interests") or [])
    known = {str(i.get("label") or "").lower() for i in interests if isinstance(i, dict)}
    added = 0
    for item in proposal.get("interests") or []:
        if not isinstance(item, dict):
            continue
        label = _clip(item.get("label"), 120)
        if not isinstance(label, str) or len(label) < 2 or label.lower() in known:
            continue
        question = _clip(item.get("question"))
        blob = f"{label} {question or ''}"
        if _BANNED.search(blob) or _invents_experience(blob, context):
            continue
        known.add(label.lower())
        interests.append({"label": label, "source": "ai",
                          "question": question if isinstance(question, str) and question
                          else f"What is changing in {label}, and what do viewers "
                               f"still find confusing about it?"})
        added += 1
        if added >= 6:
            break
    out["suggested_interests"] = interests[:14]
    if added:
        filled.append("suggested_interests")
    return out, filled


def shape_result(kind: str, payload: dict, model: str | None = None,
                 horizon: str | None = None, context: str = "",
                 base: dict | None = None) -> dict:
    """Parsed model output -> the contract shape. Raises on unusable output.

    Items are validated one by one: a single bad item (wrong enum, missing
    field, a demand claim, invented experience) is dropped, and the result is
    a failure only when nothing usable is left.
    """
    if kind not in JOB_KINDS or not isinstance(payload, dict):
        raise ValueError("not an onboarding result")
    if kind == "onboarding_persona":
        merged, filled = merge_persona_ai(base or {}, payload, context)
        if not filled:
            raise ValueError("no usable persona suggestion in the model output")
        return {**merged, "source": "ai", "model": model, "ai_fields": filled}
    key = _LIST_KEY[kind]
    items = payload.get(key)
    if not isinstance(items, list):
        raise ValueError(f"the model output has no `{key}` list")
    if kind == "onboarding_niches":
        shaped = _shape_niches(items, horizon if horizon in HORIZONS else "now", context)
    elif kind == "onboarding_questions":
        shaped = _shape_questions(items)
    else:
        shaped = _shape_scenarios(items, context)
    if not shaped:
        raise ValueError(f"no usable item in the model's `{key}`")
    return {"source": "ai", "model": model, key: shaped}


def device_state(user_id: str) -> str:
    """ready | no_device | device_offline | not_configured | unknown."""
    if not execution.is_remote():
        return "not_configured"
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT count(*), count(*) FILTER (WHERE last_seen_at > now() - "
                    f"interval '{ONLINE_SECONDS} seconds') FROM worker_devices "
                    "WHERE user_id = %s AND status = 'paired'",
                    (user_id,),
                )
                paired, online = cur.fetchone()
    except Exception:  # noqa: BLE001 - the curated answer is still valid
        return "unknown"
    if not paired:
        return "no_device"
    return "ready" if online else "device_offline"


# Hard deadline for one onboarding inference job. The device refuses to start
# (and stops generating) past it, and the status route reports a job that
# missed it as failed, so the wizard never waits on a model indefinitely: the
# curated answer is already on screen.
AI_DEADLINE_SECONDS = 90


def _expired(deadline) -> bool:
    import time

    try:
        return deadline is not None and float(deadline) < time.time()
    except (TypeError, ValueError):
        return False


def enqueue_ai(user_id: str, kind: str, prompt: str,
               extra: dict | None = None) -> tuple[str | None, str | None]:
    """Queue a typed job for the creator's paired device. (job_id, model).

    Only the remote-worker path is used. In any other execution mode there is
    no job: the curated answer stands, and no paid or recorded provider is
    called in its place. `model` is the model REQUESTED; the model actually
    used is reported by the worker in the job result.
    """
    if not execution.is_remote():
        return None, None
    creative = kind in ("onboarding_scenarios", "onboarding_persona")
    model = (settings.creative_model if creative else "") or settings.worker_text_model or None
    capability = "CREATIVE_INFERENCE" if creative else "TEXT_INFERENCE"
    import time

    body = {"system": SYSTEM, "prompt": prompt, "schema": JOB_KINDS[kind],
            "kind": kind, "model": model, **(extra or {}),
            "deadline_epoch": round(time.time() + AI_DEADLINE_SECONDS, 3)}
    key = remote_inference._key(user_id, kind, model or "", SYSTEM, prompt)
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                job_id = remote_inference._enqueue(cur, user_id, capability, key, body)
                # The idempotency key returns an earlier identical job. One that
                # already failed, or missed its deadline, would pin this request
                # to a dead job forever.
                cur.execute("SELECT state, payload->>'deadline_epoch' FROM jobs "
                            "WHERE id = %s", (job_id,))
                row = cur.fetchone()
                stale = (bool(row) and row[0] in ("queued", "running") and len(row) > 1
                         and _expired(row[1]))
                if row and (row[0] not in ("queued", "running", "done") or stale):
                    import uuid

                    job_id = remote_inference._enqueue(
                        cur, user_id, capability, f"{key}:r{uuid.uuid4().hex[:8]}", body)
    except Exception:  # noqa: BLE001 - the curated answer is still valid
        return None, None
    return job_id, model


def _ai(user_id: str, kind: str, prompt: str, extra: dict | None = None) -> dict:
    """The AI half of an onboarding response. Never raises, never blocks."""
    state = device_state(user_id)
    if state != "ready":
        # No job is queued for a device that is not there: it would only sit in
        # the queue. The client shows how to connect and keeps the curated set.
        return {"job_id": None, "job_model": None, "ai_status": state}
    job_id, model = enqueue_ai(user_id, kind, prompt, {"context": prompt, **(extra or {})})
    return {"job_id": job_id, "job_model": model,
            "ai_status": "queued" if job_id else "unavailable"}


def _followup_lines(answers: dict, followups) -> list[str]:
    """AI follow-up questions the creator answered, as `prompt: answers`."""
    lines = []
    for question in followups if isinstance(followups, list) else []:
        if not isinstance(question, dict):
            continue
        values = _answer(answers, str(question.get("id") or ""))
        if not values:
            continue
        options = {str(o.get("id")): str(o.get("label") or "")
                   for o in question.get("options") or [] if isinstance(o, dict)}
        labels = [options.get(v) or v for v in values if v != "not_sure"]
        prompt = str(question.get("prompt") or "").strip()[:240]
        if prompt and labels:
            lines.append(f"{prompt} -> " + "; ".join(x[:200] for x in labels[:6]))
    return lines[:4]


def _public_lines(public) -> list[str]:
    """Public facts of an attached channel, labelled as observed, never inferred."""
    if not isinstance(public, dict):
        return []
    facts = []
    for key, label in (("display_name", "name"), ("handle", "handle"),
                       ("description", "description"),
                       ("subscriber_count", "subscribers"), ("video_count", "videos"),
                       ("country", "country"), ("default_language", "language")):
        value = public.get(key)
        if value not in (None, "", [], {}):
            facts.append(f"{label}: {str(value)[:300]}")
    return ["Existing public channel (observed facts): " + " | ".join(facts)] if facts else []


def _context_text(category: str, niches, answers: dict | None, context=None,
                  followups=None, channel_public=None) -> str:
    """Everything the creator has actually told us so far, and nothing else."""
    answers = answers or {}
    lines = ["What the creator selected so far:", f"Category: {_category_label(category)}"]
    labels = _niche_labels(category, niches)
    if labels:
        lines.append("Selected niches: " + "; ".join(labels))
    for question in all_questions(category, niches, answers):
        qid = question["id"]
        values, _ = _resolve_answer(category, niches, answers, qid)
        values = [v for v in values if v != "not_sure"]
        if values:
            lines.append(f"{qid.replace('_', ' ')}: " + "; ".join(values))
    lines += _followup_lines(answers, followups)
    lines += _public_lines(channel_public)
    if context:
        text = context if isinstance(context, str) else json.dumps(context, ensure_ascii=False)
        lines.append("Creator's own note: " + text[:600])
    return "\n".join(lines)


def _worker_online(cur, user_id: str) -> bool:
    cur.execute(
        "SELECT 1 FROM worker_devices WHERE user_id = %s AND status = 'paired' "
        f"AND last_seen_at > now() - interval '{ONLINE_SECONDS} seconds' LIMIT 1",
        (user_id,),
    )
    return cur.fetchone() is not None


def _status(status: str, *, result=None, error=None, model=None, stage=None) -> dict:
    return {"status": status, "result": result, "error": error,
            "model": model, "stage": stage}


def job_status(user_id: str, job_id: str) -> dict:
    """Owner-scoped status of one onboarding inference job."""
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT state, result, error, payload, stage FROM jobs "
                    "WHERE id = %s AND user_id = %s",
                    (job_id, user_id),
                )
                row = cur.fetchone()
                online = _worker_online(cur, user_id) if row and row[0] == "queued" else True
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 - a malformed id is simply not found
        raise HTTPException(404, "job not found")
    payload = (row[3] if row else None) or {}
    if isinstance(payload, str):
        payload = json.loads(payload)
    kind = payload.get("kind")
    if row is None or kind not in JOB_KINDS:
        raise HTTPException(404, "job not found")
    state, result, error = row[0], row[1], row[2]
    stage = row[4] if len(row) > 4 else None
    requested = payload.get("model")
    if state in ("queued", "running") and _expired(payload.get("deadline_epoch")):
        return _status(
            "failed", model=requested,
            error=f"the model did not answer within {AI_DEADLINE_SECONDS} seconds; "
                  "the curated answer stands")
    if state == "queued":
        return _status("queued" if online else "waiting_for_worker",
                       model=requested, stage=stage)
    if state == "running":
        return _status("running", model=requested, stage=stage)
    if state != "done":
        return _status("failed", error=(error or "the inference job failed")[:300],
                       model=requested)
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError:
            result = {"output": result}
    result = result if isinstance(result, dict) else {}
    # The model that actually ran is whatever the worker reported; the
    # requested one is only a fallback for an older client.
    model = result.get("model_used") or result.get("model") or requested
    try:
        output = result.get("output")
        parsed = (output if isinstance(output, dict)
                  else parse_model_output(output or "", _LIST_KEY.get(kind)))
        shaped = shape_result(kind, parsed, model, payload.get("horizon"),
                              payload.get("context") or payload.get("prompt") or "",
                              payload.get("base"))
    except Exception as exc:  # noqa: BLE001 - invalid output is a failure, not a result
        return _status(
            "failed", model=model,
            error=f"the model returned an unusable result ({type(exc).__name__}: "
                  f"{str(exc)[:120]})")
    return _status("done", result=shaped, model=model)


# --- server-side draft -----------------------------------------------------

DRAFT_MAX_BYTES = 200_000


def get_draft(user_id: str) -> dict:
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT state, updated_at FROM onboarding_drafts WHERE user_id = %s",
                    (user_id,),
                )
                row = cur.fetchone()
    except Exception:  # noqa: BLE001 - before 0061 is applied there is no draft
        return {"state": None, "updated_at": None, "persisted": False}
    if not row:
        return {"state": None, "updated_at": None, "persisted": True}
    state = json.loads(row[0]) if isinstance(row[0], str) else row[0]
    return {"state": state, "persisted": True,
            "updated_at": row[1].isoformat() if hasattr(row[1], "isoformat") else row[1]}


def save_draft(user_id: str, state: dict) -> dict:
    body = json.dumps(state, ensure_ascii=False)
    if len(body.encode()) > DRAFT_MAX_BYTES:
        raise HTTPException(413, "the onboarding draft is too large")
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO onboarding_drafts (user_id, state, updated_at) "
                    "VALUES (%s, %s, now()) ON CONFLICT (user_id) DO UPDATE "
                    "SET state = EXCLUDED.state, updated_at = now() RETURNING updated_at",
                    (user_id, body),
                )
                row = cur.fetchone()
    except Exception:  # noqa: BLE001 - sessionStorage remains the fast path
        return {"ok": False, "persisted": False, "updated_at": None}
    stamp = row[0] if row else None
    return {"ok": True, "persisted": True,
            "updated_at": stamp.isoformat() if hasattr(stamp, "isoformat") else stamp}


def clear_draft(user_id: str) -> bool:
    """Drop the creator's onboarding draft. Call when the channel is finished."""
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM onboarding_drafts WHERE user_id = %s", (user_id,))
    except Exception:  # noqa: BLE001
        return False
    return True


# --- routes ----------------------------------------------------------------

def _require_category(payload: dict) -> str:
    categories = _categories(payload)
    if not categories:
        raise HTTPException(422, "category is required")
    return categories[0]


def _categories(payload: dict) -> list[str]:
    """Primary category plus optional multi-select list (order preserved, unique)."""
    raw = payload.get("categories")
    items: list[str] = []
    if isinstance(raw, list):
        items.extend(str(x).strip() for x in raw if str(x or "").strip())
    primary = str(payload.get("category") or "").strip()
    if primary:
        items.insert(0, primary)
    out: list[str] = []
    seen = set()
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _answers(payload: dict) -> dict:
    return payload.get("answers") if isinstance(payload.get("answers"), dict) else {}


@router.get("/onboarding/categories")
def categories(request: Request):
    current_user(request)
    return {
        "note": CURATED_NOTE,
        "categories": [
            {"id": c["id"], "label": c["label"],
             "niches": [{"id": n["id"], "label": n["label"]} for n in c["niches"]]}
            for c in CATALOGUE
        ],
    }


@router.post("/onboarding/niches")
def niches(request: Request, payload: dict):
    user = current_user(request)
    categories = _categories(payload)
    if not categories:
        raise HTTPException(422, "category is required")
    category = categories[0]
    horizon = payload.get("horizon") if payload.get("horizon") in HORIZONS else "now"
    selected = payload.get("selected")
    curated = curated_niches_multi(categories, horizon, selected)
    labels = ", ".join(_category_label(c) or c for c in categories)
    horizon_note = {
        "now": "Horizon: now. You have no evidence of current demand, so use "
               "EVERGREEN_OPPORTUNITY or EMERGING_OPPORTUNITY only.",
        "2027": "Horizon: 2027. These are projections: prefer EMERGING_OPPORTUNITY.",
        "2030": "Horizon: 2030. These are hypotheses: prefer LONG_TERM_HYPOTHESIS.",
    }[horizon]
    task = (
        f"{horizon_note}\n"
        f"Selected broad categories: {labels}.\n"
        "Already offered (do not repeat): " + "; ".join(n["label"] for n in curated)
        + "\nSuggest 6 to 8 more specific niches inside these categories that fit what "
          "the creator selected and answered. For each give `label`, a one-sentence "
          "`why` phrased as a consideration for this creator (never as demand), and "
          "`opportunity_type`."
    )
    context = _context_text(category, selected, _answers(payload), payload.get("context"),
                            payload.get("followups"), payload.get("channel_public"))
    if len(categories) > 1:
        context = f"Additional categories: {labels}.\n{context}"
    ai = _ai(user["id"], "onboarding_niches",
             build_prompt("onboarding_niches", context, task), {"horizon": horizon})
    return {"source": "curated", "model": None, **ai,
            "note": CURATED_NOTE, "niches": curated, "categories": categories}


def _stored_profile(user_id: str) -> dict:
    try:
        from . import creators

        return creators.get_profile(user_id) or {}
    except Exception:  # noqa: BLE001 - no profile simply means nothing is known
        return {}


def _stored_persona(user_id: str, channel_id) -> dict:
    """The saved persona of a channel this user owns; {} otherwise."""
    if not channel_id:
        return {}
    try:
        with db.session() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT c.persona FROM creator_channels c JOIN creator_profiles p "
                    "ON p.id = c.profile_id WHERE p.user_id = %s AND c.id = %s",
                    (user_id, str(channel_id)),
                )
                row = cur.fetchone()
    except Exception:  # noqa: BLE001 - malformed id or missing row: nothing known
        return {}
    persona = row[0] if row else None
    if isinstance(persona, str):
        persona = json.loads(persona)
    return persona if isinstance(persona, dict) else {}


def known_for(user_id: str, payload: dict) -> dict:
    return known_answers(_stored_profile(user_id),
                         _stored_persona(user_id, payload.get("channel_id")),
                         payload.get("channel_public"))


def questions_task(known, unknown: list[str], curated_ids: list[str]) -> str:
    """The follow-up task: build on the answers, never re-ask what is known."""
    known_text = ", ".join(DIMENSION_LABELS.get(q, q) for q in known) or "nothing yet"
    open_text = ", ".join(DIMENSION_LABELS.get(q, q) for q in unknown) or "nothing"
    covered = ", ".join(DIMENSION_LABELS.get(q, q) for q in curated_ids)
    return (
        f"Already known about this creator (never ask again): {known_text}.\n"
        f"Still unknown: {open_text}.\n"
        f"Curated questions already cover: {covered}. Do not repeat those.\n"
        "Write 1 or 2 follow-up questions that build directly on the creator's "
        "latest answers above and would change which channel direction suits "
        "them (for example a sub-topic to specialise in, the depth of each video, "
        "access to material or people, or a stance they want to take). Refer to "
        "their own answers in the wording. Each question needs 3 to 5 short "
        "selectable `options` and `multi` (true when several can apply). Never "
        "ask for personal data."
    )


@router.post("/onboarding/questions")
def questions(request: Request, payload: dict):
    user = current_user(request)
    category = _require_category(payload)
    answers = _answers(payload)
    skipped = payload.get("skipped") if isinstance(payload.get("skipped"), list) else []
    known = known_for(user["id"], payload)
    out = next_questions(category, payload.get("niches"), answers, known, skipped)
    # The curated questions answer instantly. The client asks for the optional
    # AI follow-ups (`ai: true`) at most once per round: one model call, a hard
    # deadline, and the curated round already on screen if it fails.
    if payload.get("ai"):
        effective = effective_answers(answers, known)
        context = _context_text(category, payload.get("niches"), effective,
                                payload.get("context"), payload.get("followups"),
                                payload.get("channel_public"))
        curated_ids = [q["id"] for q in all_questions(category, payload.get("niches"), effective)]
        settled = list(dict.fromkeys([*known, *answers]))
        task = questions_task(settled, out["unknown"], curated_ids)
        out.update(_ai(user["id"], "onboarding_questions",
                       build_prompt("onboarding_questions", context, task)))
        out["ai_deadline_seconds"] = AI_DEADLINE_SECONDS
    return out


@router.post("/onboarding/scenarios")
def scenarios(request: Request, payload: dict):
    user = current_user(request)
    category = _require_category(payload)
    answers = _answers(payload)
    chosen = payload.get("niches")
    if not _niche_labels(category, chosen):
        raise HTTPException(422, "at least one niche is required")
    answers = effective_answers(answers, known_for(user["id"], payload))
    exclude = [str(x)[:200] for x in (payload.get("exclude") or [])][:40]
    count = payload.get("count")
    try:
        count = max(3, min(4, int(count))) if count is not None else 4
    except (TypeError, ValueError):
        count = 4
    curated = curated_scenarios(category, chosen, answers, exclude, count)
    task = (
        (("Do not repeat these concepts: " + "; ".join(exclude) + "\n") if exclude else "")
        + f"Propose {count} meaningfully different channel scenarios built only on "
          "these selections and answers. Each needs every key: concept, audience "
          "(described by what they need, never by age, gender or income), "
          "positioning, primary_niche (one of the selected niches), "
          "supporting_niches, pillars, formats (respect the formats the creator "
          "chose), differentiation, example_videos (working titles), effort "
          "(respect the weekly time the creator chose; if none was given say "
          "'not stated'), production_requirements, advantages and limitations. "
          "Be honest about limitations."
    )
    context = _context_text(category, chosen, answers, payload.get("context"),
                            payload.get("followups"), payload.get("channel_public"))
    ai = _ai(user["id"], "onboarding_scenarios",
             build_prompt("onboarding_scenarios", context, task))
    return {"source": "curated", "model": None, **ai,
            "note": CURATED_NOTE, "scenarios": curated}


@router.post("/onboarding/persona")
def persona(request: Request, payload: dict):
    user = current_user(request)
    category = _require_category(payload)
    answers = effective_answers(_answers(payload), known_for(user["id"], payload))
    base = build_persona(category, payload.get("niches"), answers,
                         payload.get("scenarios"), payload.get("channel_public"))
    public = payload.get("channel_public") if isinstance(payload.get("channel_public"), dict) else {}
    from .channel_profile import stamp_proposal
    base = stamp_proposal(base, payload.get("channel_name") or public.get("display_name"))
    empty = [f for f in AI_PERSONA_FIELDS if base["persona"][f]["value"] is None]
    scenario = next((s for s in (payload.get("scenarios") or []) if isinstance(s, dict)), {})
    context = _context_text(category, payload.get("niches"), answers,
                            payload.get("context"), payload.get("followups"),
                            payload.get("channel_public"))
    if scenario.get("concept"):
        context += f"\nChosen direction: {str(scenario['concept'])[:200]}"
        if scenario.get("positioning"):
            context += f" - {str(scenario['positioning'])[:240]}"
    task = (
        "Suggest values ONLY for these still-empty persona fields: "
        + (", ".join(empty) or "none") + ". Omit a key rather than guess. "
        "`audience` is described by what viewers need, never by age, gender or "
        "income. Do not describe the creator's experience, equipment, language or "
        "region: those are theirs to state. Also suggest up to 5 research "
        "`interests` (a topic `label` and one open `question`) that fit the chosen "
        "direction."
    )
    ai = _ai(user["id"], "onboarding_persona",
             build_prompt("onboarding_persona", context, task), {"base": base})
    return {**base, "source": "curated", "model": None, **ai}


@router.get("/onboarding/jobs/{job_id}")
def job(job_id: str, request: Request):
    user = current_user(request)
    return job_status(user["id"], job_id)


@router.get("/onboarding/draft")
def draft_get(request: Request):
    user = current_user(request)
    return get_draft(user["id"])


@router.put("/onboarding/draft")
def draft_put(request: Request, payload: dict):
    user = current_user(request)
    state = payload.get("state") if isinstance(payload, dict) else None
    if not isinstance(state, dict):
        raise HTTPException(422, "state must be an object")
    return save_draft(user["id"], state)


@router.delete("/onboarding/draft")
def draft_delete(request: Request):
    user = current_user(request)
    return {"ok": clear_draft(user["id"])}
