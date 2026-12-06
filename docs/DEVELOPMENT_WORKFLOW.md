# Development workflow

Several agent sessions build Clipdesk at the same time. These rules exist
because the shared checkout produced swept commits (Cursor smart commit staged
every session's edits at once), six uncertified production releases in one
evening, and CI that no main commit passed for two days.

## 1. One worktree per agent

The shared checkout (`~/Desktop/products/clipdesk`) is read-only for commits:
`scripts/git-hooks/pre-commit` refuses a commit there. Install it once per
clone with `scripts/install-git-hooks.sh`.

```sh
git fetch origin
git worktree add ../clipdesk-<agent> -b <agent>/<topic> origin/main
cd ../clipdesk-<agent>
# edit, test
git add <only the files you changed>
git commit
```

Never `git add -A` / `git add .`. The hook also refuses more than 40 staged
files unless `CLIPDESK_LARGE_COMMIT=1` is set deliberately. Unfinished work in
another session's checkout is never staged, stashed, reset or deleted.

IDE settings that commit for you stay off: Cursor `git.enableSmartCommit`
false, `git.confirmSync` true.

## 2. Ports and build directories per worktree

| What | How it stays isolated |
|---|---|
| Acceptance | `scripts/accept_isolated.sh <name>`: own Compose project, database, ports derived from the name |
| API + web dev stack | `scripts/isolated_stack.sh up <name> <port>`: own database and ports; never `:8000`/`:3100` (the shared dev stack) |
| Next.js build | each worktree has its own `web/.next`; never build into the shared checkout |
| Unit tests | `CLIPDESK_TEST_ISOLATE=1`: a private database per run |
| Local model | only the production worker (LaunchAgent) and certification runs may use the large model; a dev stack in `LOCAL_DIRECT` competes with production on the same Mac |

## 3. Ownership

| Lane | Scope | Owner |
|---|---|---|
| Integration and release | `main`, CI, `deploy-*`, production data operations, this ledger | the integration owner named in `docs/TRANSFORMATION_LEDGER.md` |
| Research engine | `intelligence.py` retrieval, `connectors.py`, `knowledge.py`, `research_*` | claimed per task in the ledger |
| Creative and scripts | ideation, `scripts.py`, `script_studio.py`, packages | claimed per task in the ledger |
| Creator UI | `web/app`, `web/components` (design authority: `.claude/skills/clipdesk-ui`) | claimed per task in the ledger |
| Brain and memory | `creative_memory.py`, assistant, My Brain | claimed per task in the ledger |

A change to another lane's API contract is agreed with that lane's owner (a
note in the ledger) before it lands. If the owner does not answer within the
working session, the integration owner decides and records why.

## 4. Getting to production

1. Land on `main` from a worktree branch (rebase, never merge commits).
2. CI runs on every `main` commit and is never cancelled there.
3. `Deploy to VPS` ships a commit only after its CI run passed and only if it
   is still the head of `main`.
4. `scripts/deploy-release.sh` (manual, web only) refuses a commit without a
   successful CI run. `DEPLOY_UNCERTIFIED_REASON='…'` is the emergency
   override; the reason is written into the release directory.
5. After every release the integration owner verifies the running identity on
   the host (`current-web` release and `GET /healthz/runtime`) and records it.

Only the integration owner deploys. Other sessions hand over a green branch.
