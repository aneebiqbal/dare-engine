# Mac worker — start, pair, recover

Inference runs on the creator's Mac through `local/worker_client.py`. The cloud
API only orchestrates. Creators should not need three terminals every session.

## Why the worker was inactive (2026-12-05)

The LaunchAgent was loaded with `KeepAlive=true`, but the stored token was
**expired/revoked**. The client exited with code 1 every few seconds (280 runs),
so the Mac looked "connected" historically while doing zero model work.

Fix shipped:

- Auth rejection now exits **78** with a clear re-pair message.
- LaunchAgent example uses `KeepAlive.SuccessfulExit=false` so config exits do
  not crash-loop.
- `scripts/worker-status.sh` and `scripts/install-worker-launchd.sh`.

## Pair (required once per API)

1. Sign in to Clipdesk → **Settings → Devices**.
2. Create a connect code for this computer.
3. Redeem (never paste tokens into chat logs):

```bash
.venv/bin/python local/worker_client.py connect \
  --api http://127.0.0.1:8000 \
  --code <ONE_TIME_CODE>
```

For the production API, use that base URL instead. Prefer pairing to one API
profile at a time (`DEPLOYMENT_ID` must match).

## Auto-start on login

```bash
make worker-install          # or: CLIPDESK_API=https://… scripts/install-worker-launchd.sh
make worker-status
```

Logs: `~/Library/Logs/Clipdesk/worker.log` and `worker.err.log`.

## Foreground run

```bash
make worker-run
```

## Security

- Token files live under `~/.clipdesk/` mode `0600`. Never commit them.
- Rotate GitHub PATs separately; they must not appear in `git remote -v`.
- Do not point an old worker at a mismatched deployment without checking
  `/healthz/version` and `WORKER_MIN_CLIENT_VERSION`.
