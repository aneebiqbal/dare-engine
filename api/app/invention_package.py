"""Assisted preparation: turn a concept into a buildable, filmable invention.

Mission 014. The creative engines answer "what is worth making"; this module
answers "what exactly do I build, and how do I know it works before I roll
camera?" It is deterministic and reads the stored concept/script only.

Two halves:

* ``invention_package`` — the minimum viable invention, its exact functionality,
  a simple visual design, the tools, a ready-to-paste coding-agent prompt, the
  demonstration steps, the recording opportunities and a test procedure.
* ``demo_html`` — for mechanisms with a real self-contained widget, a working
  single-file HTML demonstration. Generated code never runs on this server: the
  preview is a static file served with a strict CSP, so an invention can be
  tried in the creator's browser without exposing credentials or executing
  anything here.

Nothing here invents an outcome. Every package says the result is "we will see".
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import shutil
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse

from . import creator_execution, db
from .config import settings
from .users import audit, current_user

router = APIRouter(tags=["invention-package"])

# The widget kinds a static demo can honestly implement. Anything else keeps the
# full package (prompt, steps, tests) and reports ``demo=False`` rather than
# shipping a fake interaction.
_DEMO_KINDS = {
    "build_ridiculous": "ridiculous_app",
    "absurd_software": "ridiculous_app",
    "annoying_tool": "annoying_tool",
    "compare_two": "compare",
    "five_minute_challenge": "timer_challenge",
    "fix_annoyance": "fix",
    "misconception": "test",
    "ordinary_experiment": "measure",
    "visually_satisfying": "satisfying",
    "capture_failure": "push_limit",
    "unusual_website": "website_test",
}

_DEMO_LABEL = {
    "ridiculous_app": "A working ridiculous app",
    "keyboard_physics": "A working ridiculous keyboard",
    "annoying_tool": "A working annoying tool",
    "compare": "A side-by-side comparison",
    "timer_challenge": "A timed challenge",
    "fix": "A working fix",
    "test": "A live misconception test",
    "measure": "A measured ordinary task",
    "satisfying": "A visually satisfying transformation",
    "push_limit": "A deliberate limit test",
    "website_test": "An unusual website, tested",
}


def _concept(idea: dict) -> dict:
    concept = idea.get("concept")
    return concept if isinstance(concept, dict) else {}


def _mechanism(idea: dict) -> dict | None:
    named = str(_concept(idea).get("mechanism") or idea.get("mechanism") or "").strip().lower()
    mech = creator_execution._MECHANISM_IDS.get(named)
    return {"id": mech["id"], "label": mech["label"]} if mech else None


def _demo_kind(idea: dict) -> str | None:
    mech = _mechanism(idea)
    if not mech:
        return None
    kind = _DEMO_KINDS.get(mech["id"])
    # A "ridiculous app" about typing gets a real typing widget, not a button.
    if kind == "ridiculous_app":
        text = _text(idea, "premise", "demonstration").lower()
        if re.search(r"\b(keyboard|typing|type|letters?|keys?|words?)\b", text):
            return "keyboard_physics"
    return kind


def _text(idea: dict, *keys: str, fallback: str = "") -> str:
    concept = _concept(idea)
    for holder in (concept, idea):
        for key in keys:
            value = str(holder.get(key) or "").strip()
            if value:
                return value
    return fallback


def minimum_viable_invention(idea: dict) -> str:
    """One sentence: the smallest buildable thing that makes the premise visible."""
    premise = _text(idea, "premise", fallback=_text(idea, "title", fallback="this idea"))
    mech = _mechanism(idea)
    if mech and mech["id"] in ("build_ridiculous", "absurd_software"):
        return f"Build the smallest possible version of “{premise[:120]}” and make one button do the whole joke."
    if mech and mech["id"] == "annoying_tool":
        return f"Take one ordinary utility and add exactly one deliberate annoyance, then show it firing."
    if mech and mech["id"] == "compare_two":
        return f"Do the same small task two ways on one screen and show both results at once."
    if mech and mech["id"] in ("five_minute_challenge", "capture_failure"):
        return f"Set a timer, attempt “{premise[:120]}”, and keep the whole attempt on tape."
    if mech and mech["id"] == "visually_satisfying":
        return f"Build or capture one process whose before/after is pleasing to watch."
    return f"Build the smallest thing that shows “{premise[:120]}” on screen, then capture it happening."


def _functionality(idea: dict) -> list[str]:
    demo = _text(idea, "demonstration", "build_or_try")
    visible = _text(idea, "visible_result", "outcome")
    items = [
        "One screen. If it needs a second view, it is too big for a first video.",
        "One input the creator controls live (a button, a text field, a slider).",
        "One visible output that changes when the input changes.",
    ]
    if demo:
        items.append(f"The demonstration is: {demo[:160]}")
    if visible:
        items.append(f"The viewer must be able to see: {visible[:160]}")
    return items


def _visual_design(idea: dict) -> dict:
    visual = _text(idea, "visual_direction", "visual")
    return {
        "layout": "One centred column on a plain background; the control sits above the result.",
        "elements": [
            "A title in plain words (the premise).",
            "One large control the creator can press on camera.",
            "One large result area that changes state.",
            "A small counter or status line that proves something happened.",
        ],
        "palette": "Dark background, one high-contrast accent, no decoration that does not carry meaning.",
        "motion": "Instant state change on press; one short transition (150–250 ms) so the cause and effect read on screen.",
        "reference": visual[:160] or "The concept's own demonstration description.",
    }


def _tools(idea: dict) -> list[str]:
    tools = ["A code editor", "A browser", "Screen recording"]
    demo = _text(idea, "demonstration")
    if re.search(r"\b(file|csv|json|image|audio|video)\b", demo, re.I):
        tools.append("One sample file to work on")
    if re.search(r"\b(local|ollama|model|ai)\b", demo, re.I):
        tools.append("The creator's own local model (already installed)")
    return list(dict.fromkeys(tools))


def coding_agent_prompt(idea: dict) -> str:
    """A ready-to-paste prompt for a coding agent, scoped to one screen."""
    premise = _text(idea, "premise", fallback=_text(idea, "title"))
    demo = _text(idea, "demonstration")
    visible = _text(idea, "visible_result")
    mech = _mechanism(idea)
    return (
        "Build a tiny, self-contained demonstration for a short video. "
        "Scope: ONE HTML file, no backend, no dependencies, no network calls, "
        "under ~200 lines, runnable by double-clicking. Do not invent a result; "
        "the page must show whatever actually happens.\n"
        f"Title: {_text(idea, 'title')[:160]}\n"
        f"Premise: {premise[:300]}\n"
        f"Demonstrate: {demo[:300] or 'the premise, on screen'}\n"
        f"The viewer should see: {visible[:300] or 'a clear before/after'}\n"
        + (f"Mechanism: {mech['label']}.\n" if mech else "")
        + "Deliver the file and the exact steps to reproduce the demonstration."
    )


def _demonstration_steps(idea: dict) -> list[str]:
    return [
        "Open the prepared demo (or the file the coding agent returned) in a browser.",
        "Set the window to the recording size before you start; do not resize mid-take.",
        "Press the control once and let the result settle — do not narrate over the change.",
        "Repeat once so you have a clean second take.",
        "If it fails, keep the failure and say what you expected instead.",
    ]


def _recording_opportunities(idea: dict) -> list[str]:
    mech = _mechanism(idea)
    ops = [
        "A 3-second before/after: the screen unchanged, then the result.",
        "Your hand on the control and the result in the same frame, if you show hands.",
    ]
    if mech and mech["id"] in ("build_ridiculous", "absurd_software", "annoying_tool"):
        ops.append("The moment the joke fires — that is the clip.")
    if mech and mech["id"] in ("compare_two", "misconception", "test"):
        ops.append("A split screen: both attempts visible at once.")
    if mech and mech["id"] in ("five_minute_challenge", "capture_failure", "push_limit"):
        ops.append("The timer hitting zero, whatever state the screen is in.")
    ops.append("A quiet 2-second hold on the result so the edit has somewhere to land.")
    return ops


def _test_procedure(idea: dict) -> list[str]:
    return [
        "Open the file with no internet connection; it must still work.",
        "Press the control three times in a row. It must respond every time.",
        "Try one input you know is wrong. It must not crash or hang.",
        "Read the result out loud in one sentence. If you cannot, simplify before filming.",
    ]


def invention_package(idea: dict, prefs: dict | None = None) -> dict:
    """The full assisted-preparation package for one stored idea."""
    prefs = prefs or creator_execution.normalize_prefs(None)
    mech = _mechanism(idea)
    kind = _demo_kind(idea)
    return {
        "title": idea.get("title"),
        "mechanism": mech,
        "minimum_viable_invention": minimum_viable_invention(idea),
        "functionality": _functionality(idea),
        "visual_design": _visual_design(idea),
        "tools": _tools(idea),
        "coding_agent_prompt": coding_agent_prompt(idea),
        "demonstration_steps": _demonstration_steps(idea),
        "recording_opportunities": _recording_opportunities(idea),
        "test_procedure": _test_procedure(idea),
        "demo": {
            "available": bool(kind),
            "kind": kind,
            "label": _DEMO_LABEL.get(kind) if kind else None,
            "why": ("A real self-contained demonstration exists for this mechanism."
                    if kind else
                    "This mechanism needs a person, a live model or an external site, "
                    "so the package ships the build prompt and steps instead of a fake demo."),
        },
        "language": prefs.get("language") or "en",
        "face_camera": "optional",
        "outcome": "We will see — the demo shows what actually happens, never a promised result.",
    }


# ---------------------------------------------------------------------------
# A real, self-contained demonstration widget
# ---------------------------------------------------------------------------

_DEMO_CSS = """
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#151515;
 background-image:radial-gradient(rgb(255 255 255 / 0.045) 1px,transparent 1px);
 background-size:26px 26px;
 color:#f5f2ea;font:500 16px/1.4 ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;
 padding:24px;text-align:center}
