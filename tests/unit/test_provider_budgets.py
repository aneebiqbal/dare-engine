"""Atomic per-user AND global provider budgets (web_research.reserve_pair).

The database is mocked by ``FakeLedger``, which models exactly what Postgres
guarantees for the one reservation statement: ON CONFLICT DO UPDATE takes the
row locks and holds them until the transaction ends, and an exception inside
``db.session()`` rolls back every increment of that transaction. The tests
then check the protocol built on top: both caps are checked against the same
locked totals, a refusal leaves neither increment behind, concurrent callers
can never over-reserve, and reconciliation adjusts both rows.
"""
import pathlib
import sys
import threading
import urllib.error

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "api"))

from app import connectors, trending, web_research  # noqa: E402


class FakeLedger:
    """provider_usage + provider_user_usage with transaction semantics."""

    def __init__(self):
        self.global_rows: dict[tuple, int] = {}   # (provider, day) -> units
        self.user_rows: dict[tuple, int] = {}     # (provider, user, day) -> units
        self.lock = threading.Lock()              # the row locks, held to commit
        self.statements: list[str] = []
        self.rollbacks = 0
        self.commits = 0
        self.fail: Exception | None = None

    def session(self):
        ledger = self

        class Cur:
            def __init__(self):
                self.row = None

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params):
                if ledger.fail is not None:
                    raise ledger.fail
                ledger.statements.append(sql)
                if not conn.locked:
                    ledger.lock.acquire()
                    conn.locked = True
                    conn.snapshot = (dict(ledger.global_rows), dict(ledger.user_rows))
                day = params.get("day") or "2026-12-03"
                p, uid = params["provider"], params["user_id"]
                if sql.startswith("WITH g AS ( INSERT"):
                    units = params["units"]
                    if "provider_usage (provider, day" in sql:
                        gkey = ("G", p, day)
                        target = ledger.global_rows
                    else:
                        gkey = ("U", p, "*", day)
                        target = ledger.user_rows
                    target[gkey[1:]] = target.get(gkey[1:], 0) + units
                    ukey = (p, uid, day)
                    ledger.user_rows[ukey] = ledger.user_rows.get(ukey, 0) + units
                    self.row = (target[gkey[1:]], ledger.user_rows[ukey], day)
                else:  # reconciliation
                    delta = params["delta"]
                    if "UPDATE provider_usage" in sql and (p, day) in ledger.global_rows:
                        ledger.global_rows[(p, day)] = max(0, ledger.global_rows[(p, day)] + delta)
                    keys = [(p, uid, day)] + ([(p, "*", day)] if "IN (" in sql else [])
                    for key in keys:
                        if key in ledger.user_rows:
                            ledger.user_rows[key] = max(0, ledger.user_rows[key] + delta)

            def fetchone(self):
                return self.row

        class Conn:
            locked = False
            snapshot = None

            def __enter__(self):
                return self

            def __exit__(self, exc_type, *a):
                if self.locked:
                    if exc_type is not None:  # rollback: both increments vanish
                        ledger.global_rows, ledger.user_rows = self.snapshot
                        ledger.rollbacks += 1
                    else:
                        ledger.commits += 1
                    ledger.lock.release()
                return False

            def cursor(self):
                return Cur()

        conn = Conn()
        return conn


@pytest.fixture
def ledger(monkeypatch):
    fake = FakeLedger()
    monkeypatch.setattr(web_research.db, "session", lambda *a, **k: fake.session())
    monkeypatch.setattr(web_research, "_org_reserve", lambda user_id, units: None)
    return fake


def test_one_statement_reserves_global_and_user_together(ledger):
    day = web_research.reserve_pair("tavily", 1, "u1", global_cap=30, user_cap=10)
    assert day == "2026-12-03"
    assert len(ledger.statements) == 1
    sql = ledger.statements[0]
    assert sql.count("INSERT INTO") == 2 and sql.count("ON CONFLICT") == 2
    assert "provider_usage" in sql and "provider_user_usage" in sql
    # Requests stay record_usage's to count, as with reserve_daily.
    assert "requests = provider_usage.requests" not in sql
    assert ledger.global_rows[("tavily", "2026-12-03")] == 1
    assert ledger.user_rows[("tavily", "u1", "2026-12-03")] == 1


