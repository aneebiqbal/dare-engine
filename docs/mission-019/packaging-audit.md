# Clipdesk macOS desktop package — size audit (mission-019)

Read-only audit. No builds, package scripts, or ffmpeg were run. All sizes are
from `du -sk` (KiB), `stat -f %z` (bytes), `hdiutil imageinfo`, and
`tar -tzvf` on 2026-12-14. "MiB" = 1024×1024 bytes.

Mount note: `Clipdesk_0.1.0_aarch64.dmg` was **already attached read-only** at
`/private/tmp/cdmg` (device `/dev/disk8s1`, `-r--r-----`) before this audit; a
fresh `hdiutil attach` therefore failed with `Resource busy`. Measurements were
taken from that pre-existing read-only mount. It was left attached (not created
by this audit, so not detached).

---

## 0. Rebuild addendum (2026-12-14, later this mission)

The FFmpeg runtime was replaced and the package rebuilt. The size tables below
describe the **older** ffmpeg 9.1 build; the deltas are:

| Item | Old (ffmpeg 9.1 bottle) | New (source build 7.1.1) |
|---|---|---|
| DMG | 315,610,503 B (301.0 MiB) | **299,907,587 B (286.0 MiB)** |
| `Clipdesk.app` inside | 433.9 MiB | ~419 MiB |
| `runtime-ffmpeg.tar.gz` | 30,376 KiB (29.7 MiB) | **15,290,816 B (14.6 MiB)** |
| `ffmpeg/` extracted | 78,104 KiB (76.3 MiB) | **35 MiB** |
| ffmpeg dylibs | 34 | 34 (different set) |
| Text filters | none (`drawtext`/`subtitles`/`ass` absent) | **all present** |

The new FFmpeg is built from source by `scripts/build-ffmpeg-runtime.sh`
(version 7.1.1, SHA-256 pinned), enabling only libx264, libx265, libvpx,
libopus, libdav1d, libass, freetype, fontconfig, harfbuzz and fribidi. Its
largest members are `libavcodec.61.19.101.dylib`, `libx265.215.dylib`,
`libavfilter.10.4.100.dylib`, `libavformat.61.7.100.dylib`, `libvpx.11.dylib`,
`libharfbuzz.0.dylib`, `libx264.164.dylib` and `libdav1d.7.dylib`.

Final artifact identity:

| Item | Value |
| --- | --- |
| DMG | `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg` |
| Size | 299,907,587 B (286.01 MiB) |
| `hdiutil verify` | **VALID** |
| SHA-256 | `82e72fdf868ed1b894b7b67fb85e6f9a81c9a745e0aaa02aaff20d93e7c0d72a` |
| Bundle id / version | `com.clipdesk.missions` / `0.1.0` |
| Signature | `adhoc` (TeamIdentifier not set) — unsigned, not notarised |

---

## 1. The DMG

| Item | Value |
|---|---|
| File | `desktop/src-tauri/target/aarch64-apple-darwin/release/bundle/dmg/Clipdesk_0.1.0_aarch64.dmg` |
| File size | **315,610,503 B = 301.0 MiB** |
| UDIF format | read-only compressed (zlib), CRC32 |
| UDIF total bytes | 502,307,328 B (479.1 MiB) |
| UDIF non-empty bytes | 457,447,424 B (436.3 MiB) |
| UDIF encoded bytes | 315,575,949 B (301.0 MiB) |
| Compression ratio | 0.690 |
| Volume used | 446,056 KiB (435.6 MiB) |
| **`Clipdesk.app` inside** | **455,004,160 B = 433.9 MiB** (`du -sk` 444,340 KiB) |

Top-level of the mounted volume: `Clipdesk.app/`, `Applications -> /Applications`,
`.VolumeIcon.icns` (12,650 B), `.DS_Store` (6,148 B).

---

## 2. Bundled runtime (`desktop/runtime-dist/`)

Total `runtime-dist` = **1,202,076 KiB = 1,173.9 MiB** (includes the tarballs
plus the already-extracted `runtime/` tree and `web-standalone/`).

| Path | Size | Notes |
|---|---|---|
| `runtime/` | 883,312 KiB (862.6 MiB) | extracted tree, also packed into the 3 tarballs |
| `runtime-python.tar.gz` | 173,208 KiB (169.1 MiB) | contains `python/` + `pysite/` |
| `runtime-postgres.tar.gz` | 38,232 KiB (37.3 MiB) | contains `postgres/` |
| `runtime-ffmpeg.tar.gz` | 30,376 KiB (29.7 MiB) | contains `ffmpeg/` |
| `web-standalone/` | 66,240 KiB (64.7 MiB) | Next.js standalone server |
| `app/` | 10,704 KiB (10.5 MiB) | Python app code |
| `runtime-manifest.json` | 4 KiB | |

