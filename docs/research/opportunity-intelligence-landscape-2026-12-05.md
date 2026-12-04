# Opportunity intelligence landscape — research dossier

**Product:** Clipdesk  
**Date:** 2026-12-05  
**Scope:** Open-source libraries, academic techniques, and integration patterns relevant to competitor discovery, content similarity, audience demand, public video performance signals, topic discovery, novelty detection, creative recommendation, semantic clustering, information retrieval (IR), recommendation diversity, and title/thumbnail packaging evaluation.

**Method:** Desk research against known, maintained projects and published methods. Star counts and download metrics are **omitted** (not verified in this session). Licenses are from public repository metadata unless noted as “platform terms.” This document does not recommend scraping private YouTube analytics or bypassing API quotas.

---

## How this maps to Clipdesk today

| Module | Responsibility | Intelligence gaps this dossier addresses |
| --- | --- | --- |
| `api/app/competitor_intel.py` | Competitor profiles from **stored** reference channels + evidence; title/format/hook heuristics; explicit `null` for unavailable private metrics | Better competitor **discovery**, richer **public** bibliographies, similarity to creator catalog |
| `api/app/demand.py` | Deterministic demand signals (questions, comments); no “article about X = demand for X” | Stronger **audience question** extraction, clustering, trend overlays |
| `api/app/qualification.py` | Hard gates + evidence-fed ratings; classification; distinctiveness vs channel ideas | **Novelty**, lifecycle alignment, outlier-aware demand evidence |
| `shared/editorial.py` / `api/app/editorial.py` | Deterministic Editorial Opportunity Score + lifecycle classifier | Feeds dimensions (`originality_differentiation`, `timeliness`, `hook_packaging_potential`) from better signals |
| `api/app/semantic.py` | Embeddings via local Ollama with Jaccard fallback; dedupe + rerank | Production-grade **ANN**, cross-encoder rerank, hybrid lexical+semantic IR |
| `api/app/opportunities.py` | Daily slate: archetype mix, repeat checks, evidence-bound cards | **Diversity** in slates, coverage maps, topic saturation without view prediction |
| `api/app/creative.py` | Deterministic packaging defects + bounded critic | Title/thumbnail **heuristics** + optional multimodal checks without CTR claims |

**Product invariant (unchanged):** Clipdesk predicts **editorial fit and evidence-backed opportunity**, not views, CTR, retention, or revenue. Anything requiring private studio analytics is **out of scope**.

---

## YouTube API and policy constraints

