"""Trending relevance on REAL titles.

The titles below are real YouTube uploads stored as evidence in the local
deployment on 2026-12-03 (evidence_items, provider youtube) under the topics a
creator had just added FROM the trending panel of a "video editing" channel:
"Edit Gta" and "Edit Love". Those two labels, plus "Kaise Banaye" and
"Ai Video Kaise", were the panel's real suggestions. The Hindi titles that
produced the last two were held only in the API's in-memory window and are not
stored anywhere, so ``HINDI_RECONSTRUCTED`` reproduces their shape (labelled
as reconstructed; no other title here is invented). View counts and channel
names are not stored with evidence, so they are synthetic and deterministic.
"""
import datetime
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from app import trending  # noqa: E402

NOW = datetime.datetime(2026, 12, 3, 12, tzinfo=datetime.timezone.utc)

# The real channel (persona as stored for "E2E test 10 · Video editing").
BRIEF = {
    "category": "Technology", "niches": ["video editing"], "strategy": {},
    "persona": {
        "niche": "video editing", "format": "talking head with screen recordings",
        "audience": "Solo YouTubers and short-form creators who want to save editing "
                    "and research time",
        "point_of_view": "Tests every tool on a real video before recommending it",
        "content_pillars": ["AI video editing", "AI thumbnails and titles"],
    },
}
SEEDS = ["video editing", "AI video editing", "AI thumbnails and titles"]

