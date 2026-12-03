# Sentinel: Jarvis's desktop body (version one)

Date: 2026-12-01
Status: draft for Ethan's review

## Why this exists

Jarvis today is a voice in a terminal plus a settings page in the browser. Ethan wants him to feel like a presence that lives on the desktop, closer to the Capri desktop companion (github.com/lachydotmcg/capri-desktop) than to the movie Jarvis, who "was created too one-dimensionally." The long-term Jarvis runs tasks, monitors things, suggests, reminds, answers questions and cuts down the number of clicks Ethan makes. This document covers only the first piece: **his body**, a small animated orb called the Sentinel.

The body comes first because it is what makes Jarvis feel alive, and every later feature (morning brief, Moodle, the Claude Code partner, the trading-bot monitor) will speak through it.

## The look

Reference mockup: [`assets/2026-12-01-orb-mockups.html`](assets/2026-12-01-orb-mockups.html), option **D · Sentinel**. Open it in a browser; the other three options are shelved for later (see "Parked for later").

- A wireframe sphere of about 80 glowing nodes joined by thin lines, slowly rotating.
- One **eye** on the front: a glowing ring, a faint inner arc that turns slowly, and a bright pupil.
- The eye follows the mouse cursor anywhere on screen and blinks every few seconds at random intervals.
- Default colour is cyan (`#4fd8ff`), with a soft glow around him. "Needs you" turns him amber (`#ffb03b`).
- He floats with a gentle bob. Ethan's words: "a cute little eye I could imagine swooshing through my desktop." He should read as **cute and curious, never menacing**.
- No window, frame or background: only the orb is visible on the desktop.

### States

| State | When | What he looks like |
| --- | --- | --- |
| Idle | nothing happening | slow rotation, eye wanders and follows the cursor, normal blinking |
| Listening | after "hey Jarvis", while recording | sphere tightens slightly, pupil narrows, faint rings ripple inward |
| Thinking | after speech is transcribed, until a reply starts | rotation speeds up, nodes fire (flash) across the sphere |
| Speaking | while text-to-speech is playing | pupil pulses with the voice, speech bubble shows the words |
| Needs you | something wants Ethan's attention | turns amber, gentle bob; when not in quiet mode a bubble says what it is |

Changes between states blend smoothly over roughly a third of a second, as in the mockup.

## How he behaves

### Wander (default mode)

- He roams the whole display at his own pace: he drifts to a spot, pauses, looks around, then moves on. Movement is smooth and eased, never jittery or constant.
- While pausing he "looks at stuff". His eye turns toward points of interest: the cursor, a window that just came to the front, or a random spot. This is a **performance only**. In version one he does not read or capture screen contents.
- He doesn't get in the way. If the cursor comes close, he drifts aside instead of sitting under it. *(Builder's call how close; start around 120 px.)*
- He wanders across every monitor by default; a setting can limit him to one.

### Stay mode and warping

- Ethan can send him to a spot, where he stays until he's allowed to wander again.
- Spots: the four screen corners (kept clear of the taskbar), plus any custom spots Ethan saves.
- Getting there is a **warp**, not a slow glide. He collapses into a bright point with a little flash, then pops open at the destination. The whole thing takes about 0.6 seconds and should feel playful.
- While staying he still blinks, follows the cursor with his eye and changes state. He just doesn't move.
- Dragging him with the mouse drops him into stay mode where he's let go.

### Full-screen rule

- When any app goes full-screen on **any** monitor (a game, a video), he warps to his **full-screen corner** and goes **quiet**.
- Ethan has two or more monitors. The full-screen corner is on a monitor that is **not** full-screen, so he sits beside the game rather than over it. Settings pick which monitor and corner, defaulting to the bottom-right of the first free monitor. He doesn't roam while quiet, and never onto the full-screen monitor.
- If every monitor is full-screen, he uses the full-screen corner on the monitor with the game.
- A game in true **exclusive full-screen** (which can drop out of exclusive mode or lose frames when anything sits on top) makes him **hide** until it ends instead. Most modern games run borderless, where the normal rule applies. *(My call.)*
- Quiet means he never speaks or shows bubbles on his own and doesn't roam. He's still visible, blinking in the corner.
- If Ethan says "hey Jarvis" during full-screen, he still listens and answers normally. Quiet means "don't interrupt," not "deaf."
- **Silent signal:** if something important arrives during full-screen, he turns amber and pulses slowly in his corner, with no sound and no bubble. Hovering over or clicking him shows the message.
- When full-screen ends he goes back to whatever mode he was in. Any signal that is still waiting gets shown normally then. *(My call; flag if wrong.)*
- While full-screen is active he should also drop his frame rate so he never costs a game performance.

