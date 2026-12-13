# Mission 018 upstream notices

Clipdesk remains MIT. The following permissive components are used or adapted.

## Glide — MIT OR Apache-2.0

Copyright (c) 2026 Glide contributors

`api/app/studio_core.py` is a Python adaptation of Glide `studio-core`
(`camera.rs`, `cursor.rs`, `easing.rs`, `geometry.rs`, `layout.rs`,
`preview.rs`). The full licence texts are in `LICENSES/GLIDE-LICENSE-MIT` and
`LICENSES/GLIDE-LICENSE-APACHE`. Glide bundles no FFmpeg; Clipdesk continues to
use the system FFmpeg.

## OpenScreen — MIT

Copyright (c) 2025 Siddharth Vaddem; Copyright (c) 2025-2026 OpenScreen
contributors

Recorded here as the planned source for the macOS ScreenCaptureKit capture and
cursor-telemetry helper. No OpenScreen code is imported yet; if it is, the
notice and licence must travel with the binary. See
`LICENSES/OPENSCREEN-LICENSE-MIT`.

## Capturia — MIT

Copyright (c) 2025-2026 MinhOmega and Capturia contributors, with the upstream
OpenScreen notice. Compared and not selected. See
`LICENSES/CAPTURIA-LICENSE-MIT`.

## Not used

Recordly and clip-agent are AGPL-3.0. They are behavioural references only; no
source, asset, schema or binary is incorporated. Do not import them.