### 2.1 Extracted `runtime/` breakdown

| Dir | Size | Largest contents |
|---|---|---|
| `pysite/` | 408,052 KiB (398.5 MiB) | Python site-packages |
| `python/` | 148,544 KiB (145.1 MiB) | python.org 3.14.6 framework |
| `postgres/` | 131,472 KiB (128.4 MiB) | Homebrew postgresql@17 17.12 |
| `node/` | 117,136 KiB (114.4 MiB) | one file: `bin/node` (119,944,608 B) |
| `ffmpeg/` | 78,104 KiB (76.3 MiB) | Homebrew ffmpeg 9.1 |

### 2.2 Tarballs: compressed vs uncompressed

Uncompressed size = sum of member file sizes from `tar -tzvf` (excludes
directory entries and symlink targets).

| Tarball | Compressed | Uncompressed | Entries |
|---|---|---|---|
| `runtime-python.tar.gz` | 169.1 MiB | **508.7 MiB** | 17,399 |
| `runtime-postgres.tar.gz` | 37.3 MiB | **120.3 MiB** | 3,997 |
| `runtime-ffmpeg.tar.gz` | 29.7 MiB | **75.7 MiB** | 323 |

### 2.3 Top 10 largest members per tarball

**runtime-python.tar.gz**

| Size | Member |
|---|---|
| 41.69 MiB | `pysite/onnxruntime/capi/onnxruntime_pybind11_state.so` |
| 33.64 MiB | `pysite/onnxruntime/capi/libonnxruntime.1.32.0.dylib` |
| 19.17 MiB | `pysite/cryptography/hazmat/bindings/_rust.abi3.so` |
| 14.05 MiB | `python/.../Versions/3.14/Python` |
| 12.26 MiB | `pysite/av/.dylibs/libavcodec.62.11.100.dylib` |
| 10.26 MiB | `python/.../lib/libcrypto.3.dylib` |
| 9.56 MiB | `pysite/lxml/etree.cpython-314-darwin.so` |
| 9.17 MiB | `pysite/tokenizers/tokenizers.abi3.so` |
| 8.81 MiB | `pysite/uharfbuzz/_harfbuzz.abi3.so` |
| 7.37 MiB | `pysite/hf_xet/hf_xet.abi3.so` |

**runtime-postgres.tar.gz**

| Size | Member |
|---|---|
| 32.10 MiB | `postgres/lib/libicudata.79.dylib` |
| 8.41 MiB | `postgres/bin/postgres` |
| 4.70 MiB | `postgres/lib/libcrypto.4.dylib` |
| 3.05 MiB | `postgres/lib/libicui18n.79.dylib` |
| 1.80 MiB | `postgres/lib/libicuuc.79.dylib` |
| 1.05 MiB | `postgres/share/locale/ru/LC_MESSAGES/postgres-17.mo` |
| 1.03 MiB | `postgres/share/locale/uk/LC_MESSAGES/postgres-17.mo` |
| 0.96 MiB | `postgres/lib/libssl.4.dylib` |
| 0.95 MiB | `postgres/bin/ecpg` |
| 0.94 MiB | `postgres/share/locale/ka/LC_MESSAGES/postgres-17.mo` |

**runtime-ffmpeg.tar.gz**

| Size | Member |
|---|---|
| 14.04 MiB | `ffmpeg/lib/libavcodec.a` |
| 9.55 MiB | `ffmpeg/lib/libavcodec.63.24.100.dylib` |
| 7.26 MiB | `ffmpeg/lib/libx265.217.dylib` |
| 4.75 MiB | `ffmpeg/lib/libavfilter.a` |
| 4.70 MiB | `ffmpeg/lib/libcrypto.4.dylib` |
| 4.33 MiB | `ffmpeg/lib/libavformat.a` |
| 2.92 MiB | `ffmpeg/lib/libSvtAv1Enc.4.dylib` |
| 2.86 MiB | `ffmpeg/lib/libavfilter.12.8.100.dylib` |
| 2.36 MiB | `ffmpeg/lib/libavformat.63.16.100.dylib` |
| 2.19 MiB | `ffmpeg/share/man/man1/ffmpeg-all.1` |

### 2.4 `pysite/` largest packages