### Attention events, step by step *(my calls)*

- **Version one is bubble-only.** He never speaks out loud on his own. Spoken announcements (the morning greeting and so on) arrive with the morning-brief project, which will need a way into the voice process's speaker. Until then, the link from the voice loop to the Sentinel stays one-way.
- **Important event, normal mode:** he turns amber and shows the message in a bubble for about 8 seconds. He then stays amber until Ethan clicks him (which shows the message again and clears it) or picks "Dismiss" from the right-click menu.
- **Important event, quiet (full-screen):** silent signal as above. Delivered normally when full-screen ends.
- **Ordinary event:** no amber. Outside quiet, it shows a brief bubble. During quiet it is held silently with no signal, then shown after full-screen ends.
- **Several events:** queued. A click shows the newest; a small count on his bubble shows how many more are waiting; each click shows the next.
- **While hidden:** he stays hidden. The tray icon shows a small badge, and opening the tray menu lists the waiting messages.
- **Quiet hours:** hide ordinary-event bubbles. Important events use the silent signal, exactly as in full-screen.

### Process life *(my calls)*

- **Quit** in the Sentinel's menus stops only the Sentinel. The voice loop and Control Center keep running, and `stop_jarvis_background.ps1` still stops everything.
- If the Sentinel isn't running, "hey Jarvis, come back" makes the voice process start him. With "Enabled" switched off, Jarvis says the Sentinel is turned off in settings.

### Clicking him

- The Sentinel's window is just big enough for the orb and its bubble, so he only covers a small area.
- Left-drag moves him. Right-click opens his menu. Single-click while "Needs you" shows the waiting message.
- Optional **hologram** setting: clicks pass straight through him. In that mode he's controlled from the tray icon and by voice.

## How Ethan controls him

1. **Voice**, through the existing Jarvis router. New actions, registered in `core/actions.py`, added to `auto_allow` in `config/permissions.yaml` and taught to the LLM router prompt. Examples:
   - "go to the top right" / "go to your corner" → stay at that spot
   - "stay there" → stay where he is
   - "you can wander" → wander mode
   - "hide" / "come back" → hide or show him
2. **Right-click menu** on the Sentinel: Wander, Stay here, Go to (corners and saved spots), Save this spot, Hide, Settings…, Quit.
3. **Tray icon** (Windows notification area): show/hide, wander/stay, open settings, quit.
4. **Settings app**: a new **Sentinel** tab in the existing Control Center (`ui/control_center/`). Settings live in a new `sentinel:` section of `config/device.yaml`, and the Sentinel picks up changes without a restart.

### Settings (version one)

| Setting | Default |
| --- | --- |
| Enabled / start with Jarvis | on |
| Mode on start (wander / stay) | wander |
| Size | ~120 px across |
| Wander speed (slow / normal / fast) | normal |
| Restlessness (how often he moves on) | medium |
| Monitors he may roam | all |
| Eye follows cursor | on |
| Hologram (clicks pass through) | off |
| Saved spots | the four corners |
| Default stay spot | bottom-right |
| Full-screen corner (monitor + corner) | bottom-right of the first monitor that is not full-screen |
| Full-screen behaviour (warp + quiet / hide / ignore) | warp + quiet |
| Areas to avoid (screen rectangles he never wanders into) | none |
| Quiet hours (no unprompted bubbles; important events use the silent signal) | off |

The Control Center's config merge (`_merge_device_config` in `core/control_center.py`) uses a schema per section, so `sentinel:` needs one too.

## How he connects to the rest of Jarvis

What exists today: the voice loop (`python main.py --voice`) and the Control Center (`python main.py --control-center`, a `ThreadingHTTPServer` on 127.0.0.1:8765 with a per-run token) run as **separate processes**, started together by `scripts/start_jarvis_background.ps1`.

Version one:

- The Sentinel runs as its own process, `python main.py --sentinel`, started and stopped by the existing background scripts and desktop shortcuts.
- The voice loop tells the Sentinel what it's doing: listening, thinking, speaking (with the text being said) and idle. Hook points are around wake detection, `record_command`, transcription/routing and `speak()` in `core/voice.py`.
- Anything in Jarvis can raise an **attention** event: a short message plus whether it's important. This is how "Needs you" and the silent signal get triggered. Version one has no real senders yet. Reminders, Claude Code and the trading monitor plug in later. The Control Center gets a **"Send test signal"** button so the behaviour can be seen now.
- Rules for the link: local machine only, protected like the Control Center (token), and **fire-and-forget**. If the Sentinel isn't running, the voice loop must carry on exactly as it does today.
- The speaking pulse can be faked from a rhythm (as in the mockup) in version one. Driving it from the real audio level is a nice-to-have.

## Goals

- Sentinel lives on the desktop and feels alive: wandering, looking, blinking, reacting.
- Wander and stay modes with the warp animation.
- Full-screen rule with the quiet corner and silent signal.
- States driven by the real voice loop.
- Controls by voice, right-click, tray and a Sentinel tab in the Control Center.
- Every behaviour above is a setting Ethan can change.

## Non-goals (version one)

- Reading or understanding what's on screen.
- New Jarvis skills (Moodle, news, Claude Code partner, trading monitor, Obsidian memory).
- The other orb looks, and skins in general.
- Mac or Linux. This is Windows 11 only.

## Anti-goals (would be a failure even if it "works")

- He's annoying: sits under the cursor, blocks what Ethan is clicking, moves constantly, or chatters.
- He looks creepy or menacing instead of cute and curious.
- He hurts game performance or noticeably drains the CPU while idle.
- He breaks or slows the existing voice loop, or crashing him takes Jarvis down.
- He speaks or pops up during full-screen without being asked.

## Constraints

- Python 3.12 on Windows 11, in this repo, alongside the existing code.
- **Tech choice (my call):** PySide6 (Qt) for the transparent, frameless, always-on-top window, the drawing, the tray icon and the right-click menu. It keeps everything in one language. The drawing is a port of mockup D's canvas code to Qt's painter. Windows-specific bits (click-through, full-screen detection, foreground-window changes) use the Win32 API. A different library is fine if it meets the same needs.
- Smooth animation (aim for 60 fps while moving) with low idle CPU. He drops to a low frame rate when quiet in full-screen.
- Secrets stay in `.env` as today. The Sentinel needs none.
- New dependencies go in a new `requirements-sentinel.txt`, following the existing pattern for voice and integrations.

## Parked for later

Each of these now has its own note in the vault's `Ideas/` folder (private repo `C8Vette/Vault`, since 2026-12-03). The vault is the live copy; this list is how it stood on 2026-12-01.

- **Other looks:** Arc Core, Plasma and Swarm (mockup options A–C), as alternate skins Ethan can switch between.
- **Seeing the screen** for real, so "looking at stuff" becomes actual awareness.
- **Per-game exceptions** to the full-screen rule.
- **Morning brief** with Moodle due dates, greeting him by time of day as "sir," worded differently each day like a real secretary.
- **Claude Code partner:** Jarvis starts and drives his own Claude Code sessions in project folders, and watches Ethan's own sessions through hooks (as Capri's Code/Husk Mode does). He narrates, says when Claude needs an OK and never approves anything himself.
- **Parked-ideas loop:** notes on threads that came up but weren't followed, which Jarvis asks Ethan about later and turns into prompts.
- **Multi-step brain:** chaining several actions from one request, and splitting work into parts to set aside.
- **Trading-bot monitor:** watch, report and flag. Ethan makes the trade calls.
- **Obsidian vault** as shared memory for Ethan, Claude Code sessions and Jarvis.

## Left to the builder

- How the processes talk (local socket, HTTP, named pipe…), within the rules above.
- Exact animation timings, easing, node count and glow, matching the mockup's feel.
- How full-screen is detected, and how the cursor-avoid distance and wander targets are chosen.
- Tray icon art.
- Test approach. Logic that can be tested without a screen (state changes, mode rules, full-screen rule, settings merge) should be.
