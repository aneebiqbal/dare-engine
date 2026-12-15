# Cycle 9 — licence notices for the packaged application

The repository's own licence is **unchanged** pending owner decision. The
bundled runtimes and libraries carry their own obligations; their notices ship
inside the application bundle.

## Bundled components and notices

| Component | Licence | Notice location in bundle |
| --- | --- | --- |
| Python 3.14.6 | PSF-2.0 | `runtime/python/LICENSE` (inside the extracted runtime; archive `runtime-python.tar.gz`) — CPython ships one licence file, there is no separate COPYRIGHT |
| PostgreSQL 17.12 | PostgreSQL Licence | `runtime/postgres/COPYRIGHT`, `HISTORY` (`runtime-postgres.tar.gz`) |
| FFmpeg 7.1.1 | LGPL-2.1-or-later, with GPL-2.0 component enablement (`--enable-gpl`, libx264/libx265) | `runtime/ffmpeg/LICENSE.md`, `COPYING.GPLv2`, `COPYING.GPLv3`, `COPYING.LGPLv2.1`, `COPYING.LGPLv3`, `SOURCE_OFFER.md` (`runtime-ffmpeg.tar.gz`) |
| Node.js 24.15.0 | MIT | `node/LICENSE` (resource `node/`) |
| Noto Naskh Arabic | SIL Open Font License 1.1 | `worker/clip/fonts/OFL.txt` inside `Resources/app/worker/clip/fonts/` |
| Homebrew runtime libraries (gettext, zstd, lz4, OpenSSL, Kerberos, ICU; x264/x265/libvpx/SVT-AV1/SDL2) | respective upstream licences (MIT/BSD/Apache/LGPL/GPL/ICU) | shipped within the FFmpeg/PostgreSQL bundles |

Python package licences are enumerated in `docs/cycle-9-SBOM.md`; the concrete
notices are inside each wheel under `runtime/pysite/**/licenses/`.

## Obligations

- FFmpeg: LGPL requires the library be replaceable by the user and that GPL
  component choices remain documented; the source offer ships as
  `runtime/ffmpeg/SOURCE_OFFER.md` alongside the licence texts, and
  `scripts/build-ffmpeg-runtime.sh` refuses to finish without them.
- Python: the PSF grant ships as `runtime/python/LICENSE`; the macOS `.pkg`
  carries no licence text, so the build fetches it from the pinned source tag.
- Node: the MIT licence ships as `runtime/node/LICENSE`.
- `scripts/check_licenses.py` fails when a packaged runtime is missing any of
  these notices, so CI cannot ship a bundle whose docs claim notices the
  artefact does not contain.
- Fonts: OFL permits bundling with the licence text included (done).
- No model weights are bundled. Voice models are downloaded only on explicit
  user action from an immutable pinned revision with SHA-256 verification
  (`worker/worker_app/voice.py`).
- No third-party footage is bundled; test fixtures stay out of release
  artifacts.

## Repository status

No repository licence change has been made. Public release still requires an
owner-approved licence choice and inclusion of this notice set.
