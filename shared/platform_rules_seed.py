"""Curated platform-rule seed, grounded in cited public documentation.

Evidence classes: A official documentation/policy · B peer-reviewed ·
C reproducible engineering · D credible creator experiment · E anecdotal
hypothesis. Statements paraphrase the cited document; they do not claim access to
any proprietary ranking system. Weights are Clipdesk's own editorial weights,
configurable by the creator, never presented as platform facts.
"""
from __future__ import annotations

VERIFIED_AT = "2026-11-28"
REVIEW_DUE = "2027-05-28"

RULES: list[dict] = [
    {
        "slug": "yt_longform_audience_relevance",
        "platform": "youtube", "format": "long_form", "category": "audience_relevance",
        "statement": "Match the video to the viewers it is meant for: YouTube documents that recommendations and search results are personalised from watch and search history.",
        "evidence_level": "A",
        "source_urls": ["https://support.google.com/youtube/answer/141805"],
        "enforcement_type": "EDITORIAL_GUIDELINE", "default_weight": 1.0,
        "limitations": "Platform description, not a published weight or formula.",
    },
    {
        "slug": "yt_longform_originality",
        "platform": "youtube", "format": "long_form", "category": "originality",
        "statement": "Do not rebroadcast or lightly repackage existing content; monetisation policies distinguish original work with added value from repeats.",
        "evidence_level": "A",
        "source_urls": ["https://support.google.com/youtube/answer/1311392"],
        "enforcement_type": "POLICY_GATE", "default_weight": 1.0,
        "limitations": "Policy text is high level; case-by-case decisions belong to the platform.",
    },
    {
        "slug": "yt_shorts_comprehension",
        "platform": "youtube", "format": "shorts", "category": "immediate_comprehension",
        "statement": "Shorts are discovered in a separate feed; make the subject understandable in the first moments without external context.",
        "evidence_level": "A",
        "source_urls": ["https://support.google.com/youtube/answer/11914225"],
        "enforcement_type": "EDITORIAL_GUIDELINE", "default_weight": 1.0,
        "limitations": "Documentation describes discovery surfaces, not ranking weights.",
    },
    {
        "slug": "yt_shorts_self_contained_payoff",
        "platform": "youtube", "format": "shorts", "category": "payoff",
        "statement": "Clipdesk editorial hypothesis: a Short that resolves its promise inside itself is more useful than one that points at another video.",
        "evidence_level": "E",
        "source_urls": [],
        "enforcement_type": "EXPERIMENTAL_HYPOTHESIS", "default_weight": 0.5,
        "limitations": "Hypothesis awaiting human-labelled validation; no official confirmation.",
    },
    {
        "slug": "yt_live_discovery",
        "platform": "youtube", "format": "live", "category": "discovery",
        "statement": "Live streams appear in dedicated live surfaces as well as in recommendations; state clearly what a live session will cover before it starts.",
        "evidence_level": "A",
        "source_urls": ["https://support.google.com/youtube/answer/141805"],
        "enforcement_type": "EDITORIAL_GUIDELINE", "default_weight": 0.8,
        "limitations": "Same source as long-form discovery; live-specific detail is limited.",
    },
    {
        "slug": "tiktok_viewer_relevance",
        "platform": "tiktok", "format": "short_video", "category": "viewer_relevance",
        "statement": "TikTok documents interest-based delivery; the opening must signal who the video is for.",
        "evidence_level": "A",
        "source_urls": ["https://support.tiktok.com/"],
        "enforcement_type": "EDITORIAL_GUIDELINE", "default_weight": 1.0,
        "limitations": "Creator-support documentation is general; no algorithmic detail.",
    },
    {
        "slug": "instagram_native_presentation",
        "platform": "instagram", "format": "reels", "category": "native_presentation",
        "statement": "Publish Reels as vertical, natively presented video; watermarked re-uploads from other apps are treated as lower quality.",
        "evidence_level": "A",
        "source_urls": ["https://developers.facebook.com/docs/"],
        "enforcement_type": "EDITORIAL_GUIDELINE", "default_weight": 0.8,
        "limitations": "General platform guidance; specifics change, re-verify at review date.",
    },
    {
        "slug": "yt_derived_metrics_approval",
        "platform": "youtube", "format": "all", "category": "compliance",
        "statement": "Creating additional derived metrics or retaining data beyond ordinary conditions requires the applicable approval; standard mode shows authorised native statistics only.",
        "evidence_level": "A",
        "source_urls": ["https://developers.google.com/youtube/terms/derived-metrics-policy"],
        "enforcement_type": "POLICY_GATE", "default_weight": 1.0,
        "limitations": "Mandatory gate; cannot be disabled by an editorial preference.",
    },
    {
        "slug": "yt_synthetic_content_disclosure",
        "platform": "youtube", "format": "all", "category": "disclosure",
        "statement": "Synthetic or AI-generated content that could be mistaken for real may require a disclosure label.",
        "evidence_level": "A",
        "source_urls": ["https://support.google.com/youtube/answer/14328491"],
        "enforcement_type": "POLICY_GATE", "default_weight": 1.0,
        "limitations": "Mandatory gate; disclosure requirements evolve, re-verify at review date.",
    },
    {
        "slug": "platform_access_policy",
        "platform": "all", "format": "all", "category": "access_policy",
        "statement": "Use official APIs within their terms and quotas; do not circumvent restrictions or scrape in place of a restricted API.",
        "evidence_level": "A",
        "source_urls": ["https://developers.google.com/youtube/terms/developer-policies"],
        "enforcement_type": "POLICY_GATE", "default_weight": 1.0,
        "limitations": "Applies to every platform adapter, including future ones.",
    },
]
