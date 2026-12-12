---
name: Invention preparation
version: 1.0.0
summary: Turns a selected concept into a buildable one-screen invention with exact functionality, a simple visual design, a ready-to-paste build prompt, demonstration steps, recording opportunities, a test procedure and, where the mechanism allows, a working self-contained demo.
model: none
---

# Invention preparation

`invention-preparation` · v1.0.0 · no model.

## What it decides

The assisted-preparation half of creative invention. `api/app/invention_package.py`
reads the stored concept and recording preferences and produces the package that
answers "what exactly do I build, and how do I know it works before I roll
camera?" It is deterministic: no model call, no invented result.

## Inputs

idea (title, concept premise/demonstration/visible_result/mechanism), recording preferences

## Outputs

`GET /execution/ideas/{id}/invention` → package; `POST /execution/ideas/{id}/prepare`
→ package plus a preview path; `GET /execution/preview/{token}` → the static demo.

Package fields: minimum viable invention, exact functionality, simple visual
design, tools, ready-to-paste coding-agent prompt, demonstration steps, recording
opportunities, test procedure, and an honest `demo.available` flag.

## Model routing

none — deterministic only

## Evidence requirements

the stored concept and script; the demo is a template parameterised by the
concept's own words

## Validation rules

the demo is only offered for mechanisms with a real self-contained widget; every
other mechanism reports `demo.available = false` and ships the build prompt
instead of a fake interaction

## Failure handling

a mechanism without a widget is a visible "no demo", never a stub; the preview
serves a static file with a strict CSP, and generated code never runs on the server

## Known limitations

one HTML file per demo; no backend, no network, no access to creator data. A
demo is a demonstration, not a promised result.

## Success metrics

concepts with a prepared demo, time from selection to a working screen

## Fixtures

tests/unit/test_invention_package.py

Code target: `app.invention_package:invention_package`.