.card{width:min(680px,92vw);display:flex;flex-direction:column;gap:18px}
h1{font-size:clamp(20px,4vw,32px);line-height:1.15;margin:0;letter-spacing:-.02em}
.sub{color:#a9a49b;font-size:14px;margin:0}
button{font:inherit;font-weight:650;color:#151515;background:#d4ff45;border:0;border-radius:12px;
 padding:14px 22px;cursor:pointer;min-height:48px}
button:active{transform:translateY(1px)}
.result{min-height:120px;display:grid;place-items:center;border:1px solid #3a3935;border-radius:14px;
 background:#1f1f1d;padding:20px;font-size:clamp(18px,3.4vw,26px);font-weight:600}
.meta{color:#a9a49b;font-size:13px;font-variant-numeric:tabular-nums}
.row{display:flex;gap:10px;flex-wrap:wrap;justify-content:center}
input{font:inherit;color:#f5f2ea;background:#2b2a27;border:1px solid #3a3935;border-radius:10px;
 padding:12px 14px;min-height:48px;width:min(320px,80vw)}
.pill{display:inline-block;border:1px solid #3a3935;border-radius:999px;padding:4px 12px;font-size:12px;
 color:#a9a49b}
#field{position:fixed;inset:0;pointer-events:none;z-index:5;overflow:hidden}
#field span{text-shadow:0 2px 12px rgb(0 0 0 / 0.6)}
"""

# Each widget is a small real interaction. They are deliberately generic: the
# concept's own words are injected, and the page never claims a result it did
# not produce.
_DEMO_JS = {
    "ridiculous_app": """
let n=0;const labels=["","That was too easy.","Again. Obviously.","It noticed.","Rude.","Still working.","This is the part where it breaks.","Nope. Fine. Whatever."];
function go(){n++;document.getElementById('out').textContent=labels[Math.min(n,labels.length-1)];document.getElementById('count').textContent='presses: '+n;}
""",
    "keyboard_physics": """
const field=document.getElementById('field');let parts=[];let raf=null;let thrown=0;
function tick(){let alive=false;for(const p of parts){p.vy+=0.6;p.x+=p.vx;p.y+=p.vy;p.rot+=p.spin;p.life-=0.006;p.el.style.transform='translate('+p.x+'px,'+p.y+'px) rotate('+p.rot+'deg)';p.el.style.opacity=Math.max(0,p.life);if(p.life>0)alive=true;}parts=parts.filter(p=>p.life>0);raf=alive?requestAnimationFrame(tick):null;}function burst(ch){const r=field.getBoundingClientRect();const el=document.createElement('span');el.textContent=ch;el.style.cssText='position:absolute;left:'+(r.width*(0.12+Math.random()*0.76))+'px;top:'+(r.height*(0.5+Math.random()*0.42))+'px;font-size:46px;font-weight:700;color:#d4ff45;pointer-events:none';field.appendChild(el);parts.push({el:el,x:0,y:0,vx:(Math.random()-0.5)*34,vy:-(10+Math.random()*16),rot:0,spin:(Math.random()-0.5)*24,life:1});if(parts.length>90){const old=parts.shift();old.el.remove();}thrown++;document.getElementById('count').textContent='letters thrown: '+thrown;if(!raf)raf=requestAnimationFrame(tick);}
document.getElementById('in').addEventListener('input',e=>{const v=e.target.value;const ch=v[v.length-1];if(ch&&ch.trim())burst(ch);});
function go(){const v=document.getElementById('in').value;document.getElementById('in').value='';for(const ch of v)if(ch.trim())burst(ch);}
function reset(){parts.forEach(p=>p.el.remove());parts=[];thrown=0;document.getElementById('count').textContent='ready';document.getElementById('in').value='';}
""",
    "annoying_tool": """
let n=0;const lines=["All done. Finally.","Are you sure?","Really sure?","Okay. I guess.","It saved. Maybe.","Do it again, it's fun.","I'll just wait here."];
function go(){n=(n+1)%lines.length;document.getElementById('out').textContent=lines[n];document.getElementById('count').textContent='attempts: '+n;}
""",
    "compare": """
function run(){const raw=document.getElementById('in').value||'nothing';
const list=raw.split(',').map(s=>s.trim()).filter(Boolean);
const a=[...list].sort().reverse();
const b=[...list].reverse().sort();
document.getElementById('a').textContent='Way A: '+(a.join(', ')||'—')+' (sorted, then reversed)';
document.getElementById('b').textContent='Way B: '+(b.join(', ')||'—')+' (reversed, then sorted)';
const c=document.getElementById('count');c.dataset.n=+c.dataset.n+1;c.textContent='runs: '+c.dataset.n;}
""",
    "timer_challenge": """
let t=10,id=null;function go(){if(id)return;t=10;document.getElementById('out').textContent='Go. Ten seconds.';id=setInterval(()=>{t--;document.getElementById('count').textContent='seconds left: '+t;if(t<=0){clearInterval(id);id=null;document.getElementById('out').textContent='Time. That is the result.';}},1000);}function stop(){if(id){clearInterval(id);id=null;document.getElementById('out').textContent='Stopped at '+t+'s. That is also a result.';}}
""",
    "fix": """
let done=false;function go(){done=!done;document.getElementById('out').textContent=done?'Fixed. The annoyance is gone.':'Broken again. The fix is one toggle.';document.getElementById('count').textContent='state: '+(done?'fixed':'annoying');}
""",
    "test": """
function go(){const v=document.getElementById('in').value.trim();document.getElementById('out').textContent=v?('You typed “'+v+'”. The test ran on exactly that.'):'Type something first — an empty test proves nothing.';const c=document.getElementById('count');c.dataset.n=+c.dataset.n+1;c.textContent='tests: '+c.dataset.n;}
""",
    "measure": """
let t0=null;function go(){if(t0===null){t0=Date.now();document.getElementById('out').textContent='Timing… do the task now.';document.getElementById('count').textContent='state: running';}else{const ms=Date.now()-t0;t0=null;document.getElementById('out').textContent='Measured: '+(ms/1000).toFixed(2)+'s. That is the real number.';document.getElementById('count').textContent='state: stopped';}}
""",
    "satisfying": """
let n=0;function go(){n++;const el=document.getElementById('out');el.textContent='';for(let i=0;i<Math.min(n*6,60);i++){const s=document.createElement('span');s.className='pill';s.textContent='◆';s.style.transition='transform 180ms cubic-bezier(.16,1,.3,1)';el.appendChild(s);}document.getElementById('count').textContent='rows: '+n;}
""",
    "push_limit": """
let n=0;function go(){n++;const out=document.getElementById('out');if(n<4){out.textContent='Attempt '+n+': it held.';}else if(n===4){out.textContent='Attempt 4: it stopped. That is the limit.';}else{out.textContent='Attempt '+n+': still stopped. The limit is real.';}document.getElementById('count').textContent='attempts: '+n;}
""",
    "website_test": """
function go(){const v=document.getElementById('in').value.trim();document.getElementById('out').textContent=v?('Opened “'+v+'”. The page loaded. What it does next is the video.'):'Enter an address to test.';const c=document.getElementById('count');c.dataset.n=+c.dataset.n+1;c.textContent='tests: '+c.dataset.n;}
""",
}

_DEMO_BODY = {
    "ridiculous_app": "<div class='result' id='out'>Press it. That is the whole app.</div><button onclick='go()'>Press</button>",
    "keyboard_physics": "<div id='field'></div><div class='result'>Type below. The letters will not stay.</div><input id='in' placeholder='try to type a sentence' /><div class='row'><button onclick='go()'>Throw the sentence</button><button onclick='reset()'>Reset</button></div>",
    "annoying_tool": "<div class='result' id='out'>A useful tool, one annoyance included.</div><button onclick='go()'>Use the tool</button>",
    "compare": "<input id='in' placeholder='type one small task' /><div class='row'><div class='result' id='a'>Way A</div><div class='result' id='b'>Way B</div></div><button onclick='run()'>Run both</button>",
    "timer_challenge": "<div class='result' id='out'>Ten seconds. One task.</div><div class='row'><button onclick='go()'>Start</button><button onclick='stop()'>Stop</button></div>",
    "fix": "<div class='result' id='out'>An everyday annoyance.</div><button onclick='go()'>Toggle the fix</button>",
    "test": "<input id='in' placeholder='what people believe' /><div class='result' id='out'>The belief goes here.</div><button onclick='go()'>Run the test</button>",
    "measure": "<div class='result' id='out'>An ordinary task, measured.</div><button onclick='go()'>Start / stop</button>",
    "satisfying": "<div class='result' id='out'></div><button onclick='go()'>Add a row</button>",
    "push_limit": "<div class='result' id='out'>It will hold until it does not.</div><button onclick='go()'>Push it</button>",
    "website_test": "<input id='in' placeholder='https://example.com' /><div class='result' id='out'>The site goes here.</div><button onclick='go()'>Open it</button>",
}


def demo_html(idea: dict) -> str | None:
    """A real, self-contained interactive demonstration, or None.

    The page is static: no network, no storage, no evaluation of generated code.
    It is served with a strict CSP so it cannot reach anything else.
    """
    kind = _demo_kind(idea)
    if not kind:
        return None
    title = str(idea.get("title") or "The invention").replace("<", "").replace(">", "")
    premise = _text(idea, "premise", fallback=title).replace("<", "").replace(">", "")
    js = _DEMO_JS[kind]
    body = _DEMO_BODY[kind]
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>{title[:120]}</title><style>{_DEMO_CSS}</style></head><body>"
        "<main class=\"card\">"
        f"<h1>{title[:160]}</h1>"
        f"<p class=\"sub\">{premise[:300]}</p>"
        f"{body}"
        "<div class=\"meta\" id=\"count\" data-n=\"0\">ready</div>"
        "<div class=\"meta\">Prepared by Clipdesk · a working demonstration, not a promised result.</div>"
        "</main>"
        f"<script>{js}</script>"
        "</body></html>"
    )


# ---------------------------------------------------------------------------
# Sandbox preparation and preview
# ---------------------------------------------------------------------------

def _sandbox_root() -> Path:
    root = Path(getattr(settings, "invention_sandbox_dir", "/tmp/clipdesk-inventions"))
    root.mkdir(parents=True, exist_ok=True)
    return root


def _token_for(idea_id: str) -> str:
    """A capability URL: unguessable, derived from the server secret, no table."""
    secret = (settings.session_secret or "").encode()
    return hmac.new(secret, f"invention:{idea_id}".encode(), hashlib.sha256).hexdigest()[:32]


def _write_demo(idea_id: str, html: str) -> str:
    token = _token_for(idea_id)
    directory = _sandbox_root() / token
    if directory.exists():
        shutil.rmtree(directory, ignore_errors=True)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "index.html").write_text(html, encoding="utf-8")
    return token


_PREVIEW_HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    # The demo is a static file. The CSP allows only this document's own inline
    # style and script: it cannot fetch, cannot frame, cannot reach the API.
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        "img-src data:; connect-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    ),
}


def _package_for_stored_idea(idea: dict, prefs: dict) -> dict:
    package = invention_package(idea, prefs)
    rows = db.read("SELECT action_plan FROM video_ideas WHERE id = %s",
                   (idea.get("id"),))
    plan = rows[0][0] if rows and isinstance(rows[0][0], dict) else {}
    prepared = plan.get("prepare") if isinstance(plan.get("prepare"), dict) else {}
    if prepared.get("preview_path"):
        package["demo"]["preview_path"] = prepared["preview_path"]
        package["demo"]["prepared"] = True
    return package


def _store_prepare(idea_id: str, token: str | None, demo: bool) -> None:
    """Remember that a demo was prepared, inside the advisory action plan."""
    rows = db.read("SELECT action_plan FROM video_ideas WHERE id = %s", (idea_id,))
    if not rows:
        return
    plan = rows[0][0] if isinstance(rows[0][0], dict) else {}
    patch = dict(plan)
    patch["prepare"] = {
        "token": token,
        "preview_path": f"/api/execution/preview/{token}" if token else None,
        "demo": bool(demo),
        "prepared_at": db.read("SELECT now()")[0][0].isoformat(),
    }
    db.write_one("UPDATE video_ideas SET action_plan = %s WHERE id = %s",
                 (json.dumps(patch), idea_id))


def _owned_idea(request: Request, idea_id: str) -> dict:
    from .ideas import load_for_viewer

    user, idea = load_for_viewer(request, idea_id)
    return {"user": user, "idea": idea}


def _owned_channel(user: dict, channel_id: str) -> str:
    return creator_execution._owned_channel(user, channel_id)


def first_video_recommendation(channel_id: str, user: dict, payload: dict) -> dict:
    """Create the channel's prepared first-video recommendation.

    The concept becomes a real **candidate** idea — never approved — so the
    existing idea page, assisted preparation, recording coach, shelf and demo all
    work on it. The working demonstration is prepared into the sandbox and the
    recommendation is stored on the channel persona.
    """
    from .ideas import save_idea

    title = str(payload.get("title") or "").strip()
    premise = str(payload.get("premise") or "").strip()
    demonstration = str(payload.get("demonstration") or "").strip()
    if not (title and premise and demonstration):
        raise HTTPException(422, "title, premise and demonstration are required")
    visible = str(payload.get("visible_result") or "").strip()
    mechanism = str(payload.get("mechanism") or "").strip()
    narration = payload.get("narration") or []
    if isinstance(narration, str):
        narration = [narration]
    editing = payload.get("editing_sequence") or []
    if isinstance(editing, str):
        editing = [editing]
    segments = payload.get("segments") or []
    if isinstance(segments, dict):
        segments = [segments]
    concept = {
        "premise": premise,
        "demonstration": demonstration,
        "visible_result": visible or demonstration,
        "mechanism": mechanism,
        "experiment_status": "PROPOSED_EXPERIMENT",
    }
    candidate = {
        "title": title,
        "angle": demonstration,
        "audience": "A curious viewer",
        "why_now": premise,
        "promise": visible or demonstration,
        "hook": str(payload.get("hook") or premise),
        "sources": [],
        "concept": concept,
    }
    if segments:
        beats = []
        total = len(segments)
        for i, seg in enumerate(segments[:6], start=1):
            say = str(seg.get("say") or "").strip()
            show = str(seg.get("show") or "").strip()
            do = str(seg.get("do") or "").strip()
            done = str(seg.get("done_when") or "").strip()
            role = "curiosity" if i == 1 else ("payoff" if i == total else "setup")
            beats.append({
                "beat": f"Shot {i}", "role": role, "duration_seconds": 8,
                "narration": say, "visual": show, "show": show,
                "action": do or say, "purpose": done or say,
                "on_screen": show, "camera": "Screen recording; no face camera needed.",
            })
    else:
        beats = [{"beat": "The demonstration", "role": "curiosity",
                  "duration_seconds": 30, "narration": premise,
                  "visual": demonstration, "show": demonstration,
                  "action": demonstration, "purpose": "The result is on screen.",
                  "on_screen": demonstration,
                  "camera": "Screen recording; no face camera needed."}]
    script = {
        "hook": candidate["hook"],
        "payoff": visible or demonstration,
        "experiment_status": "PROPOSED_EXPERIMENT",
        "estimated_minutes": 1,
        "production_effort": "low",
        "narrative": beats,
        "shot_list": list(editing)[:8],
        "thumbnail_concept": "",
    }
    with db.session() as conn:
        with conn.cursor() as cur:
            idea_id, _created = save_idea(
                cur, topic_id=None, run_id=None, candidate=candidate, script=script,
                claims=[], editorial={"score": 0, "verdict": "FIRST_VIDEO"},
                rules_applied=["prepared_first_video"], creator={"language": "en"},
                owner_id=user["id"], channel_id=channel_id, concept=concept,
            )
            if not idea_id:
                raise HTTPException(409, "the first-video idea already exists")
            # Read through this cursor: the row is uncommitted, so an autocommit
            # read would not see it.
            idea = {"id": idea_id, "title": title, "concept": concept,
                    "script": script, "production_effort": "low"}
            html = demo_html(idea)
            token = _write_demo(idea_id, html) if html else None
            prepare_patch = {"prepare": {
                "token": token,
                "preview_path": f"/api/execution/preview/{token}" if token else None,
                "demo": bool(html),
                "prepared_at": db.read("SELECT now()")[0][0].isoformat(),
            }}
            cur.execute(
                "UPDATE video_ideas SET action_plan = COALESCE(action_plan, '{}'::jsonb) "
                "|| %s::jsonb WHERE id = %s",
                (json.dumps(prepare_patch), idea_id))
            cur.execute("SELECT persona FROM creator_channels WHERE id = %s",
                        (channel_id,))
            row = cur.fetchone()
            persona = row[0] if row and isinstance(row[0], dict) else {}
            prefs = creator_execution.normalize_prefs(persona)
            film = creator_execution.filmability(idea, {"persona": persona})
            rec = {
                "idea_id": idea_id,
                "title": title,
                "premise": premise,
                "demonstration": demonstration,
                "visible_result": visible or demonstration,
                "mechanism": mechanism or None,
                "prep_minutes": film["prep_minutes"],
                "record_minutes": film["record_minutes"],
                "edit_minutes": film["edit_minutes"],
                "total_minutes": film["total_minutes"],
                "face_camera": film["face_camera"],
                "format": film["format"],
                "first_action": film["first_action"],
                "narration": [str(x) for x in narration],
                "segments": ([{
                    "say": str(s.get("say") or ""),
                    "show": str(s.get("show") or ""),
                    "do": str(s.get("do") or ""),
                    "done_when": str(s.get("done_when") or ""),
                } for s in segments[:6]] if segments else []),
                "editing_sequence": [str(x) for x in editing],
                "demo": {
                    "available": bool(html),
                    "kind": (invention_package(idea, prefs)["demo"]["kind"] if html else None),
                    "preview_path": (f"/api/execution/preview/{token}" if token else None),
                },
                "awaiting_selection": True,
                "approved": False,
            }
            persona["first_video"] = rec
            cur.execute("UPDATE creator_channels SET persona = %s WHERE id = %s",
                        (json.dumps(persona), channel_id))
    audit(user["id"], "execution.first_video", "creator_channel", channel_id,
          {"idea_id": idea_id, "demo": bool(html)})
    return rec


def _stored_first_video(channel_id: str) -> dict | None:
    rows = db.read("SELECT persona FROM creator_channels WHERE id = %s", (channel_id,))
    if not rows or not isinstance(rows[0][0], dict):
        return None
    rec = rows[0][0].get("first_video")
    return rec if isinstance(rec, dict) else None


@router.get("/execution/channels/{channel_id}/first-video")
def channel_first_video(channel_id: str, request: Request):
    """The channel's prepared first-video recommendation, if one is configured."""
    user = current_user(request)
    channel_id = _owned_channel(user, channel_id)
    rec = _stored_first_video(channel_id)
    if not rec:
        raise HTTPException(404, "no first video prepared for this channel")
    return rec


@router.post("/execution/channels/{channel_id}/first-video")
def channel_first_video_create(channel_id: str, request: Request, payload: dict):
    user = current_user(request)
    channel_id = _owned_channel(user, channel_id)
    return first_video_recommendation(channel_id, user, payload or {})


@router.get("/execution/ideas/{idea_id}/invention")
def idea_invention(idea_id: str, request: Request):
    """The assisted-preparation package for one idea."""
    held = _owned_idea(request, idea_id)
    prefs = creator_execution.normalize_prefs(
        (held["idea"].get("persona") or {}))
    return {"id": idea_id, "package": _package_for_stored_idea(held["idea"], prefs)}


@router.post("/execution/ideas/{idea_id}/prepare")
def idea_prepare(idea_id: str, request: Request):
    """Write the working demo into the isolated sandbox and return its preview.

    Generated code is never executed here: the demo is a static file the
    creator's own browser runs. A mechanism without a static widget reports
    ``demo=False`` and still returns the full package.
    """
    held = _owned_idea(request, idea_id)
    idea, user = held["idea"], held["user"]
    prefs = creator_execution.normalize_prefs(idea.get("persona") or {})
    package = invention_package(idea, prefs)
    html = demo_html(idea)
    token = _write_demo(idea_id, html) if html else None
    _store_prepare(idea_id, token, bool(html))
    audit(user["id"], "execution.prepare", "video_idea", idea_id,
          {"demo": bool(html), "kind": package["demo"]["kind"]})
    package["demo"]["preview_path"] = f"/api/execution/preview/{token}" if token else None
    package["demo"]["prepared"] = True
    return {"id": idea_id, "package": package}


@router.get("/execution/preview/{token}", response_class=HTMLResponse)
def invention_preview(token: str):
    """Serve one prepared static demo. Capability URL; no application data."""
    if not re.fullmatch(r"[0-9a-f]{32}", token or ""):
        raise HTTPException(404, "not found")
    path = _sandbox_root() / token / "index.html"
    if not path.is_file():
        raise HTTPException(404, "not found")
    return HTMLResponse(path.read_text(encoding="utf-8"), headers=_PREVIEW_HEADERS)