EDIT_GTA = [
    ("How Rockstar Created the Perfect Trailer | GTA 6 Analysis", "2026-11-30"),
    ("It's Just a Game, Right? 💔 | GTA 6 Edit | Love Me Not – Ravyn Lenae (Slowed) #edits #gta6 #lucia", "2026-11-29"),
    ("Ranking The Best Jupiter 2011 Edits Part 17", "2026-11-27"),
    ("13 years old Memories..❤️‍🩹 | Gta 6 edit | Song - Love me not (Slowed) #shorts", "2026-11-27"),
    ("THE GTA 6 MULTIVERSE: Every Ending Explained (Spoilers)", "2026-11-24"),
    ("🔥When Gen Z Meets Gen Alpha Edit 🔥#gta6 #gta5 #gaming", "2026-11-24"),
    ("Ranking The Best Jupiter 2011 Edits Part 2", "2026-11-23"),
    ("Ranking The Best Jupiter 2011 Edits", "2026-11-23"),
    ("GTA 6 vs GTA 5 Train Edit", "2026-11-23"),
    ("MrBeast Buys Whatever He Steals ! 🤯🔥", "2026-11-23"),
    ("How Attractive Is Jason From GTA 6?", "2026-11-22"),
    ("\"WE'LL MISS YOU, LEGENDS❤️‍🩹🥺\" | Song - LOVE ME NOT #edit #shorts", "2026-11-22"),
    ("Niko Bellic Vs Jason Duval | Battle #shorts #gta #gta6", "2026-11-22"),
    ("GTA 6 - All 14 Mod Shops Explained! (Unique Parts & Customization Differences)", "2026-11-22"),
    ("GTA 6: What Actually Happens At IRREDEEMABLE? Permanent Criminal Profile Explained", "2026-11-22"),
    ("GTA 6 - All 13 Endings Breakdown", "2026-11-22"),
    ("GTA 6’s viral drag queen explained 😳 #gta6 #gta #drag #queer #gay #lgbt #dragrace #gaming #gamer", "2026-11-21"),
    ("Niko Bellic - GTA VI - Soviet Connection", "2026-11-21"),
    ("GTA 6 - ALL 12 Endings Story Explained (Jason & Lucia Cutscenes)", "2026-11-21"),
    ("GTA 6 Feels Like Something's Off...", "2026-11-21"),
    ("“The Real Ending..” | GTA 5 | Song - Love me not #shorts #gta #gta5", "2026-11-21"),
    ("This Is Why You Hate GTA 6 (rant)", "2026-11-20"),
    ("GTA 6 Trailer vs Real Gameplay", "2026-11-20"),
    ("\"13 Years Of Peak Have Come To An End...\" ❤️‍🩹🥹 | Song - LOVE ME NOT | All Legends Edit | GTA 6 Edit", "2026-11-20"),
    ("How to Crack Lucia in GTA 6 (Most People Miss This)", "2026-11-19"),
    ("Speed's GTA 6 Giveaway Lovely Moment ❤️ #ishowspeed #wholesome #edit", "2026-11-19"),
    ("POV: GTA 6 Animations", "2026-11-19"),
    ("Best HDR Settings For GTA 6 - Why HDR Is Not Perfect", "2026-11-19"),
    ("GTA VI vs GTA V - Physics and Details Comparison", "2026-11-19"),
    ("Minecraft problem vs solution ⛏️✨", "2026-11-18"),
    ("DIY Fidget Clicker Keychain with Bottle Caps🍪✨😜#shorts #art #diy #craft #youtubeshorts", "2026-07-03"),
    ("Turning Trash into a $2,000 Designer Table! (DIY Glass Terrazzo) #diy #upcycling", "2026-06-06"),
    ("DIY Realistic apple craft #craft #diy #trending #handmade #viralshort #viralvideo #clayart #shorts", "2026-06-01"),
    ("DIY Modern Sponge Brick & Hexagon Planter #diy #outdoordecor #diyplanter #planter", "2026-05-05"),
    ("Tutorial for this incredible „AGED” trend 🧓🏻➡️👦🏻 #tutorial #diy video lisa barcelos", "2026-04-20"),
    ("Flamenco guitar lesson step by step", "2026-04-04"),
    ("Literally had no idea daisies were this easy to make! I love making them! 😊🌼", "2026-02-22"),
    ("Cactus 🌵 Tutorial #shorts #jennahandcrafts", "2025-06-21"),
    ("The Legal Answer to the Trolley Problem", "2025-05-13"),
    ("Morgan Wallen - I’m The Problem (The Shop Sessions)", "2025-04-21"),
    ("Making a beat with a BABY! 😭🤣 #beatbox #musicproduction #loopstation", "2024-08-02"),
    ("Fake blood🩸🩸#friseur #tutorial #الشامي #foryou #barber #viral #barbershop #asmr #hairstyle #fypage", "2023-10-16"),
    ("🦆 Kreasi mainan PARUH BEBEK dari origami", "2023-06-11"),
    ("Ava Max - Maybe You’re The Problem (Official Video)", "2022-04-28"),
    ("The Simplest Math Problem No One Can Solve - Collatz Conjecture", "2021-07-30"),
    ("Luke Combs - Houston, We Got a Problem", "2018-06-01"),
    ("Midland - Drinkin' Problem (Official Music Video)", "2017-02-23"),
    ("Ariana Grande - Problem (Live on the Honda Stage at the iHeartRadio Theater LA)", "2014-09-09"),
    ("Pentatonix - Problem (Ariana Grande Cover) (Official Video)", "2014-08-12"),
    ("Ariana Grande - Problem ft. Iggy Azalea", "2014-05-30"),
]
EDIT_LOVE = [
    ("​🌸⚡🔱 True Love, Devotion & Romance | Soulful Tamil Edit [4K] #TamilReels #LoveFeelings #Shorts", "2026-12-01"),
    ("Love gill eviction | #biggboss #bollywood #salmankhan #lovegill #clips #edit #review #gameplay #yt", "2026-11-30"),
    ("how can I explain!😫🤌🏻 #explore#youtubeshorts#shorts#memes#bts#sad#aesthetic#1million#fyp#foryou#edit", "2026-11-30"),
    ("Part8🤤#galaxy #chocolate #review #series #viral #trending #explore #fyp #unitedkingdom #edit #love", "2026-11-30"),
    ("AOT meaning of Love ❤️ #aot #edit", "2026-11-28"),
    ("Lyovi gexeckutyuny🥹❤️ #edit #review #rec #love #rek #sad #reviewed  #dream #missyou #aktiv #music", "2026-11-28"),
    ("the definition of love #edit #lucia #jason #gta6 #grandtheftauto6 #love", "2026-11-28"),
    ("Gaby Can’t Hide How Much She Loves Grace.👩‍👧 #edit", "2026-11-27"),
    ("miraculous new love me edit #miraculous #shorts", "2026-11-26"),
    ("Mahiru Shiina ❤️ The Definition of Perfect Love! ✨ | Savage Love Edit", "2026-11-26"),
    ("My beautiful boy🥹❤️🤏🏼@eriktamamyan #edit #rec #love #review #sad #reviewed #missyou #rek  #aktiv", "2026-11-25"),
    ("Iskakan,maqur ser🥹❤️ #edit #rec #love #reviewed #review #rek #rek #missyou #sad #dream #aktiv", "2026-11-25"),
    ("\"The Best Ending🥹❤️‍🩹\" | GTA 6 Ending Edit | Love Me Not(Slowed) #shorts #gta6", "2026-11-24"),
    ("He Had No One to Protect Him… Until a Coach Treated Him Like His Own Son ❤️#shorts", "2026-11-24"),
    ("MechWest! Some people can’t explain love #mechwest #wildwest #movie #edit #action", "2026-11-23"),
    ("Love story 🥰 Movie 🎥 IMMORTAL MOVIE EDITS 👻  #movie #edit #oc", "2026-11-23"),
    ("Jason's Last Sacrifice ❤️‍🩹🥺 | Gta 6 Edit | LOVE ME NOT | #shorts #gta5 #gta6", "2026-11-23"),
    ("Vikan shat chishta🩷 #edit #rec #review #reviewed #dream #love #rek #oldmoney #greenscreen #aktiv", "2026-11-23"),
    ("\"Jason & Lucia Always Forever\" ❤️ | GTA VI Edit | Love Me - JMNS", "2026-11-23"),
    ("Fool in Love bl series tamil edit ❤#bltamiledits#cbl#foolinlove#fypシ゚viral#explore #bl #blseries", "2026-11-23"),
    ("She thought she had found true love 💔#edit #shorts #movie #shortsfeed", "2026-11-22"),
    ("Bellan inch baria🥹🫶🏻 #edit #review #dream #rec #love #reviewed #heartstopper #rek  #aktiv", "2026-11-22"),
    ("pure definition of love😭💕 - erhal edit - diriliş ertuğrul", "2026-11-21"),
    ("My boy🥹❤️ @eriktamamyan #edit #review #dream #reviewed #rek #love #rec #rek #love", "2026-11-21"),
    ("a true definition of love. | #gta6 #grandtheftauto6 #gta6ending #edit #fyp gta 6 end edit, gta 6", "2026-11-21"),
    ("thanga pulla 🥹🫀#edit #cdrama #shorts #youtubeshorts #chinesedrama #subscribe #couple #love", "2026-11-21"),
    ("love in disguise kdrama edit #kdrama #loveindisguise #kdrama #edit #viral #trending #shorts", "2026-11-21"),
    ("What Would You Do If You Could Turn Invisible? #movie #edit #fyp #foryou #film", "2026-11-20"),
    ("DON LORENZO MEANING FUL LOVE 100 TH EDIT  #anime #transition #bluelock #capcut  #edit", "2026-11-20"),
]
DAVINCI = [
    ("DaVinci Resolve iPad UPDATE: Studio vs Free? I got you :)", "2026-12-02"),
    ("MotionVFX Officially Ends It With DaVinci Resolve", "2026-12-01"),
    ("Viral Guitar VFX Explained: Tracking, Masking & Texture | DaVinci Resolve Tutorial", "2026-12-01"),
    ("Stop Color Grading in the WRONG Order! | Correct DaVinci Resolve Node Tree (Tamil)", "2026-11-29"),
    ("How to Film Cinematic Videos by Yourself", "2026-11-29"),
    ("Nikon ZR Firmware 2.00 -  Log3G10 expliqué", "2026-11-28"),
    ("DaVinci Resolve + Claude: le mie 4 SKILL che uso OGNI GIORNO (e ve le regalo!)", "2026-11-28"),
    ("How I Build a Film Look With the RGB Mixer in DaVinci Resolve", "2026-11-26"),
    ("Top 5 Beginner Mistakes DaVinci Resolve iPad!", "2026-11-25"),
    ("Optical Flow is Magic. ✨#davinciresolve #ultraslowmotion #slowmotion #opticalflow #edittips", "2026-11-25"),
    ("年に一度の最安値。DaVinci Resolve用プラグインが最大33%OFF、新作4本も対象！", "2026-11-25"),
    ("J'ai transformé Claude en ASSISTANT MONTEUR", "2026-11-23"),
    ("I Stopped Trusting My Eyes, It Made My Colour Grading 137% Better", "2026-11-22"),
    ("How To Colour Grading SLog 3 Footages In Simple Step | Davinci Resolve Tutorial | Nimai Raj", "2026-11-22"),
    ("I Pushed Claude Animations to the Max (Copy My Prompt)", "2026-11-21"),
    ("L’IA Étalonne Mieux qu’un Humain ? (Davinci Resolve MCP) (c'est chaud)", "2026-11-20"),
    ("How to Color Grade like a Pro but I don’t waste your time", "2026-11-20"),
    ("Channel Booleans Node Explained [DaVinci Resolve Fusion]", "2026-11-20"),
    ("Matte Control Node Explained [DaVinci Resolve Fusion]", "2026-11-19"),
    ("How to Fully Automate Your Video Editing with Claude (Full Course)", "2026-11-19"),
    ("How to Install DaVinci Resolve in Windows 11 for Free (2026) | Full Installation Guide", "2026-11-19"),
    ("AI Edited My ENTIRE Video in DaVinci Resolve (One Prompt)", "2026-10-08"),
    ("DaVinci Resolve 21 Beginners Tutorial: Edit Like A Pro For FREE!", "2026-09-22"),
    ("TRAPS ALL Beginners Fall into in Davinci Resolve 📝", "2026-08-16"),
    ("DaVinci Resolve Beginners Tutorial: Edit like a PRO for FREE!", "2024-02-06"),
    ("DaVinci Resolve for COMPLETE NOOBS!", "2023-01-22"),
]
HINDI_RECONSTRUCTED = [
    ("AI Video Kaise Banaye | Free AI Video Editing App 2026 #shorts", "2026-11-30"),
    ("Ai video kaise banaye mobile se 🔥 #viral #trending", "2026-11-30"),
    ("Video Edit Kaise Kare | CapCut Tutorial Hindi", "2026-11-29"),
    ("Instagram Reels Edit Kaise Kare 😱 #shorts #viral", "2026-11-29"),
    ("AI Se Video Kaise Banaye Free Me | Ai video kaise banaye", "2026-11-28"),
    ("Photo Se Video Kaise Banaye AI Tool #shorts", "2026-11-28"),
]
OBSERVED_JUNK = {"edit gta", "edit love", "kaise banaye", "ai video kaise"}


