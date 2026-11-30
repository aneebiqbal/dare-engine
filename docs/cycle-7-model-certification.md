# Cycle 7 — Model certification

Date: 2026-11-29. Branch `no-root-deploy`. Scope: mandate §06 (default model
identity and equivalence) and §10 (Urdu / licensed speech data). Inspection
only: no application restart, no heavy inference, no model switch, no download
of a speech corpus, no change to `api/`, `worker/` or `web/`.

Machine: Apple M3 Max, 36 GB unified memory, macOS. Ollama 0.40.17 on
`127.0.0.1:11434` (Metal runner: `ggml_metal_init: found device: Apple M3 Max`,
Metal 4, 49/49 layers on GPU, unified memory). MLX Whisper bridge on `:8798`
(`mlx-community/whisper-large-v3-mlx`). ffmpeg 7.1.1 on the host, 7.1.5 in the
worker container.

Everything below is measured or read from the named file. Anything not
measured is marked **NOT MEASURED**.

---

## Part 1 — Default model identity and equivalence (mandate §06)

### 1.1 Installed Ollama models (as of 2026-11-29)

`ollama list`:

```
qwen2.5vl:7b                5ced39dfa4ba    6.0 GB
qwen3.8:27b-mlx             5642e97495e1    18 GB
kimi-k2.6:cloud             0d3854574c71    -
qwen2.5-coder-16k:latest    6bad456c58b0    9.0 GB
qwen2.5-coder:14b           9ec8897f747e    9.0 GB
```

The `ollama list` ID is the **manifest digest** (verified with `shasum -a 256`
on `~/.ollama/models/manifests/...`), not the weight digest.

| Field | `qwen2.5-coder:14b` | `qwen2.5-coder-16k:latest` |
| --- | --- | --- |
| Manifest digest | `9ec8897f747e246e970bc5cfdda85d22f1123dc2e3d34978a010a75968716849` | `6bad456c58b09a424f492f35592c1d04ab7047731ccf9c80922a4111483b7ed2` |
| Weight layer | `sha256:ac9bc7a69dab38da1c790838955f1293420b55ab555ef6b4615efa1c1507b1ed` | **same** |
| Weight size | 8,988,110,784 B (9.0 GB) | **same** |
| Architecture | `qwen2` | `qwen2` |
| Parameters | 14.8 B (`1.4770033664e10`) | **same** |
| Quantization | `Q4_K_M` (file_type 15, quant_version 2) | **same** |
| Context length (model) | 32768 | 32768 |
| Runtime context (`num_ctx`) | not set (default 32768) | **16384** |
| Template layer | `sha256:1e65450c…` | **same** |
| System layer | `sha256:66b9ea09…` | **same** |
| License layer | `sha256:832dd9e0…` | **same** |
| License | Apache-2.0 | Apache-2.0 |
| Base model | Qwen2.5 Coder 14B Instruct (`Qwen/Qwen2.5-Coder-14B`) | **same** |
| Languages (metadata) | `[en]` | `[en]` |
| Params layer | — | `sha256:58e1b82a…` = `{"num_ctx":16384}` |

Other installed models, for completeness:

| Model | Architecture | Params | Context | Quant | Notes |
| --- | --- | --- | --- | --- | --- |
| `qwen2.5vl:7b` | `qwen25vl` | 8.3 B | 128000 | Q4_K_M | vision pass only |
| `qwen3.8:27b-mlx` | `qwen3_5` | 27.8 B | 262144 | nvfp4 | rejected in Cycle 4 (invalid JSON, 22 GB) |
| `kimi-k2.6:cloud` | `kimi-k2` | 1.042 T | 262144 | INT4 | cloud-backed, not local Metal |

### 1.2 "16k" is a context window, not a parameter count

Plain statement: **`qwen2.5-coder-16k:latest` has 14.8 B parameters, exactly
like `qwen2.5-coder:14b`.** The name refers to the runtime context window
(`num_ctx = 16384`), not to a 16 B / 16k-parameter model.

Proof (stronger than the name):

- Both manifests reference the **identical model layer digest**
  `sha256:ac9bc7a6…` at the identical size 8,988,110,784 bytes. The blob exists
  once on disk.
- Both share the identical template, system and license layer digests.
- The only extra layer in the 16k manifest is an 18-byte params layer whose
  entire content is `{"num_ctx":16384}`.
