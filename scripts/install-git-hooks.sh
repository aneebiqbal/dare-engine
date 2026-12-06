#!/usr/bin/env bash
# Install the tracked git hooks into the repository's common hooks directory,
# so every worktree of this clone runs them.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
HOOKS="$(cd "$(git -C "$ROOT" rev-parse --git-common-dir)" && pwd)/hooks"
install -m 755 "$ROOT/scripts/git-hooks/pre-commit" "$HOOKS/pre-commit"
echo "installed pre-commit into $HOOKS"
