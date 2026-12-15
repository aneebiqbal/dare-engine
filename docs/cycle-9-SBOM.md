# Cycle 9 — software bill of materials

Generated from `desktop/runtime-dist` and the repository manifests.

## Bundled native runtimes

| Component | Version | Source | Licence |
| --- | --- | --- | --- |
| node | 24.15.0 | nodejs.org | MIT |
| python | 3.14.6 | python.org | PSF-2.0 |
| postgresql | 17.12 | Homebrew bottle (PostgreSQL) | PostgreSQL |
| ffmpeg | 7.1.1 | source build (minimal: libass, freetype, x264, x265, vpx, opus, dav1d) | LGPL-2.1-or-later / GPL-2.0 components |

## Python packages bundled in `runtime/pysite`

| Package | Version | Licence | Origin |
| --- | --- | --- | --- |
| PyYAML | 6.0.2 | MIT | pysite |
| annotated-types | 0.8.0 | MIT License | pysite |
| anyio | 4.16.0 | see package metadata | pysite |
| argon2-cffi | 23.1.0 | MIT License | pysite |
| argon2-cffi-bindings | 26.2.0 | see package metadata | pysite |
| attrs | 26.1.0 | see package metadata | pysite |
| av | 16.1.0 | see package metadata | pysite |
| boto3 | 1.44.4 | Apache-2.0 | pysite |
| botocore | 1.44.4 | Apache-2.0 | pysite |
| cffi | 2.1.1 | see package metadata | pysite |
| click | 8.5.1 | see package metadata | pysite |
| cryptography | 44.0.0 | Apache-2.0 OR BSD-3-Clause | pysite |
| ctranslate2 | 4.9.0 | MIT | pysite |
| fastapi | 0.115.6 | MIT License | pysite |
| faster-whisper | 1.2.1 | MIT | pysite |
| filelock | 4.2.10 | see package metadata | pysite |
| flatbuffers | 25.12.19 | Apache 2.0 | pysite |
| fsspec | 2026.9.0 | see package metadata | pysite |
| greenlet | 3.5.6 | see package metadata | pysite |
| h11 | 0.16.0 | MIT | pysite |
| hf-xet | 1.8.0 | Apache Software License | pysite |
| httpcore2 | 2.16.2 | BSD License | pysite |
| httpx2 | 2.16.2 | BSD License | pysite |
| huggingface_hub | 2.4.0 | Apache-2.0 | pysite |
| idna | 3.20 | see package metadata | pysite |
| iniconfig | 2.3.1 | see package metadata | pysite |
| jmespath | 1.1.0 | MIT | pysite |
| jsonschema | 4.23.0 | MIT | pysite |
| jsonschema-specifications | 2025.9.1 | see package metadata | pysite |
| msgpack | 1.2.4 | see package metadata | pysite |
| numpy | 2.5.5 | see package metadata | pysite |
| onnxruntime | 1.32.0 | MIT License | pysite |
| packaging | 26.3 | see package metadata | pysite |
| pip | 26.3 | see package metadata | pysite |
| playwright | 1.65.2 | see package metadata | pysite |
| pluggy | 1.7.0 | MIT | pysite |
| protobuf | 7.36.2 | 3-Clause BSD License | pysite |
| psycopg | 3.3.9 | see package metadata | pysite |
| psycopg-binary | 3.3.9 | see package metadata | pysite |
| psycopg-pool | 3.3.3 | see package metadata | pysite |
| pycparser | 3.12 | see package metadata | pysite |
| pydantic | 2.14.3 | see package metadata | pysite |
| pydantic-settings | 2.7.1 | MIT License | pysite |
| pydantic_core | 2.50.4 | see package metadata | pysite |
| pytest | 8.3.4 | MIT | pysite |
| python-dateutil | 2.9.0.post0 | Dual License | pysite |
| python-dotenv | 1.2.4 | BSD-3-Clause | pysite |
| python-multipart | 0.0.20 | Apache Software License | pysite |
| referencing | 0.37.0 | see package metadata | pysite |
| rpds-py | 2026.9.1 | see package metadata | pysite |
| s3transfer | 0.19.3 | Apache License 2.0 | pysite |
| simpleobsws | 1.4.3 | MIT License | pysite |
| six | 1.17.0 | MIT | pysite |
| starlette | 0.41.3 | BSD-3-Clause | pysite |
| tokenizers | 0.23.3 | Apache Software License | pysite |
| tqdm | 4.70.1 | MPL-2.0 AND MIT | pysite |
| truststore | 0.10.5 | see package metadata | pysite |
| typing-inspection | 0.4.5 | see package metadata | pysite |
| typing_extensions | 4.16.0 | see package metadata | pysite |
| urllib3 | 2.8.0 | see package metadata | pysite |
| uvicorn | 0.54.0 | see package metadata | pysite |
| websockets | 17.4 | see package metadata | pysite |

## Rust crates