- `ollama show qwen2.5-coder-16k:latest --modelfile` is byte-for-byte the 14b
  Modelfile plus one line: `PARAMETER num_ctx 16384`.
- `ollama show … --verbose` reports the same `general.parameter_count`
  (1.4770033664e10), `qwen2.block_count` 48, `embedding_length` 5120 and
  `general.file_type` 15 for both.

So the two tags are **one set of weights with two context settings**. The
`ollama list` IDs differ because they are per-tag manifest digests, not weight
digests.

### 1.3 Exact current production default

Defaults in `api/app/config.py`:

| Setting | Default | `.env` on this machine | Running API container |
| --- | --- | --- | --- |
| `llm_provider` | `recorded` | `recorded` | `recorded` |
| `llm_model` | `""` | `grok-4.7` | `grok-4.7` |
| `llm_base_url` | `https://opencode.ai/zen/v1` | same | same |
| `script_model` | `""` | not set | not set |
| `verify_model` | `""` | not set | not set |
| `script_compact` | `False` | not set | not set |
| `warm_model` | `False` | not set | not set |
| `claim_llm_verification` | `False` | not set | not set |

Reading of the above:

- The **running API is on the `recorded` provider**. `RecordedLLM` returns the
  stored response and never calls a model; `llm_model=grok-4.7` is a nominal
  value and no model is contacted. So the exact current production default is
  **"no live model — recorded provider"**, not a Qwen tag.
- When an operator switches `LLM_PROVIDER=openai` to a local Ollama endpoint,
  `script_model`/`verify_model` are empty, so `OpenAICompatibleLLM._post`
  falls back to `self.model` = the provider's `llm_model`
  (`shared/llm.py:59-65`, `api/app/scripts.py:442`). The local-stack launcher
  sets that default to **`qwen2.5-coder:14b`**
  (`scripts/native_live_stack.sh:16`).
- `scripts/native_live_stack.sh:17` sets `SCRIPT_MODEL=qwen2.5-coder-16k:latest`
  as an **explicit override** for ideation / planning / script writing. The
  16k is therefore not the default; it is opt-in routing.