| Package | Size |
|---|---|
| `onnxruntime` | 85.0 MiB |
| `av` | 53.0 MiB |
| `numpy` | 34.4 MiB |
| `fontTools` | 23.4 MiB |
| `botocore` | 23.3 MiB |
| `cryptography` | 21.0 MiB |
| `lxml` | 20.5 MiB |
| `PIL` | 13.0 MiB |
| `psycopg_binary` | 9.7 MiB |
| `tokenizers` | 9.6 MiB |
| `uharfbuzz` | 8.9 MiB |
| `huggingface_hub` | 7.7 MiB |
| `hf_xet` | 7.4 MiB |
| `ctranslate2` | 6.6 MiB |
| `pydantic_core` | 4.7 MiB |
| `uvloop` | 4.4 MiB |

### 2.5 `web-standalone/` breakdown

| Path | Size |
|---|---|
| `node_modules/` | 47 MiB |
| ↳ `next` | 26.6 MiB (26 MiB `dist`, 16 MiB `dist/compiled`) |
| ↳ `@img/sharp-libvips-darwin-arm64` | 15.0 MiB (`libvips-cpp.42.dylib` 14.9 MiB) |
| ↳ `caniuse-lite` | 2.4 MiB |
| ↳ `react-dom` / `react` | 1.7 / 0.1 MiB |
| `.next/` | 10.5 MiB (6.9 MiB `server`, 3.5 MiB `static`) |
| `public/` | 7.4 MiB (landing film: 3.4 + 3.2 MiB `.webm`) |
| `lib/mock.ts`, `server.js`, `releases/`, `package.json` | < 50 MiB total |

---

## 3. Tauri app bundle (`Clipdesk.app`)

| Path | Size |
|---|---|
| `Contents/MacOS/clipdesk-missions` | **8,622,880 B (8.2 MiB)** |
| `Contents/Info.plist` | 976 B |
| `Contents/Resources/icon.icns` | 12,650 B |
| `Contents/Resources/app/` | 10 MiB |
| `Contents/Resources/node/bin/node` | **119,944,608 B (114.4 MiB)** |
| `Contents/Resources/runtime-python.tar.gz` | 177,362,776 B (169.1 MiB) |
| `Contents/Resources/runtime-postgres.tar.gz` | 39,149,430 B (37.3 MiB) |
| `Contents/Resources/runtime-ffmpeg.tar.gz` | 31,103,320 B (29.7 MiB) |
| `Contents/Resources/web-standalone/` | 65 MiB |

Largest individual files in the app: the three tarballs, the node binary,
`sharp-libvips` (14.9 MiB), the main binary (8.2 MiB), `capsize-font-metrics.json`
(4.1 MiB), `amphtml-validator/validator_wasm.js` (3.8 MiB), the two landing
`.webm` films (3.4 + 3.2 MiB).

`size -m` shows **no `__DWARF` debug sections** in either `node` or
`clipdesk-missions`; neither is a debug build. The node binary is a single
114.4 MiB Mach-O executable (Node 24.15.0).

---

## 4. Ranked, SAFE size reductions

"Savings" = estimated reduction of the compressed tarball (gzip -9 proxy,
measured by `tar -cf - … | gzip -9 | wc -c`). Because the tarballs are already
gzip streams, the DMG stores them ~1:1, so tarball savings translate ~1:1 to
the DMG. Actual `tar czf` results will differ by a few percent. **Estimates,
not guarantees.**

