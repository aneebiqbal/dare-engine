"""Security certification of the routes added by the 2026-12-04 build.

Static AST checks over the new API modules, plus live route introspection of
the real FastAPI app. Every check is skipped with a clear reason while the
module it examines has not landed, and fails loudly when a module exists and
violates a rule. Nothing here is a rubber stamp: a module that exists but has
no recognizable routes is reported, not silently passed.

Scope notes (honest limits): unbounded-loop and unbounded-payload detection is
scoped to route-handler bodies, not every helper a handler calls; SQL
interpolation is checked on `execute`/`executemany`/`read`/`write_one` calls,
allowing f-strings that interpolate only module-level constants.

Agent 6 owns this file; it never edits application code. A defect found here is
written up in the build report instead of fixed.
"""
from __future__ import annotations

import ast
import inspect
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
API = ROOT / "api" / "app"
sys.path.insert(0, str(ROOT / "api"))
sys.path.insert(0, str(ROOT / "shared"))

# The API imports `shared/llm.py` as the top-level module `llm_shared` (the
# Docker image copies it next to the app). Load it the same way conftest does
# so the real app object can be imported for live route introspection.
import importlib.util as _ilu  # noqa: E402

for _src, _name in ((ROOT / "shared" / "llm.py", "llm_shared"),
                    (ROOT / "shared" / "key_crypto.py", "key_crypto")):
    if _name not in sys.modules:
        _spec = _ilu.spec_from_file_location(_name, _src)
        _mod = _ilu.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        sys.modules[_name] = _mod

# The API modules this build adds (Agents 1, 3, 4, 5, plus the skill registry
# route that serves the registry Agent 2 owns).
NEW_MODULES = (
    "assistant.py",
    "competitor_intel.py",
    "audience_problems.py",
    "invention.py",
    "storytelling.py",
    "production_book.py",
    "skill_registry.py",
)

# `current_user`/`require_admin`/`require_role` are the manifest's convention;
# `load_for_viewer` is the codebase's authenticated+authorized idea loader, and
# `session_token_hash` resolves the session directly. All three are auth
# boundaries, so a route calling one is not unauthenticated.
AUTH_NAMES = {"current_user", "require_admin", "require_role",
              "load_for_viewer", "session_token_hash"}
LOG_METHODS = {"debug", "info", "warning", "warn", "error", "exception", "critical"}
CREDENTIAL = re.compile(
    r"(token|secret|password|passwd|api[_-]?key|authorization|cookie|credential|"
    r"private[_-]?key|bearer)",
    re.I,
)
DESTRUCTIVE = re.compile(r"(delete|remove|revoke|drop|purge|truncate|destroy|erase)", re.I)
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}


def _new_module_paths() -> list[pathlib.Path]:
    return [p for p in (API / name for name in NEW_MODULES) if p.is_file()]


