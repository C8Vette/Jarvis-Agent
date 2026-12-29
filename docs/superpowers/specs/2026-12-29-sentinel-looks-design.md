# Four looks for the Sentinel (short design)

Date: 2026-12-29. Size: a small change. Status: waiting for Ethan's approval.

## Why
Ethan loves OpenUltron's red orb. Shown three red looks next to each other, he liked all of them and
asked to pick between them, and today's look, whenever he likes, in the Control Center.

## What he gets
A **Look** picker at the top of the Control Center's Sentinel tab: four cards, each with a small moving
preview. One click switches him, with no Save button, and he changes within about 2 seconds.

| Card | `sentinel.look` | What it is |
|---|---|---|
| Classic | `classic` | Today's cyan Sentinel. The default. |
| Red Sentinel | `red` | The same body in red. |
| Red orb | `orb` | OpenUltron's own animations. No eye. |
| Red cloud | `cloud` | The same cloud with Jarvis's eye looking out of it. |

| Mood | Red orb | Red cloud |
|---|---|---|
| idle | `idle` loop | `idle` loop |
| listening | `hearing` loop | `hearing` loop, plus today's closing rings |
| thinking | `thinking` loop, golden as OpenUltron made it | `thinking` loop, tinted red |
| speaking | `speaking` loop | `speaking` loop |
| needs you | `idle` loop, tinted amber | `idle` loop, tinted amber |

- Every look keeps wandering, warping, the speech bubble, full-screen quiet, dragging and the right-click menu.
- Moods fade into each other instead of jumping. Warping shrinks and flashes as it does today.
- The tray icon takes the look's colour.

## Approaches
1. **Ready-made loops drawn by the Sentinel (chosen).** Four of OpenUltron's five small animations, with
   the eye painted live on top. Measured on this PC: 0.3 ms a frame against 1.1 ms for today's body,
   0.1 s to load all five, about 7 MB of memory per loop.
2. Drawing the cloud live, by porting OpenUltron's WebGL orb. It would react to real sound, but it needs a
   browser engine or an OpenGL port inside a see-through window, and the graphics card all day.
3. Recolouring only. It can't make the cloud.

## How
- `sentinel/settings.py`: a `look` setting. Anything unknown, or missing, means `classic`.
- `sentinel/render.py`: the painter takes a base colour, so `classic` and `red` share the code, and the
  eye can be painted by itself.
- `sentinel/looks.py` (new): makes the painter for a look, and holds the cloud painter for `orb` and `cloud`.
- `sentinel/loops/`: `idle`, `hearing`, `thinking` and `speaking.webp` from OpenUltron, unedited, about
  3.3 MB. The grey smudge is removed and the tints are applied when they load, only for the look in use.
- `cloud` paints a dark socket behind the eye, so the eye stands out when he speaks.
- If a loop is missing or can't be read, he uses Red Sentinel and logs one line. He never disappears.
- Control Center: the previews are four small animations made once from the real painters by a script in
  `scripts/`, so they can be remade. They are served only from a fixed list of names.
- `THIRD_PARTY_NOTICES.md` credits OpenUltron for the animations (Apache 2.0) and says what is changed.

## Calls made here
- "Needs you" is amber in every look. Red orb has no such mood of its own, so it borrows its idle loop.
- Red orb keeps its golden "thinking", because Ethan liked it as it is. The speech bubble is what tells
  it apart from "needs you".
- Red orb loses the grey smudge it leaves on light backgrounds; nothing else about it changes.
- "Eye follows cursor" does nothing for Red orb, and the page says so on its card.

## Not included
Changing look by voice, a look per mood or time of day, and the parked looks (Arc Core, Plasma, Swarm).
Each of those could be added to the same picker later.

## Done when
All four can be picked in the Control Center and he changes without a restart; each mood shows correctly
in each look on a dark and a light desktop; old config files still give Classic; every test passes.