| # | What | Where | Raw | Est. savings | Safety |
|---|---|---|---|---|---|
| 1 | FFmpeg static libraries (`libavcodec.a`, `libavfilter.a`, `libavformat.a`, `libswscale.a`, `libavutil.a`, `libswresample.a`, `libavdevice.a`) | `runtime/ffmpeg/lib/` | 25.4 MiB | **10.6 MiB** | **Safe** — never dlopen'd; CLI uses the `.dylib` siblings |
| 2 | FFmpeg man pages | `runtime/ffmpeg/share/man/` | 7.8 MiB | **1.9 MiB** | **Safe** |
| 3 | FFmpeg C headers | `runtime/ffmpeg/include/` | 1.6 MiB | **0.3 MiB** | **Safe** |
| 4 | CPython test suite | `python/.../lib/python3.14/test/` | 35.9 MiB | **6.7 MiB** | **Safe** |
| 5 | CPython stdlib `.pyc` (614 files) | `python/…/**/__pycache__` | 10.8 MiB | **4.2 MiB** | **Safe**, but first launch recompiles |
| 6 | site-packages `.pyc` (3,129 files) | `pysite/**/__pycache__` | 54.0 MiB | **19.0 MiB** | **Safe**, but first launch recompiles |
| 7 | app `.pyc` (134 files) | `app/api/app/__pycache__` | 4.8 MiB | **2.0 MiB** | **Safe**, but first launch recompiles |
| 8 | PostgreSQL HTML documentation | `runtime/postgres/share/doc/postgresql@17/html/` (1,150 files) | 18.5 MiB | **3.2 MiB** | **Safe** |
| 9 | PostgreSQL C headers | `runtime/postgres/include/` | 8.4 MiB | **1.5 MiB** | **Safe** |
| 10 | PostgreSQL man pages | `runtime/postgres/share/man/` | 2.7 MiB | **0.5 MiB** | **Safe** |
| 11 | CPython docs + man | `python/.../share/` | 4.7 MiB | **0.9 MiB** | **Safe** |
| 12 | CPython headers | `python/.../include/` | 2.6 MiB | **0.4 MiB** | **Safe** |
| 13 | `pip` + `ensurepip` (bundled wheels) | `python/.../lib/python3.14/site-packages/` + `ensurepip/` | 14.7 MiB | **5.4 MiB** | **Safe** — no `pip`/`ensurepip` call anywhere in `app/` |
| 14 | Tcl/Tk frameworks | `python/.../Frameworks/{Tcl,Tk}.framework` | 14.0 MiB | **4.4 MiB** | **Safe** — no `tkinter` import in `app/` |
| 15 | `idlelib` | `python/.../lib/python3.14/idlelib/` | 1.9 MiB | **0.5 MiB** | **Safe** |
| 16 | Unneeded PostgreSQL client binaries (`ecpg`, `pg_upgrade`, `pgbench`, `pg_amcheck`, `pg_basebackup`, `pg_dumpall`, `pg_receivewal`, `pg_recvlogical`, `pg_resetwal`, `pg_rewind`, `pg_verifybackup`, `pg_waldump`, `pg_walsummary`, `pg_test_fsync`, `pg_test_timing`, `oid2name`, `pg_checksums`, `pg_controldata`, `pg_archivecleanup`, `pg_combinebackup`, `pg_createsubscriber`, `vacuumlo`, …) | `runtime/postgres/bin/` | ~3.4 MiB | **~1.0 MiB** | **Probably safe** — `package-desktop.sh` uses only `postgres`, `initdb`, `pg_ctl`, `createdb`, `psql`, `pg_isready` (plus `pg_dump`/`pg_restore` are reasonable to keep) |
| 17 | Unneeded FFmpeg tools (`ffplay`, `aviocat`, `crypto_bench`, `enc_recon_frame_test`, `enum_options`, `ffescape`, `ffeval`, `ffhash`, `fourcc2pixfmt`, `graph2dot`, `ismindex`, `pktdumper`, `probetest`, `qt-faststart`, `scale_slice_test`, `seek_print`, `sidxindex`, `trasher`, `uncoded_frame`, `venc_data_dump`) | `runtime/ffmpeg/bin/` | ~1.7 MiB | **~0.2 MiB** | **Probably safe** — app calls only `ffmpeg`/`ffprobe` |
| 18 | `protobuf` (`pysite/google/`) + `flatbuffers` | `pysite/` | 3.2 MiB | **0.8 MiB** | **Safe only if `onnxruntime` is removed** (only consumer) |

**Safe subtotal (items 1–17): ≈ 62.7 MiB** off the DMG (301 → ~238 MiB).
Item 18 adds 0.8 MiB only in combination with the onnxruntime decision below.

Notes on safety:

- The app extracts the runtime tarballs into the per-user data directory on
  first launch (`scripts/package-desktop.sh` §7 comment). Nothing in the
  extracted tree is compiled or linked against the removed build artifacts.
- `.pyc` removal is functionally safe but shifts cost to first launch: Python
  recompiles the source. Keep this trade-off in mind for a networked/first-run
  experience.
- `pip`/`ensurepip`: `grep` of `app/` finds no `pip`/`ensurepip` usage, and the
  pinned requirements do not include pip. Safe.
- Tcl/Tk: no `tkinter` import in `app/`. The Python framework's `tkinter`
  stdlib module (320 KiB) would fail if used, but it is not used.

---

## 5. Risky / uncertain reductions (do NOT treat as safe)

