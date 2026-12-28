# Clipdesk brand kit

Clipdesk is open source (MIT). You are welcome to use these assets to write
about, review or link to Clipdesk. Please do not alter the mark, and do not use
it to suggest that Breakthrough Pulse endorses your product.

## Files

| File | Use |
| --- | --- |
| `clipdesk-mark.svg` | The mark on light backgrounds |
| `clipdesk-mark-on-dark.svg` | The mark on dark backgrounds |
| `clipdesk-app-icon.svg` | App icon and favicon master: the mark on the lime tile |
| `clipdesk-app-icon-16.svg` | The 16px favicon form: the dot is dropped |
| `clipdesk-app-icon-512.png` | The app icon as a full-bleed 512px tile |
| `clipdesk-lockup-light.png`, `clipdesk-lockup-dark.png` | Mark + wordmark |
| `og-default.png`, `og-film.png`, `og-open-source.png` | 1200 × 630 link previews |

## Colour

| Name | Hex | Role |
| --- | --- | --- |
| Porcelain | `#F5F2EA` | background |
| Graphite | `#151515` | ink, dark sections |
| Electric lime | `#D4FF45` | highlighter, primary action (never body text on porcelain) |
| Coral | `#FF725E` | accent |
| Lavender | `#B9A7FF` | accent |

## Type

Bricolage Grotesque (display, width 88) and Instrument Serif Italic (one
emphasised word per headline), both SIL Open Font License 1.1. Geist for text.

## The mark

Two hemispheres — research on the left, invention on the right — and the live
thought between them. Keep clear space of half the mark's width on every side.

The app icon puts the same mark on a lime tile so it reads on both light and
dark browser chrome. At 16px the dot cannot resolve: a one-pixel dot inside a
lime slot reads as the letter H, so `clipdesk-app-icon-16.svg` drops it and
lets the negative space between the hemispheres carry the mark. From 32px up,
use the dot.

The favicon set is generated from these two SVGs by
`scripts/build_favicon.py`; do not hand-edit `favicon.ico` or the PNGs.