def _parse(path: pathlib.Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _decorated_routes(tree: ast.Module) -> list[ast.FunctionDef]:
    """Functions declared as FastAPI routes in this module."""
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            target = dec.func if isinstance(dec, ast.Call) else dec
            if not isinstance(target, ast.Attribute):
                continue
            if target.attr.lower() in HTTP_METHODS and isinstance(target.value, ast.Name):
                out.append(node)
                break
    return out


def _calls_name(node: ast.AST, names: set[str]) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and sub.id in names:
            return True
        if isinstance(sub, ast.Attribute) and sub.attr in names:
            return True
    return False


def _route_is_authenticated(fn: ast.AST, tree: ast.Module,
                             _seen: set[int] | None = None) -> bool:
    """True when the handler, or a module-level helper it calls, authenticates.

    Routes commonly delegate to a local loader (`_book_for` →
    `ideas.load_for_viewer`); a name-only scan of the handler would call that
    unauthenticated, so the call graph is followed within the module.
    """
    seen = _seen if _seen is not None else set()
    if id(fn) in seen:
        return False
    seen.add(id(fn))
    if _calls_name(fn, AUTH_NAMES):
        return True
    local = {n.name: n for n in tree.body
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for sub in ast.walk(fn):
        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) \
                and sub.func.id in local:
            if _route_is_authenticated(local[sub.func.id], tree, seen):
                return True
    return False


def _module_constants(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def _sql_interpolation(tree: ast.Module) -> list[tuple[int, str]]:
    """SQL built by interpolation rather than by placeholders.

    An f-string that only interpolates a module-level constant (a column list)
    is allowed; a `%`/`.format()`/concatenated SQL string is always flagged, as
    is an f-string naming anything else (request data, a helper's local).
    """
    consts = _module_constants(tree)
    bad = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = (func.attr if isinstance(func, ast.Attribute)
                else func.id if isinstance(func, ast.Name) else None)
        if name not in ("execute", "executemany", "read", "write_one"):
            continue
        if not node.args:
            continue
        sql = node.args[0]
        if isinstance(sql, ast.JoinedStr):
            for value in sql.values:
                if isinstance(value, ast.FormattedValue) \
                        and isinstance(value.value, ast.Name) \
                        and value.value.id not in consts:
                    bad.append((sql.lineno,
                                f"f-string SQL interpolates {value.value.id}"))
                    break
        elif isinstance(sql, ast.BinOp) and isinstance(sql.op, (ast.Mod, ast.Add)):
            bad.append((sql.lineno, "%/+ -formatted SQL"))
        elif isinstance(sql, ast.Call) and isinstance(sql.func, ast.Attribute) \
                and sql.func.attr == "format":
            bad.append((sql.lineno, ".format() SQL"))
    return bad


def _credential_logging(tree: ast.Module, source: str) -> list[tuple[int, str]]:
    bad = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = None
        if isinstance(func, ast.Attribute) and func.attr in LOG_METHODS:
            name = func.attr
        elif isinstance(func, ast.Name) and func.id == "print":
            name = "print"
        if name is None:
            continue
        segment = ast.get_source_segment(source, node) or ""
        if CREDENTIAL.search(segment):
            bad.append((node.lineno, f"{name}() mentions a credential"))
    return bad


def _unbounded_loops(tree: ast.Module) -> list[tuple[int, str]]:
    """`while True` with no `break` on a request path (a route handler body).

    Scoped to routes on purpose: a daemon worker's idle `while True` is not
    accepting a request, and the requirement is about request handling.
    """
    bad = []
    for fn in _decorated_routes(tree):
        for node in ast.walk(fn):
            if not isinstance(node, ast.While):
                continue
            if isinstance(node.test, ast.Constant) and node.test.value is True:
                if not any(isinstance(s, ast.Break) for s in ast.walk(node)):
                    bad.append((node.lineno, "`while True` with no `break`"))
    return bad


def _payload_iterations(fn: ast.FunctionDef) -> list[ast.For | ast.AsyncFor]:
    """Loops over a payload-derived iterable (payload.get(...), payload[...])."""
    out = []
    for node in ast.walk(fn):
        if not isinstance(node, (ast.For, ast.AsyncFor)):
            continue
        it = node.iter
        derived = False
        for sub in ast.walk(it):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) \
                    and sub.func.attr == "get" and isinstance(sub.func.value, ast.Name) \
                    and sub.func.value.id in {"payload", "body", "data"}:
                derived = True
            if isinstance(sub, ast.Subscript) and isinstance(sub.value, ast.Name) \
                    and sub.value.id in {"payload", "body", "data"}:
                derived = True
            if isinstance(sub, ast.Name) and sub.id in {"payload", "body", "data"}:
                derived = True
        if derived:
            out.append(node)
    return out


def _has_bound(fn: ast.AST) -> bool:
    """A length check or a slice caps the iteration."""
    for node in ast.walk(fn):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id == "len":
            return True
        if isinstance(node, ast.Slice):
            return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr in {"islice", "takewhile"}:
            return True
    return False


def _unbounded_payloads(tree: ast.Module) -> list[tuple[int, str]]:
    bad = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        takes_payload = any(
            a.arg in {"payload", "body", "data"}
            and (isinstance(a.annotation, ast.Name) and a.annotation.id == "dict"
                 or isinstance(a.annotation, ast.Attribute) and a.annotation.attr == "dict"
                 or isinstance(a.annotation, ast.BinOp)
                 and any(isinstance(s, ast.Name) and s.id == "dict"
                         for s in ast.walk(a.annotation)))
            for a in fn.args.args + fn.args.kwonlyargs
        )
        if not takes_payload:
            continue
        for loop in _payload_iterations(fn):
            if not _has_bound(fn):
                bad.append((loop.lineno, "iterates the request payload without a bound"))
    return bad


def _routes_of(tree: ast.Module) -> list[ast.FunctionDef]:
    return _decorated_routes(tree)


# --- tests ------------------------------------------------------------------

def test_new_modules_present_or_reported():
    paths = _new_module_paths()
    if not paths:
        pytest.skip("none of the new API modules have landed yet (Agents 3-5)")
    assert paths, "unreachable"


@pytest.mark.parametrize("path", _new_module_paths(), ids=lambda p: p.name)
def test_new_module_routes_require_authentication(path):
    tree = _parse(path)
    routes = _routes_of(tree)
    assert routes, f"{path.name} defines no recognizable @router.<method> route"
    offenders = [fn.name for fn in routes if not _route_is_authenticated(fn, tree)]
    assert not offenders, f"{path.name}: routes without an auth call: {offenders}"


@pytest.mark.parametrize("path", _new_module_paths(), ids=lambda p: p.name)
def test_no_destructive_route_without_authorization(path):
    tree = _parse(path)
    offenders = []
    for fn in _routes_of(tree):
        route = next((d for d in fn.decorator_list
                      if isinstance(d, ast.Call) and d.args
                      and isinstance(d.args[0], ast.Constant)), None)
        path_text = route.args[0].value if route else fn.name
        method = next((d.func.attr for d in fn.decorator_list
                       if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)), "get")
        destructive = method.lower() == "delete" or bool(DESTRUCTIVE.search(str(path_text)))
        if destructive and not _route_is_authenticated(fn, tree):
            offenders.append(f"{method} {path_text} ({fn.name})")
    assert not offenders, f"{path.name}: destructive routes without auth: {offenders}"