def _window(*groups):
    out = []
    for g, rows in enumerate(groups):
        for i, (title, day) in enumerate(rows):
            out.append({
                "id": f"{g}-{i}", "title": title, "url": f"https://y.test/{g}/{i}",
                "channel": f"ch{(g * 7 + i) % 23}", "views": 40_000 + (i * 7919) % 400_000,
                "published_at": f"{day or '2026-11-25'}T12:00:00+00:00", "kind": "youtube",
            })
    return out


def _labels(items):
    return {i["label"].lower() for i in items}


def test_the_real_video_editing_window_no_longer_suggests_the_observed_junk():
    ctx = trending.context_for(BRIEF, [])
    diag = {}
    items = trending.rank(_window(EDIT_GTA, EDIT_LOVE, DAVINCI, HINDI_RECONSTRUCTED),
                          SEEDS, set(), now=NOW, limit=8, context=ctx, diagnostics=diag)
    labels = _labels(items)
    assert not labels & OBSERVED_JUNK, labels
    # The genuine subject in the same window survives, with its reason.
    assert "davinci resolve" in labels
    top = next(i for i in items if i["label"].lower() == "davinci resolve")
    assert 0 < top["relevance"] <= 1 and "name" in top["relevance_reason"]
    # Every observed junk phrase is reported as filtered, with why.
    reasons = {f["phrase"]: f["reason"] for f in diag["filtered"]}
    for phrase in ("kaise banaye", "edit love", "ai video kaise"):
        assert phrase in reasons and "filler" in reasons[phrase], reasons
    assert diag["educational"] is True


