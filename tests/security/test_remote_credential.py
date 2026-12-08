"""Remote configuration must not embed a credential.

Mission 004 found a live GitHub PAT in ``remote.origin.url``. Git then sends it
on every fetch and push, and ``git remote -v`` leaks it into logs, screenshots
and CI diagnostics. A token belongs in the OS keychain (an approved credential
helper), never in the URL. This fails if any configured remote carries a
token-like userinfo component; a plain account name (``aneebiqbal@``) is not a
credential and stays allowed.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# A credential, not a username: GitHub PATs (classic and fine-grained), Slack,
# AWS keys and private-key headers.
_TOKEN = re.compile(
    r"(ghp_[A-Za-z0-9]{10,}|github_pat_[A-Za-z0-9_]{10,}|xox[baprs]-|"
    r"AKIA[0-9A-Z]{12,}|-----BEGIN)",
    re.IGNORECASE,
)


def _remotes() -> list[str]:
    try:
        out = subprocess.run(
            ["git", "remote", "-v"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if out.returncode != 0:
        return []
    return [line for line in out.stdout.splitlines() if line.strip()]


def test_no_remote_url_embeds_a_credential() -> None:
    remotes = _remotes()
    assert remotes, "expected at least one configured git remote"
    offenders = [line for line in remotes if _TOKEN.search(line)]
    assert not offenders, (
        "a git remote URL embeds a credential; move it to the OS keychain with "
        "`git credential approve` and set a clean URL: "
        f"{[re.sub(r'//[^@/]*@', '//***@', line) for line in offenders]}"
    )