@pytest.mark.parametrize("path", _new_module_paths(), ids=lambda p: p.name)
def test_no_sql_string_interpolation(path):
    bad = _sql_interpolation(_parse(path))
    assert not bad, f"{path.name}: interpolated SQL at {bad}"


@pytest.mark.parametrize("path", _new_module_paths(), ids=lambda p: p.name)
def test_no_credential_values_logged(path):
    source = path.read_text(encoding="utf-8")
    bad = _credential_logging(_parse(path), source)
    assert not bad, f"{path.name}: {bad}"


@pytest.mark.parametrize("path", _new_module_paths(), ids=lambda p: p.name)
def test_no_unbounded_loops(path):
    bad = _unbounded_loops(_parse(path))
    assert not bad, f"{path.name}: {bad}"


@pytest.mark.parametrize("path", _new_module_paths(), ids=lambda p: p.name)
def test_no_unbounded_payload_accepted(path):
    bad = _unbounded_payloads(_parse(path))
    assert not bad, f"{path.name}: {bad}"


def test_live_new_routes_require_authentication():
    """Read the real app's route table; no TestClient needed (httpx absent)."""
    try:
        from app import main
    except Exception as exc:  # noqa: BLE001 - reported, not hidden
        pytest.skip(f"api.app.main could not be imported: {type(exc).__name__}: {exc}")
    new_files = {str(p) for p in _new_module_paths()}
    checked = 0
    offenders = []
    for route in main.app.routes:
        endpoint = getattr(route, "endpoint", None)
        if endpoint is None:
            continue
        module = inspect.getmodule(endpoint)
        if module is None or getattr(module, "__file__", None) not in new_files:
            continue
        checked += 1
        # Same rule as the static check: follow module-level helpers such as
        # `_book_for` → `ideas.load_for_viewer`, so a delegated auth is seen.
        path = pathlib.Path(module.__file__)
        try:
            tree = _parse(path)
        except SyntaxError:
            offenders.append(f"{getattr(route, 'path', endpoint.__name__)} (unparsable)")
            continue
        fn = next((n for n in ast.walk(tree)
                   if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and n.name == getattr(endpoint, "__name__", "")), None)
        authenticated = (_route_is_authenticated(fn, tree) if fn is not None
                         else any(name in inspect.getsource(endpoint) for name in AUTH_NAMES))
        if not authenticated:
            offenders.append(getattr(route, "path", endpoint.__name__))
    if not new_files:
        pytest.skip("none of the new API modules have landed yet (Agents 3-5)")
    if checked == 0:
        pytest.skip("the new routers are not wired into api.app.main yet (architect)")
    assert not offenders, f"live routes without an auth call: {offenders}"


def test_testclient_available_or_reported():
    """The live unauthenticated probe needs httpx; report its absence."""
    try:
        import httpx  # noqa: F401
    except ImportError:
        pytest.skip("httpx is not installed; FastAPI TestClient is unavailable")


def test_detectors_fire_on_a_synthetic_violation(tmp_path):
    """The AST checks must catch a known-bad module, or they prove nothing."""
    bad = tmp_path / "bad_module.py"
    bad.write_text(
        "from fastapi import APIRouter\n"
        "router = APIRouter()\n\n"
        "@router.delete('/lab/things/{thing_id}')\n"
        "def wipe(thing_id: str, payload: dict):\n"
        "    import logging\n"
        "    logging.info('deleting with token %s', payload['token'])\n"
        "    cur.execute('DELETE FROM t WHERE id = %s' % thing_id)\n"
        "    while True:\n"
        "        pass\n"
        "    for row in payload.get('rows'):\n"
        "        print(row)\n",
        encoding="utf-8",
    )
    tree = _parse(bad)
    assert _sql_interpolation(tree), "interpolated SQL was not detected"
    assert _credential_logging(tree, bad.read_text(encoding="utf-8")), (
        "credential logging was not detected"
    )
    assert _unbounded_loops(tree), "an unbounded loop was not detected"
    assert _unbounded_payloads(tree), "an unbounded payload iteration was not detected"
    routes = _routes_of(tree)
    assert routes and not _route_is_authenticated(routes[0], tree), (
        "an unauthenticated route was not detected"
    )
