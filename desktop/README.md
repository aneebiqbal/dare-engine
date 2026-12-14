# Clipdesk — desktop app

A Tauri shell around the same web app. It opens the app in a native window and
adds the two things a browser cannot do: start the local stack and record the
screen. See `docs/desktop-app.md`.

```sh
npm install
npm run tauri build
# desktop/src-tauri/target/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg
```

For the self-contained build (bundled Node, Python, PostgreSQL and FFmpeg), run
`scripts/package-desktop.sh` from the repository root instead.

`icon-src.png` is the source for `src-tauri/icons` (already committed). Regenerate
with `npx tauri icon icon-src.png`.

Environment:

- `CLIPDESK_APP_URL` — the URL the window opens (default `http://127.0.0.1:3100/desktop`).
- `CLIPDESK_HOME` — where `docker compose up` runs (default: the repo).