def test_a_fan_edit_window_gives_an_educational_channel_nothing_rather_than_gta_edits():
    ctx = trending.context_for(BRIEF, [])
    diag = {}
    items = trending.rank(_window(EDIT_GTA), SEEDS, set(), now=NOW, context=ctx,
                          diagnostics=diag)
    labels = _labels(items)
    assert "edit gta" not in labels and not any("gta" in label for label in labels), labels
    assert any("fan-edit" in f["reason"] or "filler" in f["reason"]
               or "off-topic" in f["reason"] for f in diag["filtered"])


def test_seed_words_are_stemmed():
    assert {trending.stem(w) for w in ("edit", "editing", "editor", "editors", "edits",
                                        "edited")} == {"edit"}
    assert trending.stem("thumbnails") == "thumbnail"
    assert trending.stem("tutorials") == "tutorial"
    assert trending.stem("cutting") == "cut"


def test_title_profile_tells_the_skill_from_the_fan_edit_genre():
    seed = trending.content_stems(" ".join(SEEDS))
    p = trending.title_profile
    assert p("GTA 6 vs GTA 5 Train Edit", seed) == {"seed": False, "genre": True,
                                                     "marks": 2}
    assert p("“The Real Ending..” | GTA 5 | Song - Love me not #shorts #gta #gta5",
             seed)["genre"] is True
    tutorial = p("DaVinci Resolve Beginners Tutorial: Edit like a PRO for FREE!", seed)
    assert tutorial["seed"] is True and tutorial["genre"] is False
    assert p("How to Fully Automate Your Video Editing with Claude (Full Course)",
             seed)["seed"] is True
    assert p("Ariana Grande - Problem ft. Iggy Azalea", seed)["marks"] >= 1


