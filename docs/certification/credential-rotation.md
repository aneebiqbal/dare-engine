# Credential rotation (required)

Date: 2026-12-04. Found during the deployment audit.

## What was exposed

The `origin` git remote URL in `.git/config` embedded a GitHub personal access
token (`https://<token>@github.com/...`). It was visible to anyone who could read
the repository directory, and it may appear in shell history and agent
transcripts.

It has been removed without printing it:

```sh
git remote set-url origin https://github.com/aneebiqbal/dare-engine.git
git remote -v   # confirm no '@' between '://' and 'github.com'
```

## Required rotation (owner action — not done automatically)

1. Revoke the exposed token at <https://github.com/settings/tokens>.
2. Create a replacement with the minimum scopes (`repo` for the private repo).
3. Do not put it in the remote URL. This machine already has a credential
   helper configured (`git config --get credential.helper` →
   `!gh auth git-credential`); authenticate with `gh auth login`, or set a
   helper of your choice.
4. Confirm `git push` works and `git remote -v` still shows a clean URL.

## Other secrets

- The production VPS (`deploy@162.35.45.37`, `~/apps/dare-engine`) also had an
  embedded GitHub token in its `origin` URL. It was removed the same way and was
  already rejected by GitHub. Rotate it too; the server no longer needs a remote
  token because deploys upload the tracked tree (see `scripts/deploy-vps.sh`) or
  a git bundle.
- `.env` (all provider keys, session secret, database URLs) is gitignored and
  untracked. Verify with `git check-ignore .env` and `git status`.
- The research provider keys are deployment secrets. Rotate them in their
  dashboards if they were ever committed or shared; the current values are only
  in `.env` and the running container environment.
- Stored integration keys in the database are encrypted with `SESSION_SECRET`.
  Rotating `SESSION_SECRET` makes every stored key unreadable; re-enter them on
  the admin setup page afterwards.