def test_user_share_refusal_rolls_back_both_increments_and_says_so(ledger):
    for _ in range(3):
        web_research.reserve_pair("tavily", 1, "u1", global_cap=30, user_cap=3)
    with pytest.raises(web_research.BudgetExhausted) as err:
        web_research.reserve_pair("tavily", 1, "u1", global_cap=30, user_cap=3)
    msg = str(err.value)
    assert "your daily share of 3 credits is used up (3/3 today" in msg
    assert "Other sources continue" in msg
    assert ledger.rollbacks == 1
    assert ledger.global_rows[("tavily", "2026-12-03")] == 3  # not 4
    assert ledger.user_rows[("tavily", "u1", "2026-12-03")] == 3
    # Another user still has their own share.
    web_research.reserve_pair("tavily", 1, "u2", global_cap=30, user_cap=3)


def test_global_cap_refusal_names_the_shared_cap(ledger):
    web_research.reserve_pair("exa", 2, "u1", global_cap=2, user_cap=5)
    with pytest.raises(web_research.BudgetExhausted) as err:
        web_research.reserve_pair("exa", 1, "u2", global_cap=2, user_cap=5)
    assert "daily cap of 2 requests reached for all users (2/2 used today)" in str(err.value)
    assert ledger.user_rows.get(("exa", "u2", "2026-12-03"), 0) == 0


def test_a_call_bigger_than_either_cap_is_refused_before_the_ledger(ledger):
    with pytest.raises(web_research.BudgetExhausted, match="your daily share is 0 credits"):
        web_research.reserve_pair("firecrawl", 1, "u1", global_cap=10, user_cap=0)
    assert ledger.statements == []