- The worker's moment scorer has its own default `scoring_model =
  "qwen2.5-coder:14b"` (`worker/worker_app/config.py:41`); the running worker
  container does not override it, so scoring defaults to **14b**.
- `benchmarks/configurations/models.json` labels `qwen2.5-coder:14b` "default
  configured model" and the 16k "SCRIPT_MODEL in Cycle 4/5 measurements", which
  matches the code.

**The production default was not switched.** The 16k remains an override.

### 1.4 Equivalence verdict

Equivalent (proven at the artifact level):

- Weights, template, system prompt and license layers are byte-identical
  (same digests). Parameter count, architecture, quantization and embedding
  size are identical.
- The only functional difference is the runtime context window: 16384 vs the
  model default 32768.

Not proven:

- **Effective long-context behaviour.** No prompt near 16k/32k tokens was run;
  the usable window, KV-cache behaviour and any truncation are NOT MEASURED.
- **Application system-prompt parity.** Both tags use the same Clipdesk code
  path, but no A/B run compared the two on the same production prompt, so
  output parity is inferred, not measured.
- **Generation settings parity.** The Cycle 6 benchmark used
  `num_predict=2000, temperature=0`; production `shared/llm.py` sends
  `temperature=0` + `response_format=json_object` with no `num_predict` cap.
  Production settings were not compared across the two tags.
- **License provenance.** Both manifests embed the same Apache-2.0 layer, but
  the upstream Qwen licence acceptance / model-card terms were not re-checked
  for this cycle.
- **Tag provenance.** `qwen2.5-coder-16k` is a local tag built from the 14b
  blob with a params override; it is not an official Ollama library tag. The
  name is a label, not an upstream identity.

**Model names alone do not establish equivalence.** Here equivalence is
established by layer digests, and it holds — for everything except the context
window.

---

## Part 2 — Urdu / licensed speech data (mandate §10)

### 2.1 Corpus survey

Verified against the Hugging Face dataset cards / Mozilla Data Collective pages
on 2026-11-29. "Transcripts" means sentence/utterance-level text; none of these
corpora ships forced word-level alignment.

| Corpus | License | Access | Urdu? | Transcripts / alignment | Size | Small-sample path |
| --- | --- | --- | --- | --- | --- | --- |
| **Google FLEURS** (`google/fleurs`, config `ur_pk`) | CC-BY-4.0 | Public HF dataset; no gate | Yes (`ur_pk`, `lang_id` 94) | `transcription` + `raw_transcription`; **no word timestamps** | train 2109 / val 267 / test 299 rows; 1.96 GB total | `datasets` streaming, or HF rows API (see §2.2) |
| **Mozilla Common Voice — Urdu** (MDC 27.0) | CC0-1.0 | Mozilla Data Collective only; account + terms; **re-hosting forbidden** | Yes (`ur`) | `sentence` per clip; **no word timestamps** | 250,981 clips / 294.98 h; 67,940 validated; 506 speakers | MDC download is bulk; use a HF mirror only with provenance care (see note) |
| **UrduSpeech** (`ASLP-lab/UrduSpeech`) | CC-BY-4.0 | Public HF; card states CC-BY-4.0 | Yes (US-Std, US-CS code-switched, US-EngPk) | utterance JSONL; 9 h manually-corrected `US-benchmark` | 71,792 utterances / 156 h; 101 GB | HF file fetch of a few shards; bulk impractical |
| **urdu-tts-mini** (`salisai/urdu-tts-mini`) | CC-BY-4.0 | Public HF | Yes (`ur`) | `transcript` (auto-generated, unverified) | card says 5,360 clips / 3.74 h; viewer shows 2,334 rows / 263 MB | `load_dataset(..., streaming=True)`; small |
| **UrduMegaSpeech** (`humair025/UrduMegaSpeech`) | CC-BY-4.0 | Public HF | Yes (Urdu + English text) | `transcription` + `text`; LID/LASER/SONAR scores | ~1 M samples | bulk; small sample possible via streaming |
| **Zia Mohiuddin corpus** (`ReySajju742/zia-mohiuyo-din`) | CC-BY-4.0 | Public HF | Yes | Urdu + English + Roman Urdu | single speaker | bulk; not representative |
| **VoxLingua107** | CC-BY-4.0 | Public | Yes (YouTube-derived) | none (language ID only) | — | not read speech; YouTube provenance |
| **URDUTTS** | CC-BY-NC-4.0 | Public | Yes | aligned text | 89 h | **excluded — non-commercial** |
| **urdu-organic-collection** (`theusamaaslam/...`) | mixed / private | gated / provenance review | Yes | yes | 337 k clips | **excluded — mixed licence, access does not replace upstream terms** |

Notes:

- The official `mozilla-foundation/common_voice_17_0` HF repo is now **empty**;
  since October 2025 Common Voice is distributed only through Mozilla Data
  Collective. Third-party HF mirrors exist (e.g. `fsicoli/common_voice_21_0`,
  `khawajaaliarshad/common-voice-urdu-processed`) but Common Voice terms forbid
  re-hosting, so their provenance is questionable. Prefer MDC for a real
  benchmark and keep any mirror use as a clearly labelled fallback.
- FLEURS is read speech (~10 h supervision per language, 2.3 recordings per
  sentence), which is not the same domain as game/stream audio. It is a
  certified-corpus smoke test, not a real-world Urdu verdict.
- `urdu-tts-mini` transcripts are machine-generated and the card's clip count
  disagrees with the viewer (5,360 vs 2,334 rows); treat its references as
  noisy.

### 2.2 Verified FLEURS sample (no bulk download)

The HF datasets-server rows API was used to confirm real Urdu content (this is
metadata, not a corpus download):

```
https://datasets-server.huggingface.co/rows?dataset=google/fleurs&config=ur_pk&split=test&offset=0&length=3
```

Returned `num_rows_total: 299` for `ur_pk/test` and rows such as:

- `id` 1806, `language` "Urdu", `lang_id` 94, `gender` male,
  `transcription`: «ان کے دور میں خفیف تلوُّث ایزا مسئلہ نہیں تھا جیسا کہ وہ آج ہے…»
- `id` 1930, `language` "Urdu", `transcription`: «فلپائنی فوٹوگرافروں کے ساتھ چھےاغوا شدگان کو جلد رہا کر دیا گیا تھا، جِن میں بچّے اور بُوڑھے شامل تھے»

Config metadata (`/info?dataset=google/fleurs&config=ur_pk`): train 2109 rows /
1,620,631,617 B; validation 267 / 174,140,972 B; test 299 / 187,828,420 B;
`download_size` 1,959,959,518 B; audio 16 kHz; fields `transcription`,
`raw_transcription`, `gender`, `lang_id`, `language`, `lang_group_id`.

Exact way to obtain a small, attribution-clean sample without a bulk download:

```sh
# 3-5 clips, streamed (no full 1.96 GB download)
.venv/bin/python - <<'PY'
from datasets import load_dataset
ds = load_dataset("google/fleurs", "ur_pk", split="test", streaming=True)
for i, row in enumerate(ds):
    if i >= 5: break
    row["audio"]  # 16 kHz array; row["transcription"] is the reference