| What | Size | Est. savings | Why uncertain / risky |
|---|---|---|---|
| **`onnxruntime` 1.32.0** | 85.0 MiB | **22.8 MiB** | Declared `Requires-Dist` of `faster-whisper` 1.2.1. It is imported **lazily and only** in `faster_whisper/vad.py:298` (`SileroVADModel.__init__`). The app calls `.transcribe(..., vad_filter=False)` (`worker/clip/transcribe.py:151`), so the VAD path is not exercised; removing it makes VAD fail with a clear `RuntimeError`, not a crash. No app code imports `onnxruntime` directly. **Uncertain**: safe under the current `vad_filter=False` configuration, but it is a declared dependency and a future VAD enable would need it. |
| PostgreSQL locale `.mo` files | 23.6 MiB | 6.5 MiB | Localised server error messages. Removing all but English is possible but changes behaviour for non-English locales; the app does not appear to set `LC_MESSAGES`. **Risky.** |
| Duplicate `libcrypto.4.dylib` + `libssl.4.dylib` between `ffmpeg/lib/` and `postgres/lib/` | 5.9 MiB | ~4 MiB | Byte-identical (sha1 `15a43dec…` / `5a35831e…`). They live in two separate tarballs that extract to separate directories, so both copies ship. Deduplicating needs hardlinks or a shared extraction step. **Medium complexity**, not a simple delete. |
| `onnxruntime/transformers`, `tools`, `quantization` | 9.0 MiB | 2.2 MiB | Only needed for model conversion/quantisation tooling, not inference. Safe if onnxruntime is kept but only `InferenceSession` is used. Uncertain. |
| `node_modules/next/dist/compiled/amphtml-validator/validator_wasm.js` | 3.8 MiB | ~1.5 MiB (DMG) | Only used for AMP validation; probably unused. Next internals — uncertain. |
| `node_modules/caniuse-lite` | 2.4 MiB | ~1 MiB (DMG) | Build-time browserslist data; runtime need unclear. Uncertain. |
| `@img/sharp-libvips-darwin-arm64` | 15.0 MiB | ~6.3 MiB (DMG) | Required by Next image optimisation (`images.unoptimized:false`). **Do not remove.** |
| `runtime-python.tar.gz` pre-gzipped inside a compressed DMG | — | — | The gzip stream is incompressible to the DMG's zlib; this is already near-optimal. Re-tarring uncompressed would likely be *worse* (DMG ratio on the uncompressed parts is ~0.42 vs gzip -9's ~0.33). No action recommended. |

---

## 6. Structural observations

- The three tarballs total **236.1 MiB** of the 301.0 MiB DMG and are already
  gzip-compressed, so the DMG's zlib adds ~nothing to them. The remaining
  ~189 MiB of uncompressed app content (node 114.4, web 65, app 10) compresses
  to ~79 MiB (ratio ~0.42).
- `node` is a single 114.4 MiB executable with no debug sections; there is no
  strip win. Replacing Node with a smaller runtime is out of scope.
- `clipdesk-missions` (8.2 MiB) has no debug sections either.
- `pysite/onnxruntime` (85 MiB) is the largest single package and the largest
  *conditional* win. Everything else in the safe list is small and scattered.
- The Python framework's `test/` suite (36 MiB) and the PostgreSQL HTML docs
  (18 MiB) are pure dead weight at runtime.
- `pysite` and `python` ship ~65 MiB of `.pyc`; removing them is safe but
  trades first-launch latency for ~25 MiB.

---

## 7. Bottom line

- DMG: **301.0 MiB**; `Clipdesk.app`: **433.9 MiB**; runtime tarballs inside:
  **236.1 MiB**.
- Confident, safe reductions: **≈ 62.7 MiB** (DMG → ~238 MiB), dominated by
  the site-packages `.pyc` (19.0), FFmpeg static libs (10.6), CPython test
  suite (6.7), pip/ensurepip (5.4) and Tcl/Tk (4.4).
- Adding the conditional `onnxruntime` removal: **≈ 85.5 MiB** (DMG → ~215 MiB).
- Adding non-English PostgreSQL locales: **≈ 92 MiB** (DMG → ~209 MiB).
- The two landing `.webm` films (6.6 MiB) and the Node binary (114.4 MiB) are
  the largest remaining uncompressed items but are required.

## 8. Uncertainty / not checked

- Savings figures are gzip -9 proxies, not re-packaged measurements.
- I did not verify which PostgreSQL client binaries the running app invokes at
  runtime beyond `package-desktop.sh`'s initdb/pg_ctl/createdb/psql/pg_isready
  smoke test; item 16 is therefore "probably safe".
- I did not execute the app, so "no `tkinter`/`pip`/`onnxruntime` import" is
  based on static grep of `desktop/runtime-dist/app/` only.
- The pre-existing read-only mount at `/private/tmp/cdmg` was used as-is.