Clipdesk’s legitimate surface for YouTube is the **[YouTube Data API v3](https://developers.google.com/youtube/v3)** plus creator-supplied references. Treat the following as hard requirements for any adopt decision:

| Constraint | Implication for Clipdesk |
| --- | --- |
| **Quota** (default 10,000 units/day per project) | `search.list` costs **100 units** per call; `videos.list`, `channels.list`, `commentThreads.list` cost **1 unit** each. Batch, cache, and ledger quota in `connectors` (see `docs/research/open-source-video-research-stack-2026-12-04.md`). |
| **No private analytics** | Watch time, CTR, impressions, traffic sources, audience demographics, and revenue are **not** available via the public API. `competitor_intel.py` correctly emits these as absent. Do not scrape Studio or use unofficial endpoints that imply access to them. |
| **ToS and automation** | Automated scraping that evades limits, bulk download of content outside permitted APIs, or credential sharing violates [YouTube Terms of Service](https://www.youtube.com/t/terms). `yt-dlp` metadata mirrors UI-visible fields; using it as a **fallback** is an operational/policy decision, not a substitute for quota planning. |
| **Comment and search bias** | Top comments and search ranking reflect **platform ranking**, not ground-truth demand. `demand.py` should keep classifying signals as observed/indirect with provenance. |
| **Attribution and storage** | Store `videoId`, `channelId`, retrieval timestamps, and API response snippets needed for audit; respect retention and user deletion flows. |
| **Alternative front-ends** (Invidious, etc.) | Third-party YouTube mirrors often conflict with platform policy and operational stability. **Reject** as production dependencies; use official API + cached evidence store. |
| **LLM claims** | Models must not invent metrics. Ratings in `qualification.py` use `evidence[dim]=True` only when backing rows exist—any ML layer must preserve that contract. |

**Compliant performance patterns** Clipdesk *can* use: `viewCount`, `likeCount`, `commentCount`, publish time, duration, tags, public title/description/thumbnail URL, channel `subscriberCount` and `videoCount`—then derive **labeled heuristics** (e.g. views per day since publish, like ratio, comment density, outlier vs channel median) with uncertainty flags, never as guaranteed forecasts.

---

## Entry index (by primary use)

| # | Name | Decision |
| --- | --- | --- |
| 1 | YouTube Data API v3 | **Adopt** |
| 2 | SearXNG | **Adopt** (container) |
| 3 | PRAW (Reddit API) | **Adopt** (extend) |
| 4 | Brave Search API / connector pattern | **Defer** |
| 5 | PullPush / Arctic Shift (Reddit archives) | **Defer** |
| 6 | yt-dlp (metadata) | **Defer** |
| 7 | Invidious API | **Reject** |
| 8 | feedparser | **Defer** |
| 9 | Trafilatura | **Adopt** (optional dep) |
| 10 | sentence-transformers | **Adopt** |
| 11 | Ollama embedding models (e.g. Qwen3-Embedding) | **Adopt** (current) |
| 12 | FAISS | **Adopt** |
| 13 | hnswlib | **Adopt** (alt ANN) |
| 14 | Annoy | **Defer** |
| 15 | rank-bm25 / BM25Okapi | **Adopt** (lexical stage) |
| 16 | pgvector | **Defer** (design for) |
| 17 | MS MARCO MiniLM Cross-Encoder | **Adopt** (rerank) |
| 18 | datasketch (MinHash LSH) | **Defer** |
| 19 | simhash | **Defer** |
| 20 | spaCy | **Adopt** (light NLP) |
| 21 | BERTopic | **Adopt** |
| 22 | KeyBERT | **Adopt** |
| 23 | Top2Vec | **Defer** |
| 24 | Gensim LDA | **Reject** (for this product) |
| 25 | HDBSCAN | **Adopt** (with embeddings) |
| 26 | UMAP | **Adopt** (viz + cluster pipe) |
| 27 | scikit-learn (LOF, clustering utilities) | **Adopt** (patterns) |
| 28 | scipy / robust z-score | **Adopt** (outlier heuristics) |
| 29 | pandas | **Adopt** (metrics tables) |
| 30 | VADER (vaderSentiment) | **Defer** |
| 31 | YAKE keyword extraction | **Defer** |
| 32 | pytrends (Google Trends) | **Defer** |
| 33 | NLP “question detection” (LiRo et al. / rules) | **Adopt** (pattern) |
| 34 | Jensen–Shannon divergence on topic distributions | **Adopt** (pattern) |
| 35 | Maximal Marginal Relevance (MMR) | **Adopt** |
| 36 | Determinantal Point Processes (DPP) | **Defer** |
| 37 | xQuAD diversifying search | **Defer** |
| 38 | LightFM | **Defer** |
| 39 | RecBole | **Reject** (scope) |
| 40 | Microsoft Recommenders (library patterns) | **Defer** (patterns) |
| 41 | OpenCLIP / CLIP | **Defer** |
| 42 | CLIPScore (image–text alignment metric) | **Defer** |
| 43 | NIMA (aesthetic scoring) | **Reject** (for v1) |
| 44 | Haystack / LlamaIndex RAG frameworks | **Defer** (patterns only) |
| 45 | ColBERT (late interaction) | **Defer** |
| 46 | NetworkX + burst detection (Kleinberg-style) | **Defer** |
| 47 | Tubevital-style public outlier heuristics (paper) | **Adopt** (pattern) |
| 48 | Duplicate-detection: `creative.concept_similarity` + `semantic.dedupe` | **Adopt** (in-repo) |
| 49 | `classify_lifecycle` time-series rubric | **Adopt** (in-repo) |
| 50 | OpenAI/Google “thumbnail CTR” ML APIs | **Reject** |

---

## Competitor discovery and channel intelligence

### 1. YouTube Data API v3

- **URL:** https://developers.google.com/youtube/v3  
- **License:** Google APIs Terms of Service (not OSS)  
- **Modules:** `competitor_intel.py`, `connectors.py`, `demand.py`  
- **Relevance:** Search competitors by keyword (`search.list`), resolve handles (`channels.list`), pull public video bibliographies and stats (`videos.list`), optional comment threads for demand lanes.  
- **Decision:** **Adopt**  
- **Rationale:** Only supported path for scalable, auditable competitor evidence. Aligns with existing connector design and competitor refresh jobs. Quota budgeting is the main engineering cost, not policy risk.

### 2. SearXNG

- **URL:** https://github.com/searxng/searxng  
- **License:** AGPL-3.0  
- **Modules:** Research gateway / evidence ingestion (upstream of `competitor_intel`, `qualification` sources)  
- **Relevance:** Meta-search for “channel name + niche”, interviews, blogs, and Reddit threads citing a competitor—feeds **evidence_items**, not private YouTube metrics.  
- **Decision:** **Adopt** (separate container, JSON API)  
- **Rationale:** Already evaluated in `docs/research-gateway-oss-evaluation.md`. AGPL stays outside the Clipdesk process boundary.

### 3. PRAW (Python Reddit API Wrapper)

- **URL:** https://github.com/praw-dev/praw  
- **License:** BSD-2-Clause  
- **Modules:** `demand.py`, `connectors.py`  
- **Relevance:** Structured access to subreddit search and comment threads for **audience problems** and competitor mentions.  
- **Decision:** **Adopt** (extend existing Reddit connector)  
- **Rationale:** Official API wrapper; pairs with Clipdesk’s deterministic demand classification. OAuth secrets already part of connector key resolution.

### 4. Brave Search API (connector pattern)

- **URL:** https://brave.com/search/api/  
- **License:** Commercial API terms  
- **Modules:** `connectors.py`, evidence for `qualification.py`  
- **Relevance:** Web discovery when SearXNG engines are thin; finds competitor landing pages and forum discussions.  
- **Decision:** **Defer**  
- **Rationale:** Clipdesk already resolves `brave` keys in demand discovery; expand only after quota/cost ledger exists. Not a substitute for YouTube bibliography.

### 5. PullPush / Arctic Shift (Reddit historical archives)

- **URL:** https://github.com/Watchful1/PullPush (unofficial); Arctic Shift (third-party archive service)  
- **License:** Varies / dataset terms  
- **Modules:** `demand.py` (historical voice-of-customer)  
- **Relevance:** Long-tail audience questions without live Reddit API rate limits.  
- **Decision:** **Defer**  
- **Rationale:** Useful for backfill research, but provenance and ToS are murkier than API pulls. If used, tag signals as `INDIRECT_DEMAND` with archive metadata.

### 6. yt-dlp (metadata extraction)

- **URL:** https://github.com/yt-dlp/yt-dlp  
- **License:** Unlicense  
- **Modules:** `connectors.py` (optional enrichment)  
- **Relevance:** Rich public metadata JSON when API quota is exhausted (fields visible on watch pages).  
- **Decision:** **Defer**  
- **Rationale:** Documented in `open-source-video-research-stack-2026-12-04.md` as schema reference / emergency fallback—not primary fetch. Legal/ops review before automation.

### 7. Invidious (YouTube alternative frontend)

- **URL:** https://github.com/iv-org/invidious  
- **License:** AGPL-3.0  
- **Modules:** N/A  
- **Relevance:** Unofficial YouTube API mirror.  
- **Decision:** **Reject**  
- **Rationale:** Policy instability, breakage risk, and misalignment with Clipdesk’s “legitimate sources only” gate (`fabricated_evidence`, `evidence_quality`).

### 8. feedparser

- **URL:** https://github.com/kurtmckee/feedparser  
- **License:** BSD-2-Clause  
- **Modules:** Evidence ingestion for competitor blogs/podcasts  
- **Relevance:** Competitor **off-YouTube** content calendars (RSS).  
- **Decision:** **Defer**  
- **Rationale:** Gateway evaluation recommends measuring malformed-feed rate first; low coupling to YouTube opportunity cards.

---

## Content similarity and near-duplicate detection

### 9. sentence-transformers

- **URL:** https://github.com/UKPLab/sentence-transformers  
- **License:** Apache-2.0  
- **Modules:** `semantic.py`, `qualification.py` (`_distinctiveness`, `creative.concept_similarity`)  
- **Relevance:** Dense embeddings for title+angle+premise clustering; stronger than token Jaccard for paraphrase duplicates in opportunity slates.  
- **Decision:** **Adopt**  
- **Rationale:** Fits local/Mac inference story; can run beside Ollama embeddings with a single `embed()` backend switch. Keeps deterministic fallback when model unavailable (already in `semantic.py`).

### 10. Ollama embedding models (e.g. Qwen3-Embedding)

- **URL:** https://ollama.com/search?c=embedding  
- **License:** Model-specific (check each weights license)  
- **Modules:** `semantic.py` (current default path)  
- **Relevance:** Local embeddings without PyTorch stack in API process.  
- **Decision:** **Adopt** (continue)  
- **Rationale:** Already integrated; prioritize reliability/timeouts over switching models frequently.

### 11. FAISS (Facebook AI Similarity Search)

- **URL:** https://github.com/facebookresearch/faiss  
- **License:** MIT  
- **Modules:** `semantic.py`, evidence dedupe at scale, competitor video similarity  
- **Relevance:** Fast nearest-neighbor for thousands of cached titles/transcripts per channel.  
- **Decision:** **Adopt**  
- **Rationale:** Industry standard ANN; index persisted on disk per channel. Batch reindex on evidence ingest.

### 12. hnswlib

- **URL:** https://github.com/nmslib/hnswlib  
- **License:** Apache-2.0  
- **Modules:** Same as FAISS  
- **Relevance:** Lightweight HNSW implementation; simpler deploy than full FAISS GPU builds.  
- **Decision:** **Adopt** (alternative ANN backend)  
- **Rationale:** Prefer when dependency weight matters; abstract behind `semantic.index_*` interface.

### 13. Annoy

- **URL:** https://github.com/spotify/annoy  
- **License:** Apache-2.0  
- **Modules:** `semantic.py`  
- **Relevance:** Memory-mapped ANN for read-heavy similarity queries.  
- **Decision:** **Defer**  
- **Rationale:** Fine for static indexes; less flexible than hnswlib/FAISS for frequent updates to evidence store.

### 14. rank-bm25 (BM25Okapi)

- **URL:** https://github.com/dorianbrown/rank_bm25  
- **License:** Apache-2.0  
- **Modules:** `semantic.py` rerank pipeline, evidence search  
- **Relevance:** Lexical first stage for competitor title matching and creator idea search.  
- **Decision:** **Adopt**  
- **Rationale:** Complements embeddings (hybrid retrieval). Cheap, deterministic, explainable—matches editorial audit needs.

### 15. datasketch (MinHash LSH)

- **URL:** https://github.com/ekzhu/datasketch  
- **License:** MIT  
- **Modules:** `connectors.dedupe`, bulk ingest  
- **Relevance:** Sublinear near-duplicate detection on URLs/snippets before embedding spend.  
- **Decision:** **Defer**  
- **Rationale:** Useful at very large ingest; Clipdesk’s current scale may not need LSH yet.

### 16. simhash

- **URL:** https://github.com/1e0ng/simhash (Python)  
- **License:** MIT  
- **Modules:** Ingest dedupe  
- **Relevance:** Near-duplicate web evidence detection.  
- **Decision:** **Defer**  
- **Rationale:** Overlaps MinHash; only adopt if profiling shows embedding cost bottleneck.

### 17. MS MARCO MiniLM Cross-Encoder (sentence-transformers)

- **URL:** https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-6-v2  
- **License:** Apache-2.0  
- **Modules:** `semantic.rerank`, matching evidence to opportunity premises  
- **Relevance:** Second-stage rerank after bi-encoder retrieval—improves “does this source support this card?” without LLM calls.  
- **Decision:** **Adopt** (narrow queries, top-k ≤ 50)  
- **Rationale:** Direct upgrade path for `rerank()`; keep cross-encoder off hot path for full corpus.

### 18. ColBERT (late interaction retrieval)

- **URL:** https://github.com/stanford-futuredata/ColBERT  
- **License:** MIT  
- **Modules:** Long-term IR for transcript search  
- **Relevance:** Fine-grained token-level matching for “where in transcript does audience ask X?”  
- **Decision:** **Defer**  
- **Rationale:** Heavy index size and serving complexity; transcripts in Clipdesk are not yet a first-class ANN corpus.

---

## Audience demand and question intelligence

### 19. Trafilatura

- **URL:** https://github.com/adbar/trafilatura  
- **License:** GPL-3.0  
- **Modules:** Research gateway → evidence text for `demand.py` / `qualification.py`  
- **Relevance:** Clean article body extraction for indirect demand (forums, blogs)—not confused with on-topic mentions.  
- **Decision:** **Adopt** (optional pinned extra; separate process if GPL concerns)  
- **Rationale:** Gateway OSS evaluation approved with thread-safety caveats. Feeds **evidence_quality**, not raw HTML dumps.

### 20. BERTopic

- **URL:** https://github.com/MaartenGr/BERTopic  
- **License:** MIT  
- **Modules:** `demand.py`, topic suggestions UI, `opportunities.py` pack clustering  
- **Relevance:** Cluster YouTube comments, Reddit threads, and evidence titles into **named audience themes** with c-TF-IDF labels.  
- **Decision:** **Adopt**  
- **Rationale:** Strong fit for “what are people arguing about this week?” without predicting views. Output is hypotheses with member evidence ids.

### 21. KeyBERT

- **URL:** https://github.com/MaartenGr/KeyBERT  
- **License:** MIT  
- **Modules:** `demand.py` subject tagging  
- **Relevance:** Keyword/keyphrase extraction aligned with embedding space—helps `demand.classify` match questions to channel interests.  
- **Decision:** **Adopt**  
- **Rationale:** Lightweight; pairs with BERTopic or standalone for signal `subject` fields.

### 22. spaCy (small English models)

- **URL:** https://github.com/explosion/spaCy  
- **License:** MIT (library); model licenses vary  
- **Modules:** `demand.py`, `competitor_intel.py` (NER for tools/products in titles)  
- **Relevance:** Entity cues for specificity scoring alignment with `qualification.specificity` and `creative.names_subject`.  
- **Decision:** **Adopt** (small model, batch offline)  
- **Rationale:** Deterministic-ish NLP layer that does not replace gates; improves audience question parsing.

### 23. VADER sentiment (vaderSentiment)

- **URL:** https://github.com/cjhutto/vaderSentiment  
- **License:** MIT  
- **Modules:** Comment tone features (optional)  
- **Relevance:** Detect frustration/demand intensity in comments.  
- **Decision:** **Defer**  
- **Rationale:** Sentiment ≠ demand; risk of false urgency. If used, never auto-rates `timeliness` without dates.

### 24. YAKE (Yet Another Keyword Extractor)

- **URL:** https://github.com/LIAAD/yake  
- **License:** GPL-3.0  
- **Modules:** Keyword fallback without embeddings  
- **Relevance:** Unsupervised keyphrases for evidence summaries.  
- **Decision:** **Defer**  
- **Rationale:** KeyBERT + BM25 cover most cases; GPL friction similar to Trafilatura.

### 25. pytrends (unofficial Google Trends)

- **URL:** https://github.com/GeneralMills/pytrends  
- **License:** Apache-2.0 (library); Google ToS apply  
- **Modules:** `shared/editorial.classify_lifecycle` supplementary feature  
- **Relevance:** Relative search interest trajectories for **timeliness** hypotheses.  
- **Decision:** **Defer**  
- **Rationale:** Unofficial API breaks often; if adopted, treat as `INDIRECT_DEMAND` with high uncertainty—not evidenced timeliness alone.

### 26. Question detection (research pattern)

- **URL:** Li & Roth (2006) question taxonomy; modern rule+classifier hybrids (e.g. “?” + WH + modal heuristics)  
- **License:** N/A (methods)  
- **Modules:** `demand.py` (already extracts comment questions)  
- **Relevance:** Prioritize **UNANSWERED_AUDIENCE_QUESTION** in `qualification.classify_opportunity`.  
- **Decision:** **Adopt** (pattern—extend deterministic rules before ML)  
- **Rationale:** Matches Clipdesk’s “extraction is deterministic” comment in `demand.py`; ML optional later.

### 27. Top2Vec

- **URL:** https://github.com/ddangelov/Top2Vec  
- **License:** Apache-2.0  
- **Modules:** Topic discovery alternative  
- **Relevance:** Joint embedding of documents and words for topic labels.  
- **Decision:** **Defer**  
- **Rationale:** BERTopic + KeyBERT is sufficient; two topic frameworks increase maintenance.

### 28. Gensim LDA

- **URL:** https://github.com/piskvorky/gensim  
- **License:** LGPL-2.1  
- **Modules:** N/A  
- **Relevance:** Classical topic modeling on bag-of-words.  
- **Decision:** **Reject** (for this product)  
- **Rationale:** Weaker on short YouTube titles/comments than embedding topics; LGPL + stale UX for editors.

---

## Video performance patterns (public metrics only)

### 29. pandas

- **URL:** https://github.com/pandas-dev/pandas  
- **License:** BSD-3-Clause  
- **Modules:** Metrics store analytics for evidence dashboards  
- **Relevance:** Rolling medians, views-per-day, channel-relative outliers on **public** counts.  
- **Decision:** **Adopt**  
- **Rationale:** Standard tooling for labeled heuristics; output feeds `qualification` evidence flags, not scores directly from ML.

### 30. scipy / robust z-score (median absolute deviation)

- **URL:** https://github.com/scipy/scipy  
- **License:** BSD-3-Clause  
- **Modules:** Competitor outlier labeling in `competitor_intel.py` extensions  
- **Relevance:** Flag “this video over-performed vs channel baseline” using `viewCount` and age.  
- **Decision:** **Adopt** (pattern)  
- **Rationale:** Transparent statistics; document as **heuristic**, with `uncertainty` when sample size small—same spirit as existing `competitor_intel` uncertainty block.

### 31. scikit-learn (Isolation Forest, LOF)

- **URL:** https://github.com/scikit-learn/scikit-learn  
- **License:** BSD-3-Clause  
- **Modules:** Optional multivariate outlier on {views/day, likes/view, comments/view}  
- **Relevance:** Detect unusual public engagement shapes.  
- **Decision:** **Adopt** (patterns only; default off)  
- **Rationale:** Must not auto-reject opportunities; use to **annotate** evidence items for editors.

### 32. “Outlier video” heuristic (industry pattern)

- **URL:** N/A (creator analytics education; public stats only)  
- **License:** N/A  
- **Modules:** `qualification` evidence for `verified_current_demand`  
- **Relevance:** Videos with high views/day relative to channel size suggest topic pull.  
- **Decision:** **Adopt** (pattern, in-house)  
- **Rationale:** Aligns with open-source stack doc; never equate to predicted performance of new video.

### 33. NIMA (Neural Image Assessment)

- **URL:** https://github.com/yunxiaoshi/Neural-IMage-Assessment (various implementations)  
- **License:** Varies  
- **Modules:** Thumbnail technical quality  
- **Relevance:** Aesthetic scoring of thumbnail stills.  
- **Decision:** **Reject** (for v1)  
- **Rationale:** Does not measure click fit; heavy CV stack. `opportunities.py` thumbnail field is **creative tension**, not aesthetic ML score.

### 34. OpenAI / vendor “CTR prediction” APIs

- **URL:** N/A  
- **License:** N/A  
- **Modules:** N/A  
- **Relevance:** Marketing analytics products claiming CTR inference.  
- **Decision:** **Reject**  
- **Rationale:** Violates product boundary; private labels unavailable—would force fabricated confidence.

---

## Topic discovery, clustering, and lifecycle

### 35. HDBSCAN

- **URL:** https://github.com/scikit-learn-contrib/hdbscan  
- **License:** BSD-3-Clause  
- **Modules:** Clustering pipeline with BERTopic / custom  
- **Relevance:** Density-based clusters without fixing k—good for messy comment corpora.  
- **Decision:** **Adopt**  
- **Rationale:** Natural companion to sentence embeddings for interest-level theme maps.

### 36. UMAP

- **URL:** https://github.com/lmcinnes/umap  
- **License:** BSD-3-Clause  
- **Modules:** Visualization + optional dimensionality reduction before clustering  
- **Relevance:** 2D maps for UI “topic weather” on research screens.  
- **Decision:** **Adopt**  
- **Rationale:** Explainability for creators; keep training offline/batch.

### 37. Jensen–Shannon divergence on topic distributions

- **URL:** Lin (1991); standard implementation in SciPy (`scipy.spatial.distance.jensenshannon`)  
- **License:** N/A  
- **Modules:** `qualification` originality vs competitor corpus  
- **Relevance:** Measure whether a proposed premise sits in a **saturated** topic cluster vs sparse region.  
- **Decision:** **Adopt** (pattern)  
- **Rationale:** Feeds `originality_differentiation` **rating input**, not automatic gate—preserves human+evidence workflow.

### 38. Kleinberg burst detection (automated discovery of spikes)

- **URL:** Classic burst model; implementations in academic toolkits  
- **License:** N/A  
- **Modules:** `shared/editorial.classify_lifecycle`  
- **Relevance:** Detect accelerating mention rates in evidence timestamps.  
- **Decision:** **Defer**  
- **Rationale:** `classify_lifecycle` already implements explicit lifecycle rubric; add burst only if evidence density justifies.

### 39. NetworkX

- **URL:** https://github.com/networkx/networkx  
- **License:** BSD-3-Clause  
- **Modules:** Co-citation graphs between evidence sources  
- **Relevance:** Topic discovery via shared URLs/entities across competitors.  
- **Decision:** **Defer**  
- **Rationale:** Interesting for v2 “ecosystem map”; not required for daily opportunity slate.

### 40. In-repo lifecycle classifier (`classify_lifecycle`)

- **URL:** `shared/editorial.py`  
- **License:** Clipdesk  
- **Modules:** `api/app/editorial.py`, qualification timeliness inputs  
- **Relevance:** Deterministic EMERGING/ACCELERATING/SATURATED labels from time series of comparable observations.  
- **Decision:** **Adopt** (continue)  
- **Rationale:** Correct place for trend logic—no ML black box.

---

## Novelty detection and originality

### 41. In-repo distinctiveness (`_distinctiveness`, `creative.concept_similarity`)

- **URL:** `api/app/qualification.py`, `api/app/creative.py`  
- **License:** Clipdesk  
- **Modules:** Gates near-duplicate ideas vs channel catalog  
- **Relevance:** Core **novelty** without ML.  
- **Decision:** **Adopt** (continue; extend with embeddings)  
- **Rationale:** Already blocks slate repeats in `opportunities.py`; embedding similarity should augment token overlap, not replace gates.

### 42. `semantic.dedupe` / `semantic.rerank`

- **URL:** `api/app/semantic.py`  
- **License:** Clipdesk  
- **Modules:** Opportunity slate, research ingest  
- **Relevance:** Near-duplicate evidence and premise clustering.  
- **Decision:** **Adopt** (continue)  
- **Rationale:** Graceful degradation when embeddings fail matches product reliability goals.

### 43. One-class SVM / sklearn novelty detection

- **URL:** scikit-learn `sklearn.svm.OneClassSVM`, `sklearn.covariance.EllipticEnvelope`  
- **License:** BSD-3-Clause  
- **Modules:** Experimental “premise unlike past channel ideas”  
- **Relevance:** Unsupervised boundary around creator’s historical concepts.  
- **Decision:** **Defer**  
- **Rationale:** Hard to explain to creators; risk of false `unacceptable_originality_risk`. Prefer explicit similarity scores.

### 44. Ephemeral novelty (temporal evidence gap)

- **URL:** N/A (editorial rule)  
- **License:** N/A  
- **Modules:** `qualification.classify_opportunity` → `CONTENT_GAP_HYPOTHESIS`  
- **Relevance:** Few cited sources ⇒ hypothesis class, not proven gap.  
- **Decision:** **Adopt** (continue)  
- **Rationale:** Honest uncertainty beats ML “novelty score.”

---

## Creative recommendation and slate composition

### 45. Maximal Marginal Relevance (MMR)

- **URL:** Carbonell & Goldstein (1998); common IR textbooks  
- **License:** N/A  
- **Modules:** `opportunities.py` slate selection (archetype + semantic diversity)  
- **Relevance:** Pick 5–6 cards that each score high while penalizing redundancy to already-picked premises.  
- **Decision:** **Adopt**  
- **Rationale:** Complements existing archetype mix and repeat checks (`distinct` list)—cheap, explainable diversity without collaborative filtering.

### 46. Determinantal Point Processes (DPP)

- **URL:** Kulesza & Taskar surveys; e.g. `https://github.com/gartland/dpp` (community libs)  
- **License:** Varies  
- **Modules:** Slate diversity upgrade  
- **Relevance:** Principled diverse subsets from similarity kernel.  
- **Decision:** **Defer**  
- **Rationale:** MMR likely sufficient for 5–6 cards; DPP adds implementation and tuning burden.

### 47. xQuAD (diversified search)

- **URL:** Carbonell et al.; IR literature  
- **License:** N/A  
- **Modules:** Research result diversification  
- **Relevance:** Diversify evidence URLs shown to model in `build_pack`.  
- **Decision:** **Defer**  
- **Rationale:** Pack already caps per-interest evidence; revisit if model collapse from redundant sources observed.

### 48. LightFM

- **URL:** https://github.com/lyst/lightfm  
- **License:** MIT  
- **Modules:** Per-creator preference learning  
- **Relevance:** Hybrid CF for “this creator clicks research on X” from dismiss/save actions.  
- **Decision:** **Defer**  
- **Rationale:** Sparse interaction data early on; rules + creative memory safer. Revisit with opt-in outcome learning.

### 49. RecBole

- **URL:** https://github.com/RUCAIBox/RecBole  
- **License:** MIT  
- **Modules:** N/A  
- **Relevance:** Large recommender systems benchmark framework.  
- **Decision:** **Reject** (scope)  
- **Rationale:** Massive ML framework misaligned with deterministic editorial core and small-team ops.

### 50. Microsoft Recommenders (patterns)

- **URL:** https://github.com/recommenders-team/recommenders  
- **License:** MIT  
- **Modules:** Reference architectures only  
- **Relevance:** Evaluation metrics for ranking/diversity offline.  
- **Decision:** **Defer** (patterns)  
- **Rationale:** Useful if Clipdesk later logs explicit editor choices for offline eval—not for production dependency.

### 51. Haystack / LlamaIndex

- **URL:** https://github.com/deepset-ai/haystack ; https://github.com/run-llama/llama_index  
- **License:** Apache-2.0  
- **Modules:** RAG orchestration  
- **Relevance:** Pipelines for “answer from evidence pack” with citations.  
- **Decision:** **Defer** (patterns only)  
- **Rationale:** Clipdesk already enforces JSON-schema model calls in `opportunities.py`; full RAG frameworks add weight. Copy **cite-by-id** patterns only.

---

## Information retrieval stack

### 52. pgvector

- **URL:** https://github.com/pgvector/pgvector  
- **License:** PostgreSQL License  
- **Modules:** Postgres-backed vector search for `evidence_items`  
- **Relevance:** Single-store hybrid SQL + vector for channel-scoped retrieval.  
- **Decision:** **Defer** (design schemas for it now)  
- **Rationale:** Gateway evaluation “LATER”; requires stable embedding pipeline on Mac worker.

### 53. PostgreSQL full-text search (built-in)

- **URL:** https://www.postgresql.org/docs/current/textsearch.html  
- **License:** PostgreSQL License  
- **Modules:** Lexical retrieval before ANN  
- **Relevance:** Fast title/url search for competitor bibliography matching (`competitor_intel._matched_evidence`).  
- **Decision:** **Adopt** (incremental)  
- **Rationale:** Zero new deps; complements BM25 in Python for smaller stores.

### 54. ColBERTv2 / RAGatouille (if deferred ColBERT adopted)

- **URL:** https://github.com/AnswerDotAI/RAGatouille  
- **License:** Apache-2.0  
- **Modules:** Future transcript IR  
- **Relevance:** Easier ColBERT indexing.  
- **Decision:** **Defer**  
- **Rationale:** Depends on transcript corpus investment.

---

## Title, hook, and thumbnail evaluation

### 55. In-repo title/hook heuristics (`competitor_intel`, `creative.GENERIC_TITLE`)

- **URL:** `api/app/competitor_intel.py`, `api/app/creative.py`  
- **License:** Clipdesk  
- **Modules:** Packaging intelligence, competitor format cues  
- **Relevance:** Deterministic patterns (question titles, how-to, curiosity gap hooks) already extracted for competitor profiles.  
- **Decision:** **Adopt** (extend pattern library from evidence)  
- **Rationale:** Aligns with `hook_packaging_potential` dimension without claiming CTR.

### 56. `qualification.specificity` / `creative.title_specificity`

- **URL:** `api/app/qualification.py`, `api/app/creative.py`  
- **License:** Clipdesk  
- **Modules:** Gate generic premises  
- **Relevance:** Penalize guide/tutorial packaging lacking concrete subject.  
- **Decision:** **Adopt** (continue)  
- **Rationale:** Better than learned CTR models for Clipdesk’s creative integrity gates.

### 57. OpenCLIP / CLIP (image–text)

- **URL:** https://github.com/mlfoundations/open_clip  
- **License:** MIT  
- **Modules:** Thumbnail vs title **alignment** check  
- **Relevance:** Score whether thumbnail image correlates with title/premise text (not clicks).  
- **Decision:** **Defer**  
- **Rationale:** Could flag “thumbnail repeats title words” violations from `opportunities.py` CARD_FIELDS; run offline on single still URL from YouTube API.

### 58. CLIPScore metric

- **URL:** Hessel et al., “CLIPScore: A Reference-free Evaluation Metric for Image Captioning” (EMNLP 2021)  
- **License:** N/A (paper + open implementations)  
- **Modules:** Optional packaging QA  
- **Relevance:** Reference-free alignment suitable for audit logs.  
- **Decision:** **Defer**  
- **Rationale:** Only after OpenCLIP ops path defined; never merge into editorial score without human-visible explanation.

### 59. Thumbnail OCR (pytesseract / easyocr)

- **URL:** https://github.com/tesseract-ocr/tesseract ; https://github.com/JaidedAI/EasyOCR  
- **License:** Apache-2.0  
- **Modules:** Detect title text baked into thumbnail  
- **Relevance:** Enforce “thumbnail shows tension, not title words” from opportunity card spec.  
- **Decision:** **Defer**  
- **Rationale:** Useful deterministic defect; OCR error handling needed for stylized gaming thumbnails.

### 60. Learned thumbnail CTR models (e.g. historical YouTube CTR benchmarks)

- **URL:** Various academic/industrial papers  
- **License:** N/A  
- **Modules:** N/A  
- **Relevance:** Predict click-through from pixels.  
- **Decision:** **Reject**  
- **Rationale:** Requires private labels; incompatible with Clipdesk ethics and API surface.

---

## Prioritized adoption roadmap (12 months)

1. **Quota-aware YouTube connector hardening** — batch `videos.list` / `commentThreads.list`, persist metrics beside evidence (`Adopt` #1).  
2. **Hybrid retrieval** — BM25 + `semantic.py` embeddings + FAISS/hnswlib per channel (`Adopt` #9–12, #14–15).  
3. **MMR slate selection** — wire into `opportunities.py` after gates (`Adopt` #45).  
4. **BERTopic + KeyBERT batch jobs** on stored comments/evidence (`Adopt` #20–21).  
5. **Cross-encoder rerank** for “source supports card?” (`Adopt` #17).  
6. **Labeled public outlier annotations** on evidence (`Adopt` #29–32).  
7. **pgvector** when embedding volume justifies (`Defer` #52).  
8. **Optional CLIP thumbnail alignment** as defect-only signal (`Defer` #57–58).

---

## Document metadata

- **Entry count:** 60 numbered techniques/projects/patterns (see index).  
- **Primary adopt recommendations:** YouTube Data API v3, SearXNG (container), PRAW extension, sentence-transformers + ANN, BM25 hybrid, BERTopic/KeyBERT, MMR diversity, scipy/sklearn **labeled** public outlier patterns, in-repo gates/classifiers.  
- **Primary rejects:** Invidious, RecBole, NIMA-for-CTR-proxy, any private analytics/CTR prediction, Gensim LDA as core topic engine.  
- **Related internal docs:** `docs/research/open-source-video-research-stack-2026-12-04.md`, `docs/research-gateway-oss-evaluation.md`, `shared/editorial.py`, `docs/ALGORITHM_SPECIFICATION.md` (if present).