def test_channel_context_comes_from_the_channel_and_marks_it_educational():
    ctx = trending.context_for(BRIEF, ["Color grading"])
    assert {"edit", "ai", "thumbnail", "title", "color", "grad"} <= set(ctx["terms"])
    assert "video" not in ctx["terms"]  # filler, not a subject
    assert ctx["educational"] is True
    fan = trending.context_for({"persona": {"niche": "anime fan edits",
                                             "format": "music montages"}}, [])
    assert fan["educational"] is False


def test_relevance_tiers_and_genre_penalty():
    vids = [{"_seed": False, "_genre": True, "_marks": 3}] * 3
    rel, why = trending._relevance("gta lucia", vids, {"edit"}, {"edit"}, True, 3)
    assert rel == 0 and "fan-edit" in why
    # A gaming (not educational) channel keeps a direct match, penalised.
    rel, _ = trending._relevance("gta lucia", vids, {"edit"}, {"gta"}, False, 3)
    assert rel == 0.6
    clean = [{"_seed": False, "_genre": False, "_marks": 0}] * 3
    rel, why = trending._relevance("air fryer recall", clean, {"cook"}, {"cook"}, True, 3)
    assert rel == trending.UNCONFIRMED_RELEVANCE and "weaker" in why
    rel, _ = trending._relevance("air fryer recall", clean[:2], {"cook"}, {"cook"}, True, 2)
    assert rel == 0  # two results and no title naming the niche is not enough


def test_relevance_multiplies_the_velocity_score():
    window = [
        {"id": "a", "title": "DaVinci Resolve editing workflow in 2026", "url": "u1",
          "channel": "A", "views": 10_000, "published_at": "2026-12-01T00:00:00+00:00"},
        {"id": "b", "title": "DaVinci Resolve editing tips", "url": "u2", "channel": "B",
          "views": 10_000, "published_at": "2026-12-01T00:00:00+00:00"},
        {"id": "c", "title": "Bamboo toothbrush unboxing", "url": "u3", "channel": "C",
          "views": 900_000, "published_at": "2026-12-01T00:00:00+00:00"},
        {"id": "d", "title": "Bamboo toothbrush review", "url": "u4", "channel": "D",
          "views": 900_000, "published_at": "2026-12-01T00:00:00+00:00"},
        {"id": "e", "title": "Bamboo toothbrush test", "url": "u5", "channel": "E",
          "views": 900_000, "published_at": "2026-12-01T00:00:00+00:00"},
    ]
    items = trending.rank(window, ["video editing"], set(), now=NOW,
                          context=trending.context_for(BRIEF, []))
    assert items[0]["label"].lower() == "davinci resolve"
    toothbrush = [i for i in items if "toothbrush" in i["label"].lower()]
    assert toothbrush and toothbrush[0]["relevance"] == trending.UNCONFIRMED_RELEVANCE


def test_trending_result_explains_what_was_filtered_and_dates_every_item(monkeypatch):
    from app import connectors

    monkeypatch.setattr(connectors, "resolve", lambda name: "k" if name == "youtube" else "")
    rows = _window(EDIT_LOVE, DAVINCI)
    monkeypatch.setattr(trending, "_youtube_window", lambda seed, since: [dict(r) for r in rows])
    monkeypatch.setattr(trending, "_youtube_views", lambda videos: None)
    first = trending.trending_for(SEEDS, set(), context=trending.context_for(BRIEF, []))
    assert first["filtered"] and first["educational"] is True
    for item in first["items"]:
        for ev in item["evidence"]:
            assert ev["retrieved_at"] == first["fetched_at"]
    again = trending.trending_for(SEEDS, set(), context=trending.context_for(BRIEF, []))
    assert again["cached"] is True
    # A reused window keeps its ORIGINAL retrieval time.
    assert all(ev["retrieved_at"] == first["fetched_at"]
               for item in again["items"] for ev in item["evidence"])