def test_concurrent_reservations_never_cross_either_cap(ledger):
    ok: list[str] = []
    refused: list[str] = []
    guard = threading.Lock()

    def worker(uid):
        try:
            web_research.reserve_pair("tavily", 1, uid, global_cap=10, user_cap=4)
            with guard:
                ok.append(uid)
        except web_research.BudgetExhausted as exc:
            with guard:
                refused.append(str(exc))

    threads = [threading.Thread(target=worker, args=(f"u{i % 4}",)) for i in range(40)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(ok) == 10  # the global cap, exactly
    assert ledger.global_rows[("tavily", "2026-12-03")] == 10
    for uid in ("u0", "u1", "u2", "u3"):
        assert ledger.user_rows.get(("tavily", uid, "2026-12-03"), 0) <= 4
        assert ok.count(uid) == ledger.user_rows.get(("tavily", uid, "2026-12-03"), 0)
    assert len(refused) == 30 and ledger.rollbacks == 30


def test_unreachable_ledger_fails_closed(ledger):
    ledger.fail = OSError("connection refused")
    with pytest.raises(web_research.BudgetExhausted, match="usage ledger unavailable"):
        web_research.reserve_pair("tavily", 1, "u1", global_cap=30, user_cap=10)


def test_missing_table_is_created_once_then_the_reservation_retried(ledger, monkeypatch):
    class UndefinedTable(Exception):
        pass

    created = []
    ledger.fail = UndefinedTable("relation provider_user_usage does not exist")

    def ensure():
        created.append(1)
        ledger.fail = None

    monkeypatch.setattr(web_research, "_ensure_user_ledger", ensure)
    web_research.reserve_pair("tavily", 1, "u1", global_cap=30, user_cap=10)
    assert created == [1] and ledger.user_rows[("tavily", "u1", "2026-12-03")] == 1


def test_reconciliation_adjusts_both_rows_on_the_reservation_day(ledger):
    day = web_research.reserve_pair("tavily", 1, "u1", global_cap=30, user_cap=10)
    web_research.adjust_pair("tavily", -1, "u1", day=day)
    assert ledger.global_rows[("tavily", day)] == 0
    assert ledger.user_rows[("tavily", "u1", day)] == 0


def test_metered_call_with_a_user_reserves_and_releases_an_unbilled_refusal(ledger,
                                                                           monkeypatch):
    monkeypatch.setattr(web_research.settings, "tavily_daily_credits", 30, raising=False)
    budget = web_research.RunBudget({"tavily": 2}, user_id="u9")

    def refused():
        raise urllib.error.HTTPError("https://api.tavily.com/search", 401, "no", {}, None)

    with pytest.raises(urllib.error.HTTPError):
        web_research._metered("tavily", budget, refused)
    assert ledger.global_rows[("tavily", "2026-12-03")] == 0
    assert ledger.user_rows[("tavily", "u9", "2026-12-03")] == 0
    # A charged call reconciles to the provider's reported charge.
    web_research._metered("tavily", budget, lambda: ("ok", 2))
    assert ledger.user_rows[("tavily", "u9", "2026-12-03")] == 2


def test_a_refused_reservation_gives_the_run_its_call_back(ledger, monkeypatch):
    monkeypatch.setattr(web_research, "user_daily_share", lambda provider: 0)
    budget = web_research.RunBudget({"tavily": 1}, user_id="u1")
    with pytest.raises(web_research.BudgetExhausted, match="your daily share"):
        web_research._metered("tavily", budget, lambda: ("never", None))
    assert budget.used("tavily") == 0


def test_without_a_user_only_the_global_cap_applies(monkeypatch):
    seen = []
    monkeypatch.setattr(web_research, "reserve_daily", lambda p, u: seen.append((p, u)))
    monkeypatch.setattr(web_research, "reserve_pair",
                        lambda *a, **k: pytest.fail("no user: no per-user ledger"))
    ticket = web_research.reserve("exa", 1, None)
    assert seen == [("exa", 1)] and ticket[1] is None


def test_plan_credit_refusal_releases_the_pair_reservation(ledger, monkeypatch):
    def plan_refuses(user_id, units):
        raise web_research.BudgetExhausted("plan credits: daily paid-provider credit cap of 5 reached")

    monkeypatch.setattr(web_research, "_org_reserve", plan_refuses)
    with pytest.raises(web_research.BudgetExhausted, match="plan credits"):
        web_research.reserve("tavily", 1, "u1")
    assert ledger.user_rows[("tavily", "u1", "2026-12-03")] == 0
    assert ledger.global_rows[("tavily", "2026-12-03")] == 0


def test_user_share_defaults_to_a_third_of_the_global_cap(monkeypatch):
    monkeypatch.setattr(web_research.settings, "tavily_daily_credits", 30, raising=False)
    monkeypatch.delenv("TAVILY_USER_DAILY_CREDITS", raising=False)
    if hasattr(web_research.settings, "tavily_user_daily_credits"):
        monkeypatch.setattr(web_research.settings, "tavily_user_daily_credits", None)
    assert web_research.user_daily_share("tavily") == 10
    monkeypatch.setenv("TAVILY_USER_DAILY_CREDITS", "4")
    assert web_research.user_daily_share("tavily") == 4


# --- trending: YouTube units per user ---------------------------------------------------

def _videos(seed, since):
    return [{"id": f"{seed}{i}", "title": t, "url": f"https://y.test/{seed}{i}",
             "channel": f"ch{i}", "published_at": "2026-12-01T00:00:00Z", "views": None,
             "kind": "youtube"}
            for i, t in enumerate(["Air fryer recall explained", "Air fryer recall news"])]


def test_trending_charges_the_user_and_the_all_users_allowance(ledger, monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: "k" if name == "youtube" else "")
    monkeypatch.setattr(connectors, "pacific_today",
                        lambda now=None: __import__("datetime").date(2026, 12, 3))
    monkeypatch.setattr(trending, "_youtube_window", _videos)
    monkeypatch.setattr(trending, "_youtube_views", lambda videos: None)
    trending.trending_for(["cooking", "baking"], set(), user_id="u1")
    assert ledger.user_rows[("youtube_trending", "u1", "2026-12-03")] == 200
    assert ledger.user_rows[("youtube_trending", "*", "2026-12-03")] == 200
    # The cached answer is free for everyone.
    trending.trending_for(["cooking", "baking"], set(), user_id="u2")
    assert ("youtube_trending", "u2", "2026-12-03") not in ledger.user_rows


def test_trending_refuses_past_the_users_share_and_falls_back(ledger, monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: "k" if name == "youtube" else "")
    monkeypatch.setattr(trending, "TRENDING_USER_DAILY_SEARCHES", 1)
    monkeypatch.setattr(trending, "_youtube_window",
                        lambda *a: pytest.fail("over the user's share: YouTube not asked"))
    monkeypatch.setattr(trending, "_news_window", lambda seed: [])
    out = trending.trending_for(["cooking", "baking"], set(), user_id="u1")
    assert out["chain"][0]["outcome"] == "skipped"
    assert ("your trending allowance for today is used up (1 youtube search per person "
            "per day") in out["detail"].lower()
    assert sum(trending._spend.values()) == 0  # the process allowance was given back
    assert trending.cached_result(["cooking", "baking"]) is None  # not everyone's answer


def test_trending_releases_searches_youtube_refused(ledger, monkeypatch):
    monkeypatch.setattr(connectors, "resolve", lambda name: "k" if name == "youtube" else "")

    def quota(seed, since):
        raise trending.QuotaExceeded()

    monkeypatch.setattr(trending, "_youtube_window", quota)
    monkeypatch.setattr(trending, "_news_window", lambda seed: [])
    trending.trending_for(["cooking", "baking"], set(), user_id="u1")
    used = {k: v for k, v in ledger.user_rows.items() if k[0] == "youtube_trending"}
    assert used and all(v == 0 for v in used.values())