PY
```

FLEURS is CC-BY-4.0: keep the attribution (Conneau et al., 2022,
`arxiv:2205.12446`) with any retained sample and do not present it as a
real-world benchmark.

### 2.3 Existing transcription benchmark harness

Files: `scripts/benchmark_transcription.py` and
`tests/unit/test_transcription_bench.py`.

Invocation:

```sh
.venv/bin/python scripts/benchmark_transcription.py \
  --audio fixtures/transcription \
  --references fixtures/transcription/references.json
```

`references.json` shape the script requires:

```json
{"files": {"<audio filename (.wav|.mp4|…)>": {"language": "ur", "text": "…"}}}
```

What the harness actually does today:

- Recursively globs `.mp3 .wav .m4a .flac .mp4 .mov .mkv .webm`.
- For each file, calls `transcribe(path, ref["language"])`.
- With `MLX_WHISPER_URL` set, POSTs raw bytes with `X-Filename` and
  `X-Language` (the worker protocol); otherwise calls `mlx_whisper` directly.
- Computes **WER** and **CER** after Urdu/Arabic-script normalisation
  (NFKC, strip harakat/tatweel, unify alef/yaa/kaf, collapse whitespace).
- Prints `runtime_seconds` and a segment count.
- Refuses to invent results: exits non-zero with `BLOCKED` when audio,
  references or the engine is missing.

What it does **not** measure:

| Metric | Status | What is missing |
| --- | --- | --- |
| WER / CER (Urdu) | Ready | licensed Urdu fixture |
| Language detection | **Not captured** | the bridge returns `language` (`local/mlx_bridge.py:84`) but `transcribe()` drops it; the script only uses the reference language |
| NER | **Not implemented** | no entity-span references and no NER scorer anywhere in the repo; the closest code is the claim validator's heuristic named-entity check (`api/app/claims.py`) |
| Realtime factor | **Not implemented** | no audio duration denominator; needs `ffprobe` duration / `runtime_seconds` |
| Memory | **Not implemented** | no RSS sampler; the bridge exposes `mlx.peak_memory_bytes` via `GET /models` (`local/mlx_bridge.py:156-174`) but the benchmark never reads it |
| Alignment error | **Not implemented** | word timestamps are returned but unused; the script reports a segment count, not a timing error |

The unit test only checks WER/CER arithmetic and the Urdu normalisation rules;
it does not run audio.

### 2.4 Missing fixture

`fixtures/transcription/` **does not exist**. `fixtures/` contains only
`claim_eval/`, `clip_eval/` and `gameplay_4min.mp4`. The Cycle 6 English
synthetic result (WER 0.0 / CER 0.0) was produced from a transient fixture and
is not reproducible from the repo.

To measure Urdu WER/CER end to end, the missing pieces are:

1. A small licensed Urdu audio set (e.g. 5 FLEURS `ur_pk` test clips, CC-BY-4.0)
   plus a `references.json` with `{"language": "ur", "text": …}`.
2. `MLX_WHISPER_URL=http://host.docker.internal:8798` reachable and healthy
   (Whisper large-v3 supports Urdu; the bridge pins `language="ur"` when the
   reference says so).
3. Run the command in §2.3.

`.gitignore` currently ignores `*.wav` / `*.m4a` / `*.mp4` etc. (so audio under
`fixtures/urdu/` stays out of git), but it does **not** ignore a
`fixtures/urdu/references.json` text file — `git check-ignore` confirms the
audio is ignored and the JSON is not. Recommended next step: add
`fixtures/urdu/` to `.gitignore` before creating the fixture.

No fixture was created for this report (metadata inspection only).

### 2.5 RTL / Urdu rendering — gap

Grep of `web/` and `worker/` for `rtl|arabic|urdu|dir=|bidi|font-family`
found:

- `web/`: **no** `dir=`, `direction`, `rtl`, `bidi`, `unicode-bidi`, `lang`
  per element, or Arabic/Urdu font fallback. `web/app/layout.tsx:19` is
  `<html lang="en">`; the body uses Geist (no Arabic glyphs);
  `web/tailwind.config.ts` defines only a `mono` family; the caption editor
  (`web/components/caption-editor.tsx`) is a plain LTR `<Input>` per row.
- `worker/`: script *detection* exists (`NON_LATIN_SCRIPTS`, `_clean_words`,
  `sane_language` in `worker/clip/pipeline.py:944-986`), and the pipeline notes
  mixed languages. That is detection, not rendering.

Burn-in path: `worker/clip/caption.py` writes ASS with `Style: …,DejaVu Sans,…`
and no RTL/bidi directive; FFmpeg in the worker container has `--enable-libass`,
`--enable-libfribidi`, `--enable-libharfbuzz` (so complex shaping is available
in principle).

Verified font facts inside the running `clipdesk-worker-1` container:

- `fc-list :lang=ur family` → **empty** (no Urdu-capable font installed).
- `fc-list :lang=ar family` → `DejaVu Sans`, `DejaVu Sans Mono` only.
- DejaVu Sans **covers** U+0679 ٹ, U+0688 ڈ, U+0691 ڑ, U+06BA ں, U+06CC ی,
  U+06A9 ک, U+0627 ا, U+06BE ھ — but **lacks** U+06C1 ہ and U+06D2 ے, two of
  the most common Urdu letters.

Verdict: **RTL shaping is not handled by the application.** The web UI has no
`dir`/`lang`/Urdu font stack and the caption editor is LTR; the burned-in
renderer hardcodes a font that lacks ہ and ے with no Urdu fallback installed.
Urdu captions are therefore unverified and likely defective in rendered clips.
This is a rendering gap, independent of transcription accuracy.

---

## Blocked items

- **No licensed Urdu fixture in the repo** and no owner Urdu recordings; no
  Urdu TTS voice on this machine. Urdu WER/CER/language-detection/RTF/memory
  remain NOT MEASURED.
- **No NER metric** and no entity-labelled references.
- **Benchmark harness gaps**: detected language, realtime factor, peak memory
  and word-alignment error are not recorded.
- **RTL rendering unverified**; ہ / ے coverage missing in the worker font.
- **Model equivalence is artifact-level only**: no long-context A/B, no
  production-generation A/B, no licence re-verification.
- The 16k tag is a local label; its name is not an upstream identity.

## Recommended next steps

1. **Fixture (unblocks §10).** Add `fixtures/urdu/` to `.gitignore`, then fetch
   5 FLEURS `ur_pk` test clips (CC-BY-4.0, keep attribution) into
   `fixtures/urdu/` with a `references.json`. Run
   `scripts/benchmark_transcription.py --audio fixtures/urdu --references
   fixtures/urdu/references.json` with `MLX_WHISPER_URL` set. Record WER/CER as
   a corpus smoke test, not a real-world verdict.
2. **Extend the harness** to record: detected language from the bridge
   response, audio duration + RTF (`ffprobe`), peak RSS (sample
   `GET /models` → `mlx.peak_memory_bytes`, or process RSS), and word-timestamp
   alignment error. Add NER only if entity-labelled references are obtained.
3. **Fix RTL.** Set `dir="rtl"`/`lang="ur"` on caption text, add an Urdu font
   stack in the web app, and install an Urdu-capable font in the worker image
   (or add explicit libass RTL handling). Render a test clip and visually
   verify ہ and ے before claiming Urdu caption support.
4. **Decide the default deliberately.** Keep `qwen2.5-coder:14b` until a creator
   verdict on 16k output. If the 16k is adopted, record the digest equivalence
   in §1.2 and run an A/B on the same production prompts. Do not switch it as
   part of this cycle.
5. **Keep provenance.** For any corpus retained, record licence, revision,
   attribution and the exact fetch command alongside the fixture.

## What was not done

- No model was pulled, switched, warmed or benchmarked; no generation or
  inference job was run.
- No speech corpus was downloaded; only the HF rows/info metadata endpoints and
  public dataset cards were read.
- No files under `api/`, `worker/` or `web/` were modified, and nothing was
  committed.
- The running containers' env was read (no secrets recorded) to establish the
  live default; the app was not restarted.
