# Sentinel Looks Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Four looks for the Sentinel (`classic`, `red`, `orb`, `cloud`), picked by one click in the Control Center.

**Architecture:** `SentinelPainter` keeps the shared parts (spin, blink, breathing, warp) and takes a base colour. `CloudPainter` in `sentinel/looks.py` replaces the body with OpenUltron's loops. `SentinelWindow` swaps its painter when the `look` setting changes.

**Tech Stack:** Python 3.12, PySide6, numpy, plain HTML/CSS/JS.

**Spec:** `docs/superpowers/specs/2026-12-29-sentinel-looks-design.md`

## Global Constraints
- Look names, in card order: `classic`, `red`, `orb`, `cloud`. Unknown or missing means `classic`.
- `classic` must draw exactly what it draws today.
- Amber is "needs you" in every look; the red is (255, 44, 32).
- Loop files are OpenUltron's, byte for byte: idle, hearing, thinking, speaking. Frame delays 140, 70, 70, 70 ms.
- A missing or unreadable loop means Red Sentinel and one printed line, never a crash.
- No new downloads. numpy is already installed; list it in `requirements-sentinel.txt`.

## Review Focus
- Switching look while he is speaking, warping or amber: the new look shows the current mood at once. (Task 2)
- Largest (300) and smallest (60) size: the cloud stays inside its canvas. (Task 2)
- "Save Sentinel" on a page opened before the look changed elsewhere: it doesn't put the old look back. (Task 3)
- Picking a look with unsaved edits in the Sentinel tab: the edits stay. (Task 3)
- Picking a look while the Sentinel is off or not running: it is saved, and the page says when it will show. (Task 3)

### Task 1: The look setting and the red body
**Files:** modify `sentinel/settings.py`, `sentinel/render.py`; test `tests/sentinel/test_settings.py`, `test_render.py`

**Interfaces (produces):** `settings.SENTINEL_LOOKS: tuple[str, ...]`; `SentinelSettings.look: str`; `render.RED`; `SentinelPainter(seed=7, colour=CYAN)`; `SentinelPainter.paint(..., warp=None, mood="idle")`; `render_to_image(..., warp=None, mood="idle")`; overridable `_paint_body(p, cx, cy, R, look, gaze, t, dt, voice, mood)`; `_paint_glow`, `_paint_net`, `_paint_eye`.

- [ ] Tests: `look` defaults to `classic`; bad values (`"blue"`, 4, None) give `classic`; it survives `merge_sentinel_config` when not mentioned; the red painter's average colour is red in idle and amber in alert; classic pixels equal a saved hash of today's render for all five moods.
- [ ] Watch them fail, implement, watch them pass, commit `feat(sentinel): a look setting and a red body`.

### Task 2: The red orb and the red cloud
**Files:** create `sentinel/looks.py`, `sentinel/loops/*.webp`; modify `sentinel/app.py`, `requirements-sentinel.txt`, `THIRD_PARTY_NOTICES.md`; test `tests/sentinel/test_looks.py`

**Interfaces (produces):** `make_painter(look: str) -> SentinelPainter`; `CloudPainter(eye: bool)`; `SentinelWindow.wear(look)`; `SentinelTray.wear(painter)`.

- [ ] Tests: each look draws in each mood; needs-you is amber for all; cloud thinking is red and orb thinking golden; the orb ignores gaze and the cloud follows it; a new painter shows its first mood at once; moods fade (halfway between after a short step); loop corners stay transparent; nothing touches the canvas edge at 60 and 300; no grey left in the orb's halo; a missing, empty or damaged loop gives the red painter and one line; the window swaps painter and tray icon when the setting changes, and only then.
- [ ] Watch them fail, implement, watch them pass, commit `feat(sentinel): red orb and red cloud looks`.

### Task 3: The picker
**Files:** create `scripts/make_look_previews.py`, `ui/control_center/looks/*.webp`; modify `core/control_center.py`, `ui/control_center/{index.html,app.js,styles.css}`, `README.md`; test `tests/test_control_center_sentinel.py`

- [ ] Tests: posting `{"sentinel": {"look": "cloud"}}` changes only the look; every name in `SENTINEL_LOOKS` has a card and a preview served as `image/webp`; the Save payload in `app.js` doesn't send `look`.
- [ ] Watch them fail, implement, watch them pass, check the page in the browser on a throwaway copy, commit `feat(control-center): pick the Sentinel's look`.