| Crate | Version | Source |
| --- | --- | --- |
| adler2 | 2.0.1 | registry+https://github.com/rust-lang/crates.io-index sha256:320119579fca |
| aho-corasick | 1.1.5 | registry+https://github.com/rust-lang/crates.io-index sha256:c982642fa9e8 |
| alloc-no-stdlib | 3.0.0 | registry+https://github.com/rust-lang/crates.io-index sha256:c2fb6cfd47bf |
| alloc-stdlib | 0.3.0 | registry+https://github.com/rust-lang/crates.io-index sha256:0b5c18657803 |
| android_system_properties | 0.1.6 | registry+https://github.com/rust-lang/crates.io-index sha256:ae221649c997 |
| anyhow | 1.0.104 | registry+https://github.com/rust-lang/crates.io-index sha256:330a5ed07fa5 |
| atk | 0.18.2 | registry+https://github.com/rust-lang/crates.io-index sha256:241b62121307 |
| atk-sys | 0.18.2 | registry+https://github.com/rust-lang/crates.io-index sha256:c5e48b684b0c |
| atomic-waker | 1.1.2 | registry+https://github.com/rust-lang/crates.io-index sha256:1505bd5d3d11 |
| autocfg | 1.5.1 | registry+https://github.com/rust-lang/crates.io-index sha256:f2032f911046 |
| base64 | 0.21.7 | registry+https://github.com/rust-lang/crates.io-index sha256:9d297deb1925 |
| base64 | 0.22.1 | registry+https://github.com/rust-lang/crates.io-index sha256:72b3254f1625 |
| base64 | 0.23.1 | registry+https://github.com/rust-lang/crates.io-index sha256:ac07cdecf990 |
| bit-set | 0.11.1 | registry+https://github.com/rust-lang/crates.io-index sha256:56d87354e422 |
| bit-set | 0.8.0 | registry+https://github.com/rust-lang/crates.io-index sha256:08807e080ed7 |
| bit-vec | 0.10.2 | registry+https://github.com/rust-lang/crates.io-index sha256:72503af1e72b |
| bit-vec | 0.8.0 | registry+https://github.com/rust-lang/crates.io-index sha256:5e764a1d40d5 |
| bitflags | 1.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:bef38d45163c |
| bitflags | 2.13.2 | registry+https://github.com/rust-lang/crates.io-index sha256:3ded4057c258 |
| block-buffer | 0.10.4 | registry+https://github.com/rust-lang/crates.io-index sha256:3078c7629b62 |
| block-buffer | 0.12.1 | registry+https://github.com/rust-lang/crates.io-index sha256:d2f6c7dbe95a |
| block2 | 0.6.2 | registry+https://github.com/rust-lang/crates.io-index sha256:cdeb9d870516 |
| brotli | 9.1.3 | registry+https://github.com/rust-lang/crates.io-index sha256:9071f285ed78 |
| brotli-decompressor | 6.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:cc031cd87c65 |
| bs58 | 0.5.1 | registry+https://github.com/rust-lang/crates.io-index sha256:bf88ba1141d1 |
| bumpalo | 3.20.4 | registry+https://github.com/rust-lang/crates.io-index sha256:87a0cf66fd1e |
| bytemuck | 1.25.2 | registry+https://github.com/rust-lang/crates.io-index sha256:95832e849adf |
| byteorder | 1.5.0 | registry+https://github.com/rust-lang/crates.io-index sha256:1fd0f2584146 |
| bytes | 1.12.2 | registry+https://github.com/rust-lang/crates.io-index sha256:776dfebd015e |
| cairo-rs | 0.18.5 | registry+https://github.com/rust-lang/crates.io-index sha256:8ca26ef01594 |
| cairo-sys-rs | 0.18.2 | registry+https://github.com/rust-lang/crates.io-index sha256:685c9fa8e590 |
| camino | 1.2.6 | registry+https://github.com/rust-lang/crates.io-index sha256:bbbad30e4b4c |
| cargo-platform | 0.1.9 | registry+https://github.com/rust-lang/crates.io-index sha256:e35af189006b |
| cargo_metadata | 0.19.2 | registry+https://github.com/rust-lang/crates.io-index sha256:dd5eb614ed4c |
| cargo_toml | 1.0.1 | registry+https://github.com/rust-lang/crates.io-index sha256:82f4b26e751e |
| cc | 1.11.3 | registry+https://github.com/rust-lang/crates.io-index sha256:02f0e023adb3 |
| cesu8 | 1.1.0 | registry+https://github.com/rust-lang/crates.io-index sha256:6d43a04d8753 |
| cfb | 0.14.0 | registry+https://github.com/rust-lang/crates.io-index sha256:a347dcabdae9 |
| cfg-expr | 0.15.8 | registry+https://github.com/rust-lang/crates.io-index sha256:d067ad48b865 |
| cfg-if | 1.0.5 | registry+https://github.com/rust-lang/crates.io-index sha256:4e7648175b45 |
| chrono | 0.4.45 | registry+https://github.com/rust-lang/crates.io-index sha256:1aa79e62e769 |
| clipdesk-missions | 0.1.0 | local |
| combine | 4.6.9 | registry+https://github.com/rust-lang/crates.io-index sha256:4356eba69764 |
| const-oid | 0.10.3 | registry+https://github.com/rust-lang/crates.io-index sha256:be95d4a88435 |
| cookie | 0.18.2 | registry+https://github.com/rust-lang/crates.io-index sha256:1a373e360269 |
| core-foundation | 0.10.1 | registry+https://github.com/rust-lang/crates.io-index sha256:b2a6cd9ae233 |
| core-foundation-sys | 0.8.7 | registry+https://github.com/rust-lang/crates.io-index sha256:773648b94d0e |
| core-graphics | 0.25.0 | registry+https://github.com/rust-lang/crates.io-index sha256:064badf302c3 |
| core-graphics-types | 0.2.0 | registry+https://github.com/rust-lang/crates.io-index sha256:3d44a101f213 |
| cpufeatures | 0.2.17 | registry+https://github.com/rust-lang/crates.io-index sha256:59ed5838eebb |
| cpufeatures | 0.3.1 | registry+https://github.com/rust-lang/crates.io-index sha256:5ca28b0ae311 |
| crc32fast | 1.5.5 | registry+https://github.com/rust-lang/crates.io-index sha256:2b929dd2a135 |
| crossbeam-channel | 0.5.17 | registry+https://github.com/rust-lang/crates.io-index sha256:98b0cc327b5b |
| crossbeam-utils | 0.8.23 | registry+https://github.com/rust-lang/crates.io-index sha256:a31eee39ddde |
| crypto-common | 0.1.7 | registry+https://github.com/rust-lang/crates.io-index sha256:78c8292055d1 |
| crypto-common | 0.2.2 | registry+https://github.com/rust-lang/crates.io-index sha256:ce6e4c961d6c |
| cssparser | 0.37.0 | registry+https://github.com/rust-lang/crates.io-index sha256:8c9cdaae01d5 |
| cssparser | 0.38.0 | registry+https://github.com/rust-lang/crates.io-index sha256:11119743ad11 |
| cssparser-macros | 0.7.1 | registry+https://github.com/rust-lang/crates.io-index sha256:d045de693cb7 |
| ctor | 1.0.14 | registry+https://github.com/rust-lang/crates.io-index sha256:ea691ed9f364 |
| darling | 0.24.1 | registry+https://github.com/rust-lang/crates.io-index sha256:ed17f5901b66 |
| darling_core | 0.24.1 | registry+https://github.com/rust-lang/crates.io-index sha256:6837e2cf7485 |
| darling_macro | 0.24.1 | registry+https://github.com/rust-lang/crates.io-index sha256:2ac7135c3ef0 |
| dbus | 0.9.12 | registry+https://github.com/rust-lang/crates.io-index sha256:3ab69f03cc8c |
| deranged | 0.5.9 | registry+https://github.com/rust-lang/crates.io-index sha256:9e9de72ce2ad |
| derive_more | 2.1.1 | registry+https://github.com/rust-lang/crates.io-index sha256:d751e9e49156 |
| derive_more-impl | 2.1.1 | registry+https://github.com/rust-lang/crates.io-index sha256:799a97264921 |
| digest | 0.10.7 | registry+https://github.com/rust-lang/crates.io-index sha256:9ed9a281f7bc |
| digest | 0.11.3 | registry+https://github.com/rust-lang/crates.io-index sha256:f1dd6dbb5841 |
| dirs | 7.0.0 | registry+https://github.com/rust-lang/crates.io-index sha256:8d57d423b3c8 |
| dirs-sys | 0.5.0 | registry+https://github.com/rust-lang/crates.io-index sha256:e01a3366d27e |
| dispatch2 | 0.3.1 | registry+https://github.com/rust-lang/crates.io-index sha256:1e0e367e4e7d |
| displaydoc | 0.2.7 | registry+https://github.com/rust-lang/crates.io-index sha256:c6232dd377dc |
| dlopen2 | 0.8.2 | registry+https://github.com/rust-lang/crates.io-index sha256:5e2c5bd4158e |
| dlopen2_derive | 0.4.3 | registry+https://github.com/rust-lang/crates.io-index sha256:0fbbb7818775 |
| dom_query | 0.28.0 | registry+https://github.com/rust-lang/crates.io-index sha256:fac5fca71e65 |
| dom_query | 0.29.0 | registry+https://github.com/rust-lang/crates.io-index sha256:498c698ac511 |
| dpi | 0.1.2 | registry+https://github.com/rust-lang/crates.io-index sha256:d8b14ccef22f |
| dtoa | 1.0.11 | registry+https://github.com/rust-lang/crates.io-index sha256:4c3cf4824e2d |
| dtoa-short | 0.3.5 | registry+https://github.com/rust-lang/crates.io-index sha256:cd1511a7b6a5 |
| dunce | 1.0.5 | registry+https://github.com/rust-lang/crates.io-index sha256:92773504d58c |
| dyn-clone | 1.0.20 | registry+https://github.com/rust-lang/crates.io-index sha256:d0881ea181b1 |
| embed-resource | 3.0.12 | registry+https://github.com/rust-lang/crates.io-index sha256:6168487b5e7e |
| embed_plist | 1.2.2 | registry+https://github.com/rust-lang/crates.io-index sha256:4ef6b89e5b37 |
| equivalent | 1.0.3 | registry+https://github.com/rust-lang/crates.io-index sha256:00d174d5400e |
| erased-serde | 0.4.11 | registry+https://github.com/rust-lang/crates.io-index sha256:1e59b668157f |
| fastrand | 2.5.0 | registry+https://github.com/rust-lang/crates.io-index sha256:da7c62ceae20 |
| fdeflate | 0.3.7 | registry+https://github.com/rust-lang/crates.io-index sha256:1e6853b52649 |
| field-offset | 0.3.6 | registry+https://github.com/rust-lang/crates.io-index sha256:38e2275cc4e4 |
| find-msvc-tools | 0.1.15 | registry+https://github.com/rust-lang/crates.io-index sha256:1c66915cc539 |
| flate2 | 1.1.11 | registry+https://github.com/rust-lang/crates.io-index sha256:626d4928326b |
| fnv | 1.0.7 | registry+https://github.com/rust-lang/crates.io-index sha256:3f9eec918d3f |
| foldhash | 0.2.0 | registry+https://github.com/rust-lang/crates.io-index sha256:77ce24cb5822 |
| foreign-types | 0.5.0 | registry+https://github.com/rust-lang/crates.io-index sha256:d737d9aa519f |
| foreign-types-macros | 0.2.4 | registry+https://github.com/rust-lang/crates.io-index sha256:ea5190182e69 |
| foreign-types-shared | 0.3.1 | registry+https://github.com/rust-lang/crates.io-index sha256:aa9a19cbb55d |
| form_urlencoded | 1.2.3 | registry+https://github.com/rust-lang/crates.io-index sha256:afa489199eaf |
| futures-channel | 0.3.34 | registry+https://github.com/rust-lang/crates.io-index sha256:b1f9e3d69d39 |
| futures-core | 0.3.34 | registry+https://github.com/rust-lang/crates.io-index sha256:92d699e52224 |
| futures-executor | 0.3.34 | registry+https://github.com/rust-lang/crates.io-index sha256:031b47cf1a3c |
| futures-io | 0.3.34 | registry+https://github.com/rust-lang/crates.io-index sha256:53c0fa8157de |
| futures-macro | 0.3.34 | registry+https://github.com/rust-lang/crates.io-index sha256:9fb9654ba835 |
| futures-sink | 0.3.34 | registry+https://github.com/rust-lang/crates.io-index sha256:1944426bf7d0 |
| futures-task | 0.3.34 | registry+https://github.com/rust-lang/crates.io-index sha256:cd417de3d1d0 |
| futures-util | 0.3.34 | registry+https://github.com/rust-lang/crates.io-index sha256:0d50a92467f8 |
| gdk | 0.18.2 | registry+https://github.com/rust-lang/crates.io-index sha256:d9f245958c62 |
| gdk-pixbuf | 0.18.5 | registry+https://github.com/rust-lang/crates.io-index sha256:50e1f5f1b0bf |
| gdk-pixbuf-sys | 0.18.0 | registry+https://github.com/rust-lang/crates.io-index sha256:3f9839ea644e |
| gdk-sys | 0.18.2 | registry+https://github.com/rust-lang/crates.io-index sha256:5c2d13f38594 |
| gdkwayland-sys | 0.18.2 | registry+https://github.com/rust-lang/crates.io-index sha256:140071d506d2 |
| gdkx11 | 0.18.2 | registry+https://github.com/rust-lang/crates.io-index sha256:3caa00e14351 |
| gdkx11-sys | 0.18.2 | registry+https://github.com/rust-lang/crates.io-index sha256:6e2e7445fe01 |
| generic-array | 0.14.7 | registry+https://github.com/rust-lang/crates.io-index sha256:85649ca51fd7 |
| getrandom | 0.3.4 | registry+https://github.com/rust-lang/crates.io-index sha256:899def5c37c4 |
| getrandom | 0.4.3 | registry+https://github.com/rust-lang/crates.io-index sha256:300e883d756b |
| gio | 0.18.4 | registry+https://github.com/rust-lang/crates.io-index sha256:d4fc8f532f87 |
| gio-sys | 0.18.1 | registry+https://github.com/rust-lang/crates.io-index sha256:37566df850ba |
| glib | 0.18.5 | registry+https://github.com/rust-lang/crates.io-index sha256:233daaf6e83a |
| glib-macros | 0.18.5 | registry+https://github.com/rust-lang/crates.io-index sha256:0bb0228f477c |
| glib-sys | 0.18.1 | registry+https://github.com/rust-lang/crates.io-index sha256:063ce2eb6a8d |
| glob | 0.3.4 | registry+https://github.com/rust-lang/crates.io-index sha256:e4eba85ea1d0 |
| gobject-sys | 0.18.0 | registry+https://github.com/rust-lang/crates.io-index sha256:0850127b514d |
| gtk | 0.18.2 | registry+https://github.com/rust-lang/crates.io-index sha256:fd56fb197bfc |
| gtk-sys | 0.18.2 | registry+https://github.com/rust-lang/crates.io-index sha256:8f29a1c21c59 |
| gtk3-macros | 0.18.2 | registry+https://github.com/rust-lang/crates.io-index sha256:52ff3c5b21f1 |
| hashbrown | 0.12.3 | registry+https://github.com/rust-lang/crates.io-index sha256:8a9ee70c43aa |
| hashbrown | 0.17.2 | registry+https://github.com/rust-lang/crates.io-index sha256:735eaa21a6a5 |
| heck | 0.4.1 | registry+https://github.com/rust-lang/crates.io-index sha256:95505c38b457 |
| heck | 0.5.0 | registry+https://github.com/rust-lang/crates.io-index sha256:2304e00983f8 |
| hex | 0.4.3 | registry+https://github.com/rust-lang/crates.io-index sha256:7f24254aa9a5 |
| html5ever | 0.39.0 | registry+https://github.com/rust-lang/crates.io-index sha256:46a1761807fa |
| html5ever | 0.40.1 | registry+https://github.com/rust-lang/crates.io-index sha256:456a1a377e60 |
| http | 1.5.0 | registry+https://github.com/rust-lang/crates.io-index sha256:918d3568bebf |
| http-body | 1.1.0 | registry+https://github.com/rust-lang/crates.io-index sha256:ca2a8f2913ee |
| http-body-util | 0.1.5 | registry+https://github.com/rust-lang/crates.io-index sha256:23169fe34a5f |
| httparse | 1.10.1 | registry+https://github.com/rust-lang/crates.io-index sha256:6dbf3de79e51 |
| hybrid-array | 0.4.15 | registry+https://github.com/rust-lang/crates.io-index sha256:27f864f10dfb |
| hyper | 1.12.0 | registry+https://github.com/rust-lang/crates.io-index sha256:2c3e324da4c9 |
| hyper-util | 0.1.21 | registry+https://github.com/rust-lang/crates.io-index sha256:ddc03d96684f |
| iana-time-zone | 0.1.65 | registry+https://github.com/rust-lang/crates.io-index sha256:e31bc9ad994b |
| iana-time-zone-haiku | 0.1.2 | registry+https://github.com/rust-lang/crates.io-index sha256:f31827a206f5 |
| ico | 0.6.0 | registry+https://github.com/rust-lang/crates.io-index sha256:d75e94d66081 |
| icu_collections | 2.4.0 | registry+https://github.com/rust-lang/crates.io-index sha256:fe090a42a0d3 |
| icu_locale_core | 2.4.0 | registry+https://github.com/rust-lang/crates.io-index sha256:25d29b57c17c |
| icu_normalizer | 2.4.0 | registry+https://github.com/rust-lang/crates.io-index sha256:404a3b8c486f |
| icu_normalizer_data | 2.4.0 | registry+https://github.com/rust-lang/crates.io-index sha256:20f0088bfb74 |
| icu_properties | 2.4.0 | registry+https://github.com/rust-lang/crates.io-index sha256:2ea83d991c56 |
| icu_properties_data | 2.4.0 | registry+https://github.com/rust-lang/crates.io-index sha256:b98f29af82d0 |
| icu_provider | 2.4.0 | registry+https://github.com/rust-lang/crates.io-index sha256:413099315636 |
| ident_case | 1.0.1 | registry+https://github.com/rust-lang/crates.io-index sha256:b9e0384b6195 |
| idna | 1.1.0 | registry+https://github.com/rust-lang/crates.io-index sha256:3b0875f23caa |
| idna_adapter | 1.2.2 | registry+https://github.com/rust-lang/crates.io-index sha256:cb68373c0d66 |
| indexmap | 1.9.3 | registry+https://github.com/rust-lang/crates.io-index sha256:bd070e393353 |
| indexmap | 2.14.2 | registry+https://github.com/rust-lang/crates.io-index sha256:cc4e190f5d26 |
| infer | 0.22.0 | registry+https://github.com/rust-lang/crates.io-index sha256:f4200d433cbd |
| ipnet | 2.12.2 | registry+https://github.com/rust-lang/crates.io-index sha256:791930b43c0d |
| itoa | 1.0.19 | registry+https://github.com/rust-lang/crates.io-index sha256:3bd1574e617a |
| javascriptcore-rs | 1.1.2 | registry+https://github.com/rust-lang/crates.io-index sha256:ca5671e9ffce |
| javascriptcore-rs-sys | 1.1.1 | registry+https://github.com/rust-lang/crates.io-index sha256:af1be78d14ff |
| jiff | 0.2.46 | registry+https://github.com/rust-lang/crates.io-index sha256:175dc66334db |
| jiff | 1.0.2 | registry+https://github.com/rust-lang/crates.io-index sha256:c5e77cbfb9ff |
| jiff-core | 0.1.8 | registry+https://github.com/rust-lang/crates.io-index sha256:e599b80292e5 |
| jiff-core | 1.0.1 | registry+https://github.com/rust-lang/crates.io-index sha256:b6b46a105a98 |
| jiff-static | 0.2.46 | registry+https://github.com/rust-lang/crates.io-index sha256:c7b1af7547d4 |
| jiff-static | 1.0.2 | registry+https://github.com/rust-lang/crates.io-index sha256:e9067a0b23e5 |
| jiff-tzdb | 0.1.10 | registry+https://github.com/rust-lang/crates.io-index sha256:0980fca2cc27 |
| jiff-tzdb | 1.0.0 | registry+https://github.com/rust-lang/crates.io-index sha256:12e71a1b68a8 |
| jiff-tzdb-platform | 0.1.3 | registry+https://github.com/rust-lang/crates.io-index sha256:875a5a69ac2b |
| jiff-tzdb-platform | 1.0.0 | registry+https://github.com/rust-lang/crates.io-index sha256:dc65b284afcf |
| jni | 0.21.1 | registry+https://github.com/rust-lang/crates.io-index sha256:1a87aa2bb7d2 |
| jni-sys | 0.3.1 | registry+https://github.com/rust-lang/crates.io-index sha256:41a652e1f9b6 |
| jni-sys | 0.4.1 | registry+https://github.com/rust-lang/crates.io-index sha256:c6377a88cb39 |
| jni-sys-macros | 0.4.1 | registry+https://github.com/rust-lang/crates.io-index sha256:38c0b942f458 |
| js-sys | 0.3.107 | registry+https://github.com/rust-lang/crates.io-index sha256:8dc09d215409 |
| json-patch | 4.2.0 | registry+https://github.com/rust-lang/crates.io-index sha256:7421438de105 |
| jsonptr | 0.7.1 | registry+https://github.com/rust-lang/crates.io-index sha256:a5a3cc660ba5 |
| keyboard-types | 0.8.3 | registry+https://github.com/rust-lang/crates.io-index sha256:0fbe853b403a |
| libappindicator | 0.9.0 | registry+https://github.com/rust-lang/crates.io-index sha256:03589b9607c8 |
| libappindicator-sys | 0.9.0 | registry+https://github.com/rust-lang/crates.io-index sha256:6e9ec52138ab |
| libc | 0.2.191 | registry+https://github.com/rust-lang/crates.io-index sha256:65cd87c9a6d6 |
| libdbus-sys | 0.2.7 | registry+https://github.com/rust-lang/crates.io-index sha256:328c4789d422 |
| libloading | 0.7.4 | registry+https://github.com/rust-lang/crates.io-index sha256:b67380fd3b2f |
| libredox | 0.1.25 | registry+https://github.com/rust-lang/crates.io-index sha256:61ff90caf607 |
| link-section | 0.19.4 | registry+https://github.com/rust-lang/crates.io-index sha256:4d9aae57673c |
| litemap | 0.8.3 | registry+https://github.com/rust-lang/crates.io-index sha256:47d9d19d1d6e |
| lock_api | 0.4.14 | registry+https://github.com/rust-lang/crates.io-index sha256:224399e74b87 |
| log | 0.4.35 | registry+https://github.com/rust-lang/crates.io-index sha256:5d15f86d12da |
| markup5ever | 0.39.0 | registry+https://github.com/rust-lang/crates.io-index sha256:7122d987ec5f |
| markup5ever | 0.40.0 | registry+https://github.com/rust-lang/crates.io-index sha256:0ab3dc68ac4a |
| memchr | 2.8.3 | registry+https://github.com/rust-lang/crates.io-index sha256:cf8baf1c55e6 |
| memoffset | 0.9.1 | registry+https://github.com/rust-lang/crates.io-index sha256:488016bfae45 |
| mime | 0.3.18 | registry+https://github.com/rust-lang/crates.io-index sha256:d5848f5a9e81 |
| miniz_oxide | 0.8.9 | registry+https://github.com/rust-lang/crates.io-index sha256:1fa76a2c86f7 |
| miniz_oxide | 0.9.1 | registry+https://github.com/rust-lang/crates.io-index sha256:b63fbc4a5086 |
| mio | 1.2.5 | registry+https://github.com/rust-lang/crates.io-index sha256:20521a903f02 |
| muda | 0.20.0 | registry+https://github.com/rust-lang/crates.io-index sha256:cca139e57da4 |
| ndk | 0.9.0 | registry+https://github.com/rust-lang/crates.io-index sha256:c3f42e7bbe13 |
| ndk-context | 0.1.1 | registry+https://github.com/rust-lang/crates.io-index sha256:27b02d875543 |
| ndk-sys | 0.6.0+11769913 | registry+https://github.com/rust-lang/crates.io-index sha256:ee6cda305166 |
| new_debug_unreachable | 1.0.6 | registry+https://github.com/rust-lang/crates.io-index sha256:650eef8c7114 |
| num-conv | 0.2.2 | registry+https://github.com/rust-lang/crates.io-index sha256:521739c6d2ba |
| num-traits | 0.2.19 | registry+https://github.com/rust-lang/crates.io-index sha256:071dfc062690 |
| num_enum | 0.7.6 | registry+https://github.com/rust-lang/crates.io-index sha256:5d0bca838442 |
| num_enum_derive | 0.7.6 | registry+https://github.com/rust-lang/crates.io-index sha256:680998035259 |
| objc2 | 0.6.5 | registry+https://github.com/rust-lang/crates.io-index sha256:08849bbd4767 |
| objc2-app-kit | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:d49e936b501e |
| objc2-cloud-kit | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:73ad74d880bb |
| objc2-core-data | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:0b402a653efb |
| objc2-core-foundation | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:2a180dd8642f |
| objc2-core-graphics | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:e022c9d06689 |
| objc2-core-image | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:e5d563b38d2b |
| objc2-core-location | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:ca347214e24b |
| objc2-core-text | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:0cde0dfb48d2 |
| objc2-encode | 4.1.0 | registry+https://github.com/rust-lang/crates.io-index sha256:ef25abbcd74f |
| objc2-exception-helper | 0.1.1 | registry+https://github.com/rust-lang/crates.io-index sha256:c7a1c5fbb72d |
| objc2-foundation | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:e3e0adef53c2 |
| objc2-io-surface | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:180788110936 |
| objc2-quartz-core | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:96c1358452b3 |
| objc2-ui-kit | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:d87d638e33c0 |
| objc2-user-notifications | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:9df9128cbbfe |
| objc2-web-kit | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:b2e5aaab980c |
| once_cell | 1.21.4 | registry+https://github.com/rust-lang/crates.io-index sha256:9f7c3e4beb33 |
| option-ext | 0.2.0 | registry+https://github.com/rust-lang/crates.io-index sha256:04744f49eae9 |
| pango | 0.18.3 | registry+https://github.com/rust-lang/crates.io-index sha256:7ca27ec1eb04 |
| pango-sys | 0.18.0 | registry+https://github.com/rust-lang/crates.io-index sha256:436737e391a8 |
| parking_lot | 0.12.5 | registry+https://github.com/rust-lang/crates.io-index sha256:93857453250e |
| parking_lot_core | 0.9.12 | registry+https://github.com/rust-lang/crates.io-index sha256:2621685985a2 |
| percent-encoding | 2.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:9b4f627cb1b2 |
| phf | 0.13.1 | registry+https://github.com/rust-lang/crates.io-index sha256:c1562dc71747 |
| phf | 0.14.0 | registry+https://github.com/rust-lang/crates.io-index sha256:010378780309 |
| phf_codegen | 0.13.1 | registry+https://github.com/rust-lang/crates.io-index sha256:49aa7f9d8042 |
| phf_codegen | 0.14.0 | registry+https://github.com/rust-lang/crates.io-index sha256:41b585a510fb |
| phf_generator | 0.13.1 | registry+https://github.com/rust-lang/crates.io-index sha256:135ace3a761e |
| phf_generator | 0.14.0 | registry+https://github.com/rust-lang/crates.io-index sha256:aeb62e0959d5 |
| phf_macros | 0.13.1 | registry+https://github.com/rust-lang/crates.io-index sha256:812f032b54b1 |
| phf_macros | 0.14.0 | registry+https://github.com/rust-lang/crates.io-index sha256:5fa8d0ca26d4 |
| phf_shared | 0.13.1 | registry+https://github.com/rust-lang/crates.io-index sha256:e57fef6bc598 |
| phf_shared | 0.14.0 | registry+https://github.com/rust-lang/crates.io-index sha256:c6fd9027e2d9 |
| pin-project-lite | 0.2.18 | registry+https://github.com/rust-lang/crates.io-index sha256:c93801571955 |
| pkg-config | 0.3.34 | registry+https://github.com/rust-lang/crates.io-index sha256:f6b464fbc74e |
| plist | 1.10.4 | registry+https://github.com/rust-lang/crates.io-index sha256:d86a77b7d9cd |
| png | 0.18.1 | registry+https://github.com/rust-lang/crates.io-index sha256:60769b8b31b2 |
| portable-atomic | 1.15.0 | registry+https://github.com/rust-lang/crates.io-index sha256:05c8b63e8d96 |
| portable-atomic-util | 0.2.8 | registry+https://github.com/rust-lang/crates.io-index sha256:10ab3eb7f3be |
| potential_utf | 0.1.6 | registry+https://github.com/rust-lang/crates.io-index sha256:d83eb9bc6d8e |
| powerfmt | 0.2.1 | registry+https://github.com/rust-lang/crates.io-index sha256:4a6394b9e965 |
| precomputed-hash | 0.1.1 | registry+https://github.com/rust-lang/crates.io-index sha256:925383efa346 |
| proc-macro-crate | 1.3.1 | registry+https://github.com/rust-lang/crates.io-index sha256:7f4c021e1093 |
| proc-macro-crate | 2.0.2 | registry+https://github.com/rust-lang/crates.io-index sha256:b00f26d34005 |
| proc-macro-crate | 3.5.0 | registry+https://github.com/rust-lang/crates.io-index sha256:e67ba7e9b2b5 |
| proc-macro-error | 1.0.4 | registry+https://github.com/rust-lang/crates.io-index sha256:da25490ff989 |
| proc-macro-error-attr | 1.0.4 | registry+https://github.com/rust-lang/crates.io-index sha256:a1be40180e52 |
| proc-macro2 | 1.0.107 | registry+https://github.com/rust-lang/crates.io-index sha256:985e7ec9bb74 |
| quick-xml | 0.42.0 | registry+https://github.com/rust-lang/crates.io-index sha256:41b1177fdf99 |
| quote | 1.0.47 | registry+https://github.com/rust-lang/crates.io-index sha256:1fbf4db142a4 |
| r-efi | 5.3.0 | registry+https://github.com/rust-lang/crates.io-index sha256:69cdb34c158c |
| r-efi | 6.0.0 | registry+https://github.com/rust-lang/crates.io-index sha256:f8dcc9c7d52a |
| raw-window-handle | 0.6.2 | registry+https://github.com/rust-lang/crates.io-index sha256:20675572f6f2 |
| redox_syscall | 0.5.18 | registry+https://github.com/rust-lang/crates.io-index sha256:ed2bf2547551 |
| redox_users | 0.5.3 | registry+https://github.com/rust-lang/crates.io-index sha256:60dc65c0ff1a |
| ref-cast | 1.0.27 | registry+https://github.com/rust-lang/crates.io-index sha256:7e440fb4e4b4 |
| ref-cast-impl | 1.0.27 | registry+https://github.com/rust-lang/crates.io-index sha256:92ecd8964f84 |
| regex | 1.13.2 | registry+https://github.com/rust-lang/crates.io-index sha256:9807af0e638c |
| regex-automata | 0.4.19 | registry+https://github.com/rust-lang/crates.io-index sha256:41d60ef07df4 |
| regex-syntax | 0.8.12 | registry+https://github.com/rust-lang/crates.io-index sha256:d902046e6a28 |
| reqwest | 0.13.5 | registry+https://github.com/rust-lang/crates.io-index sha256:16a1cfa75cc1 |
| rustc-hash | 2.1.3 | registry+https://github.com/rust-lang/crates.io-index sha256:6b1e7f9a4285 |
| rustc_version | 0.4.1 | registry+https://github.com/rust-lang/crates.io-index sha256:cfcb3a22ef46 |
| rustversion | 1.0.23 | registry+https://github.com/rust-lang/crates.io-index sha256:cf54715a573b |
| same-file | 1.0.6 | registry+https://github.com/rust-lang/crates.io-index sha256:93fc1dc3aaa9 |
| schemars | 0.8.22 | registry+https://github.com/rust-lang/crates.io-index sha256:3fbf2ae1b8bc |
| schemars | 0.9.0 | registry+https://github.com/rust-lang/crates.io-index sha256:4cd191f9397d |
| schemars | 1.2.3 | registry+https://github.com/rust-lang/crates.io-index sha256:ab508826f74a |
| schemars_derive | 0.8.22 | registry+https://github.com/rust-lang/crates.io-index sha256:32e265784ad6 |
| scopeguard | 1.2.0 | registry+https://github.com/rust-lang/crates.io-index sha256:94143f377251 |
| selectors | 0.38.0 | registry+https://github.com/rust-lang/crates.io-index sha256:8adfa1c29891 |
| selectors | 0.41.0 | registry+https://github.com/rust-lang/crates.io-index sha256:8322aebea94a |
| semver | 1.0.28 | registry+https://github.com/rust-lang/crates.io-index sha256:8a7852d02fc8 |
| serde | 1.0.229 | registry+https://github.com/rust-lang/crates.io-index sha256:4148590afeba |
| serde-untagged | 0.1.9 | registry+https://github.com/rust-lang/crates.io-index sha256:f9faf48a4a2d |
| serde_core | 1.0.229 | registry+https://github.com/rust-lang/crates.io-index sha256:67dca2c9c51e |
| serde_derive | 1.0.229 | registry+https://github.com/rust-lang/crates.io-index sha256:e7a5d71263a5 |
| serde_derive_internals | 0.29.1 | registry+https://github.com/rust-lang/crates.io-index sha256:18d26a20a969 |
| serde_json | 1.0.154 | registry+https://github.com/rust-lang/crates.io-index sha256:e7e9cc8b1b85 |
| serde_repr | 0.1.21 | registry+https://github.com/rust-lang/crates.io-index sha256:8d3b1629de25 |
| serde_spanned | 0.6.9 | registry+https://github.com/rust-lang/crates.io-index sha256:bf41e0cfaf72 |
| serde_spanned | 1.1.3 | registry+https://github.com/rust-lang/crates.io-index sha256:9c187e0a3694 |
| serde_with | 3.25.0 | registry+https://github.com/rust-lang/crates.io-index sha256:56cb1ca7c93a |
| serde_with_macros | 3.25.0 | registry+https://github.com/rust-lang/crates.io-index sha256:cff15a7c864b |
| serialize-to-javascript | 0.1.2 | registry+https://github.com/rust-lang/crates.io-index sha256:04f3666a07a1 |
| serialize-to-javascript-impl | 0.1.2 | registry+https://github.com/rust-lang/crates.io-index sha256:772ee033c091 |
| servo_arc | 0.4.3 | registry+https://github.com/rust-lang/crates.io-index sha256:170fb83ab34d |
| servo_arc | 0.5.0 | registry+https://github.com/rust-lang/crates.io-index sha256:b4eceb519ec3 |
| sha2 | 0.10.9 | registry+https://github.com/rust-lang/crates.io-index sha256:a7507d819769 |
| sha2 | 0.11.1 | registry+https://github.com/rust-lang/crates.io-index sha256:47d7069beb7d |
| shlex | 2.0.1 | registry+https://github.com/rust-lang/crates.io-index sha256:f8fadd59c855 |
| simd-adler32 | 0.3.10 | registry+https://github.com/rust-lang/crates.io-index sha256:3a219298ac11 |
| siphasher | 1.0.4 | registry+https://github.com/rust-lang/crates.io-index sha256:33f4fe9184a6 |
| slab | 0.4.12 | registry+https://github.com/rust-lang/crates.io-index sha256:0c790de23124 |
| smallvec | 1.16.6 | registry+https://github.com/rust-lang/crates.io-index sha256:3244542535d5 |
| socket2 | 0.6.5 | registry+https://github.com/rust-lang/crates.io-index sha256:c3d1e2c7f27f |
| softbuffer | 0.4.8 | registry+https://github.com/rust-lang/crates.io-index sha256:aac18da81ebb |
| soup3 | 0.5.0 | registry+https://github.com/rust-lang/crates.io-index sha256:471f924a40f3 |
| soup3-sys | 0.5.0 | registry+https://github.com/rust-lang/crates.io-index sha256:7ebe8950a680 |
| stable_deref_trait | 1.2.1 | registry+https://github.com/rust-lang/crates.io-index sha256:6ce2be8dc254 |
| static_vcruntime | 3.0.0 | registry+https://github.com/rust-lang/crates.io-index sha256:ff7589a1859b |
| string_cache | 0.11.0 | registry+https://github.com/rust-lang/crates.io-index sha256:ffa8a5dbe8b3 |
| string_cache | 0.9.0 | registry+https://github.com/rust-lang/crates.io-index sha256:a18596f8c785 |
| string_cache_codegen | 0.11.2 | registry+https://github.com/rust-lang/crates.io-index sha256:928dcdf75e47 |
| string_cache_codegen | 0.6.1 | registry+https://github.com/rust-lang/crates.io-index sha256:585635e46db2 |
| strsim | 0.11.1 | registry+https://github.com/rust-lang/crates.io-index sha256:7da8b5736845 |
| swift-rs | 1.0.9 | registry+https://github.com/rust-lang/crates.io-index sha256:cefd87076fd3 |
| syn | 1.0.109 | registry+https://github.com/rust-lang/crates.io-index sha256:72b64191b275 |
| syn | 2.0.119 | registry+https://github.com/rust-lang/crates.io-index sha256:872831b642d1 |
| syn | 3.0.10 | registry+https://github.com/rust-lang/crates.io-index sha256:4ae9ccbea3a7 |
| sync_wrapper | 1.0.2 | registry+https://github.com/rust-lang/crates.io-index sha256:0bf256ce5efd |
| synstructure | 0.14.0 | registry+https://github.com/rust-lang/crates.io-index sha256:901704edd0df |
| system-deps | 6.2.2 | registry+https://github.com/rust-lang/crates.io-index sha256:a3e535eb8dde |
| tao | 0.37.3 | registry+https://github.com/rust-lang/crates.io-index sha256:02ca9c0ce2a2 |
| tao-macros | 0.1.4 | registry+https://github.com/rust-lang/crates.io-index sha256:5f7eeb6d9915 |
| target-lexicon | 0.12.16 | registry+https://github.com/rust-lang/crates.io-index sha256:61c41af27dd6 |
| tauri | 2.12.7 | registry+https://github.com/rust-lang/crates.io-index sha256:30fbfbb9dc9a |
| tauri-build | 2.7.6 | registry+https://github.com/rust-lang/crates.io-index sha256:73d80784e874 |
| tauri-codegen | 2.7.6 | registry+https://github.com/rust-lang/crates.io-index sha256:c5dc6caab4da |
| tauri-macros | 2.7.6 | registry+https://github.com/rust-lang/crates.io-index sha256:2831c5da8603 |
| tauri-runtime | 2.12.4 | registry+https://github.com/rust-lang/crates.io-index sha256:60c2b14bd526 |
| tauri-runtime-wry | 2.12.5 | registry+https://github.com/rust-lang/crates.io-index sha256:b8c14a025255 |
| tauri-utils | 2.10.4 | registry+https://github.com/rust-lang/crates.io-index sha256:28d1d33d4453 |
| tauri-winres | 0.3.7 | registry+https://github.com/rust-lang/crates.io-index sha256:c52bb6904475 |
| tendril | 0.5.1 | registry+https://github.com/rust-lang/crates.io-index sha256:5fed54709c5b |
| thiserror | 1.0.69 | registry+https://github.com/rust-lang/crates.io-index sha256:b6aaf5339b57 |
| thiserror | 2.0.21 | registry+https://github.com/rust-lang/crates.io-index sha256:09e52cb86a36 |
| thiserror-impl | 1.0.69 | registry+https://github.com/rust-lang/crates.io-index sha256:4fee6c4efc90 |
| thiserror-impl | 2.0.21 | registry+https://github.com/rust-lang/crates.io-index sha256:fe5197923287 |
| time | 0.3.55 | registry+https://github.com/rust-lang/crates.io-index sha256:cdb87b95ec50 |
| time-core | 0.1.9 | registry+https://github.com/rust-lang/crates.io-index sha256:9e1c906769ad |
| time-macros | 0.2.32 | registry+https://github.com/rust-lang/crates.io-index sha256:7e689342a48d |
| tinystr | 0.8.5 | registry+https://github.com/rust-lang/crates.io-index sha256:abc840c23815 |
| tinyvec | 1.13.3 | registry+https://github.com/rust-lang/crates.io-index sha256:fd3ca314f692 |
| tokio | 1.54.1 | registry+https://github.com/rust-lang/crates.io-index sha256:b52fd3255258 |
| tokio-util | 0.7.20 | registry+https://github.com/rust-lang/crates.io-index sha256:e464cf451ba9 |
| toml | 0.8.2 | registry+https://github.com/rust-lang/crates.io-index sha256:185d8ab0dfbb |
| toml | 1.2.2+spec-1.1.0 | registry+https://github.com/rust-lang/crates.io-index sha256:5426cb1b9646 |
| toml_datetime | 0.6.3 | registry+https://github.com/rust-lang/crates.io-index sha256:7cda73e2f139 |
| toml_datetime | 1.1.3+spec-1.1.0 | registry+https://github.com/rust-lang/crates.io-index sha256:173f25c883cd |
| toml_edit | 0.19.15 | registry+https://github.com/rust-lang/crates.io-index sha256:1b5bb770da30 |
| toml_edit | 0.20.2 | registry+https://github.com/rust-lang/crates.io-index sha256:396e4d48bbb2 |
| toml_edit | 0.25.20+spec-1.1.0 | registry+https://github.com/rust-lang/crates.io-index sha256:e76360e201d6 |
| toml_parser | 1.1.6+spec-1.1.0 | registry+https://github.com/rust-lang/crates.io-index sha256:e6769c452d71 |
| toml_writer | 1.2.0+spec-1.1.0 | registry+https://github.com/rust-lang/crates.io-index sha256:009dbb7700f1 |
| tower | 0.5.3 | registry+https://github.com/rust-lang/crates.io-index sha256:ebe5ef635115 |
| tower-http | 0.6.11 | registry+https://github.com/rust-lang/crates.io-index sha256:4cfcf7e2740e |
| tower-layer | 0.3.3 | registry+https://github.com/rust-lang/crates.io-index sha256:121c2a6cda46 |
| tower-service | 0.3.3 | registry+https://github.com/rust-lang/crates.io-index sha256:8df9b6e13f2d |
| tracing | 0.1.44 | registry+https://github.com/rust-lang/crates.io-index sha256:63e71662fa4b |
| tracing-core | 0.1.36 | registry+https://github.com/rust-lang/crates.io-index sha256:db97caf9d906 |
| tray-icon | 0.25.1 | registry+https://github.com/rust-lang/crates.io-index sha256:b2b9c52859a9 |
| try-lock | 0.2.5 | registry+https://github.com/rust-lang/crates.io-index sha256:e421abadd41a |
| typeid | 1.0.3 | registry+https://github.com/rust-lang/crates.io-index sha256:bc7d62325860 |
| typenum | 1.20.1 | registry+https://github.com/rust-lang/crates.io-index sha256:b6f5e870be6c |
| unicode-ident | 1.0.27 | registry+https://github.com/rust-lang/crates.io-index sha256:a2c754d6c337 |
| unicode-segmentation | 1.13.3 | registry+https://github.com/rust-lang/crates.io-index sha256:c6f5d3c3b1bf |
| url | 2.5.9 | registry+https://github.com/rust-lang/crates.io-index sha256:f00cd2407bb4 |
| urlpattern | 0.6.0 | registry+https://github.com/rust-lang/crates.io-index sha256:df16f50ef4cc |
| utf8_iter | 1.1.0 | registry+https://github.com/rust-lang/crates.io-index sha256:af3bd9d3e571 |
| utf_types | 1.0.0 | registry+https://github.com/rust-lang/crates.io-index sha256:3a3b42528698 |
| uuid | 1.29.3 | registry+https://github.com/rust-lang/crates.io-index sha256:3c14b15dffa2 |
| version-compare | 0.2.1 | registry+https://github.com/rust-lang/crates.io-index sha256:03c2856837ef |
| version_check | 0.9.5 | registry+https://github.com/rust-lang/crates.io-index sha256:0b928f33d975 |
| vswhom | 0.1.0 | registry+https://github.com/rust-lang/crates.io-index sha256:be979b7f0750 |
| vswhom-sys | 0.1.3 | registry+https://github.com/rust-lang/crates.io-index sha256:fb067e4cbd1f |
| walkdir | 2.5.1 | registry+https://github.com/rust-lang/crates.io-index sha256:b42e295b7452 |
| want | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:ec4cdd0dd910 |
| wasi | 0.11.1+wasi-snapshot-preview1 | registry+https://github.com/rust-lang/crates.io-index sha256:ccf3ec651a84 |
| wasip2 | 1.0.4+wasi-0.2.12 | registry+https://github.com/rust-lang/crates.io-index sha256:b67efb37e106 |
| wasm-bindgen | 0.2.130 | registry+https://github.com/rust-lang/crates.io-index sha256:a0181c14ddd6 |
| wasm-bindgen-futures | 0.4.80 | registry+https://github.com/rust-lang/crates.io-index sha256:5e14e0327cb5 |
| wasm-bindgen-macro | 0.2.130 | registry+https://github.com/rust-lang/crates.io-index sha256:6e931a02a39a |
| wasm-bindgen-macro-support | 0.2.130 | registry+https://github.com/rust-lang/crates.io-index sha256:2ca4b54280e4 |
| wasm-bindgen-shared | 0.2.130 | registry+https://github.com/rust-lang/crates.io-index sha256:3b1f9c379872 |
| wasm-streams | 0.5.0 | registry+https://github.com/rust-lang/crates.io-index sha256:9d1ec4f6517c |
| web-sys | 0.3.107 | registry+https://github.com/rust-lang/crates.io-index sha256:d7d179596ff5 |
| web-time | 1.1.0 | registry+https://github.com/rust-lang/crates.io-index sha256:5a6580f308b1 |
| web_atoms | 0.2.6 | registry+https://github.com/rust-lang/crates.io-index sha256:ba8b815c1b59 |
| web_atoms | 0.3.0 | registry+https://github.com/rust-lang/crates.io-index sha256:7572660c8890 |
| webkit2gtk | 2.0.2 | registry+https://github.com/rust-lang/crates.io-index sha256:a10271500135 |
| webkit2gtk-sys | 2.0.2 | registry+https://github.com/rust-lang/crates.io-index sha256:916a5f65c2ef |
| webview2-com | 0.39.1 | registry+https://github.com/rust-lang/crates.io-index sha256:3f89fca7a704 |
| webview2-com-macros | 0.8.1 | registry+https://github.com/rust-lang/crates.io-index sha256:67a921c1b691 |
| webview2-com-sys | 0.39.1 | registry+https://github.com/rust-lang/crates.io-index sha256:b3a071327751 |
| winapi | 0.3.9 | registry+https://github.com/rust-lang/crates.io-index sha256:5c839a674fcd |
| winapi-i686-pc-windows-gnu | 0.4.0 | registry+https://github.com/rust-lang/crates.io-index sha256:ac3b87c63620 |
| winapi-util | 0.1.11 | registry+https://github.com/rust-lang/crates.io-index sha256:c2a7b1c03c87 |
| winapi-x86_64-pc-windows-gnu | 0.4.0 | registry+https://github.com/rust-lang/crates.io-index sha256:712e227841d0 |
| window-vibrancy | 0.8.1 | registry+https://github.com/rust-lang/crates.io-index sha256:111e51caca44 |
| windows | 0.62.2 | registry+https://github.com/rust-lang/crates.io-index sha256:527fadee13e0 |
| windows-collections | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:23b2d95af1a8 |
| windows-core | 0.62.2 | registry+https://github.com/rust-lang/crates.io-index sha256:b8e83a14d34d |
| windows-future | 0.3.2 | registry+https://github.com/rust-lang/crates.io-index sha256:e1d6f90251fe |
| windows-implement | 0.60.2 | registry+https://github.com/rust-lang/crates.io-index sha256:053e2e040ab5 |
| windows-interface | 0.59.3 | registry+https://github.com/rust-lang/crates.io-index sha256:3f316c4a2570 |
| windows-link | 0.2.1 | registry+https://github.com/rust-lang/crates.io-index sha256:f0805222e57f |
| windows-numerics | 0.3.1 | registry+https://github.com/rust-lang/crates.io-index sha256:6e2e40844ac1 |
| windows-result | 0.4.1 | registry+https://github.com/rust-lang/crates.io-index sha256:7781fa89eaf6 |
| windows-strings | 0.5.1 | registry+https://github.com/rust-lang/crates.io-index sha256:7837d08f69c7 |
| windows-sys | 0.45.0 | registry+https://github.com/rust-lang/crates.io-index sha256:75283be5efb2 |
| windows-sys | 0.61.2 | registry+https://github.com/rust-lang/crates.io-index sha256:ae137229bcbd |
| windows-targets | 0.42.2 | registry+https://github.com/rust-lang/crates.io-index sha256:8e5180c00cd4 |
| windows-threading | 0.2.1 | registry+https://github.com/rust-lang/crates.io-index sha256:3949bd5b99ca |
| windows-version | 0.1.7 | registry+https://github.com/rust-lang/crates.io-index sha256:e4060a1da109 |
| windows_aarch64_gnullvm | 0.42.2 | registry+https://github.com/rust-lang/crates.io-index sha256:597a5118570b |
| windows_aarch64_msvc | 0.42.2 | registry+https://github.com/rust-lang/crates.io-index sha256:e08e8864a60f |
| windows_i686_gnu | 0.42.2 | registry+https://github.com/rust-lang/crates.io-index sha256:c61d927d8da4 |
| windows_i686_msvc | 0.42.2 | registry+https://github.com/rust-lang/crates.io-index sha256:44d840b6ec64 |
| windows_x86_64_gnu | 0.42.2 | registry+https://github.com/rust-lang/crates.io-index sha256:8de912b8b8fe |
| windows_x86_64_gnullvm | 0.42.2 | registry+https://github.com/rust-lang/crates.io-index sha256:26d41b46a36d |
| windows_x86_64_msvc | 0.42.2 | registry+https://github.com/rust-lang/crates.io-index sha256:9aec5da33152 |
| winnow | 0.5.40 | registry+https://github.com/rust-lang/crates.io-index sha256:f593a9539873 |
| winnow | 1.0.5 | registry+https://github.com/rust-lang/crates.io-index sha256:8c3b93199df0 |
| winreg | 0.56.0 | registry+https://github.com/rust-lang/crates.io-index sha256:7d6f32a0ff4a |
| wit-bindgen | 0.57.1 | registry+https://github.com/rust-lang/crates.io-index sha256:1ebf944e87a7 |
| writeable | 0.6.4 | registry+https://github.com/rust-lang/crates.io-index sha256:3ad82d2a33cd |
| wry | 0.57.3 | registry+https://github.com/rust-lang/crates.io-index sha256:ceb43f824178 |
| x11 | 2.21.0 | registry+https://github.com/rust-lang/crates.io-index sha256:502da5464ccd |
| x11-dl | 2.21.0 | registry+https://github.com/rust-lang/crates.io-index sha256:38735924fedd |
| yoke | 0.8.4 | registry+https://github.com/rust-lang/crates.io-index sha256:417ef3fcf6c3 |
| yoke-derive | 0.8.4 | registry+https://github.com/rust-lang/crates.io-index sha256:ec8ebde2db36 |
| zerofrom | 0.1.8 | registry+https://github.com/rust-lang/crates.io-index sha256:0ec05a11813e |
| zerofrom-derive | 0.1.8 | registry+https://github.com/rust-lang/crates.io-index sha256:f75b4683f6c7 |
| zerotrie | 0.2.5 | registry+https://github.com/rust-lang/crates.io-index sha256:4ea269c3bd32 |
| zerovec | 0.11.9 | registry+https://github.com/rust-lang/crates.io-index sha256:f58a2799cfe9 |
| zerovec-derive | 0.11.7 | registry+https://github.com/rust-lang/crates.io-index sha256:c3743ddbf477 |
| zlib-rs | 0.6.8 | registry+https://github.com/rust-lang/crates.io-index sha256:b268e58e7c69 |
| zmij | 1.0.23 | registry+https://github.com/rust-lang/crates.io-index sha256:29666d0abbfa |

## Node dependencies

| Package | Declared | App |
| --- | --- | --- |
| @tauri-apps/cli | ^2.1.0 | desktop |
| @types/node | 22.10.5 | web |
| @types/react | 19.0.5 | web |
| @types/react-dom | 19.0.2 | web |
| autoprefixer | 10.4.20 | web |
| geist | ^1.3.1 | web |
| next | 15.1.6 | web |
| postcss | 8.4.49 | web |
| react | 19.0.0 | web |
| react-dom | 19.0.0 | web |
| tailwindcss | 3.4.17 | web |
| typescript | 5.7.3 | web |

## Notes

- Noto Naskh Arabic is bundled under SIL OFL 1.1; `OFL.txt` ships beside the font.
- FFmpeg is LGPL-2.1-or-later with GPL-2.0 component enablement; its `LICENSE.md` and `COPYING.*` files are inside the runtime bundle.
- PostgreSQL is distributed under the PostgreSQL Licence; its `COPYRIGHT` ships in the bundle.
- Python is PSF-2.0; `COPYRIGHT` ships in the framework bundle.
- This repository's own licence is unchanged pending owner decision.
