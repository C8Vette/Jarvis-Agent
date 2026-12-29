# Jarvis Desktop Agent

Local Windows assistant for opening apps/sites, searching allowed folders, and building toward a voice-first personal workflow assistant.

## Current capabilities

- Typed command loop: `python main.py`
- Voice command loop: `python main.py --voice`
- Assistant modes: command, conversation, push-to-talk, and assist
- Local Control Center: `python main.py --control-center`
- Deterministic routing for common local actions before using the LLM router
- Action registry in `core/actions.py`
- Safety policy in `config/permissions.yaml`
- Local audit log at `data/audit.log`
- System Status page for migration/runtime health checks
- Supervised operator job queue foundation for future autonomous work sessions
- Device-specific apps, websites, and allowed folders in `config/device.yaml`
- Browser URLs open with the Windows default browser
- Personal routine and school/project context in `config/user.yaml`

## Voice stack

Voice mode uses `openWakeWord` by default because it is open source and includes a pre-trained `hey jarvis` model. Picovoice Porcupine is a good future optional backend, especially if you want commercial support or a custom wake word, but it requires an access key.

Install the base dependencies from `requirements.txt`, then install voice extras:

```powershell
pip install -r requirements-voice.txt
```

Then run:

```powershell
python main.py --voice
```

Run a specific mode without changing the saved default:

```powershell
python main.py --voice --mode conversation
python main.py --voice --mode assist
python main.py --voice --mode push-to-talk
```

Voice tuning lives in `config/device.yaml` under `voice:`. Environment variables with the same meaning can still be used as temporary overrides while testing:

- `JARVIS_WAKE_WORD`: defaults to `hey jarvis`
- `JARVIS_WAKE_THRESHOLD`: defaults to `0.8`
- `JARVIS_WAKE_INFERENCE_FRAMEWORK`: defaults to `onnx`
- `JARVIS_VAD_THRESHOLD`: defaults to `0.3`
- `JARVIS_COMMAND_SECONDS`: maximum command speech window after wake-up, defaults to `45.0`
- `JARVIS_START_TIMEOUT_SECONDS`: how long Jarvis waits for speech after wake-up, defaults to `8.0`
- `JARVIS_SILENCE_SECONDS`: stop recording after this much silence once speech started, defaults to `3.0`
- `JARVIS_PRE_ROLL_SECONDS`: include this much audio from just before detected speech, defaults to `0.7`
- `JARVIS_SPEECH_RMS_THRESHOLD`: fixed microphone speech threshold; `0` means auto-calibrate, defaults to `0`
- `JARVIS_SPEECH_RMS_MULTIPLIER`: auto threshold multiplier over room noise, defaults to `2.4`
- `JARVIS_MIN_SPEECH_RMS_THRESHOLD`: minimum auto threshold, defaults to `120`
- `JARVIS_PROMPT_AFTER_WAKE`: say the configured wake response after wake word, defaults to `false`
- `JARVIS_WAKE_RESPONSE`: spoken wake acknowledgement, defaults to `Yes?`
- `JARVIS_LISTEN_DELAY_SECONDS`: pause after the spoken wake prompt before recording, defaults to `0.2`
- `JARVIS_AUDIBLE_CUES`: play short listen/done beeps, defaults to `true`
- `JARVIS_TRANSCRIBE_MODEL`: defaults to `whisper-1`

TTS tuning lives in `config/device.yaml` under `tts:`. Windows speech is the default stable provider. ElevenLabs is available as an optional provider when the selected voice is API-eligible.

- `JARVIS_TTS_ENABLED`: enable or disable spoken responses
- `JARVIS_TTS_PROVIDER`: `windows`, `local`, `pyttsx3`, `elevenlabs`, `voicestudio`, or `none`
- `JARVIS_TTS_RATE`: local `pyttsx3` speech rate
- `ELEVENLABS_API_KEY`: API key for ElevenLabs
- `ELEVENLABS_VOICE_ID`: ElevenLabs voice ID
- `ELEVENLABS_MODEL_ID`: ElevenLabs model, defaults to `eleven_multilingual_v2`

Put ElevenLabs secrets in `.env`, not in `config/device.yaml`:

```env
ELEVENLABS_API_KEY=
ELEVENLABS_VOICE_ID=
```

[Voice Studio](https://github.com/debpalash/VoiceStudio) is an open-source voice app that runs on your own PC, so its voices can't be withdrawn. Install it, save a voice called `Jarvis` in it, then set `tts.fallback_provider: voicestudio` to use it whenever ElevenLabs can't speak (or `provider` to use it all the time). Voice mode opens the Microsoft Store version by itself, without a window, and keeps it on while Jarvis runs; it closes about 10 minutes after he stops. If it isn't open, Jarvis uses the plain local voice. To change the voice name or address:

```yaml
tts:
  voicestudio:
    voice: Jarvis
    url: http://127.0.0.1:3900/elevenlabs
```

Test configured TTS without starting voice mode:

```powershell
python main.py --say "Good morning, Ethan."
```

Test listening/transcription without wake word or actions:

```powershell
python main.py --listen-test
```

## Gmail Integration

Gmail support is read-only for now. Jarvis uses the `gmail.readonly` OAuth scope and stores local OAuth files under `data/google/`, which is ignored by Git.

Install optional integration dependencies:

```powershell
pip install -r requirements-integrations.txt
```

Setup:

1. In Google Cloud, enable the Gmail API.
2. Configure OAuth consent for a desktop app.
3. Download the OAuth client JSON.
4. Save it as `data/google/credentials.json`.
5. Run:

```powershell
python main.py --gmail-connect
```

Useful commands:

- `gmail status`
- `check gmail`
- `gmail digest`
- `read important emails`

## Control Center

Start the local settings UI:

```powershell
python main.py --control-center
```

Then open:

```text
http://127.0.0.1:8765
```

The Control Center edits `config/device.yaml` and `config/permissions.yaml`. It currently covers the daily operating dashboard, system status, voice tuning, TTS provider settings, ElevenLabs voice profiles, configured apps/sites/folders, and action policies.

The Status tab shows sanitized migration/runtime health: `.env` presence, whether expected keys are set, Python package availability, TTS provider resolution, running Jarvis processes, Git status, and recent logs. It never displays API key values.

## Assistant Modes

All modes call the same shared assistant runtime in `core/assistant.py`, then route through the same memory, safety, audit, and skill layers. That keeps improvements to command understanding from being copied into four separate places.

- `command`: the stable default. Wake word, one command, one response.
- `conversation`: wake word opens a short multi-turn session for follow-ups, normal questions, and lightweight chat.
- `push-to-talk`: terminal-triggered starter mode for deliberate voice input. A proper global hotkey belongs in the future tray app.
- `assist`: lower-cost mode that skips the LLM router and only uses deterministic local skills.

You can switch modes from the Control Center or by saying/typing:

- `switch to conversation mode`
- `switch to command mode`
- `switch to assist mode`
- `what mode are you in`

Realtime speech is represented in the mode config as a future backend/proxy integration. It stays disabled until the app has a proper backend that can control cost, issue short-lived session tokens, and keep provider API keys off customer machines.

Under the hood, mode behavior starts in `core/intent.py`. The intent layer decides whether a turn is a command, chat, small talk, or a stop phrase. Commands go through the secure router/action registry. Conversation turns go through `core/chat.py`, which uses local replies first and can use the configured OpenAI chat model when available.

## Personality

Jarvis's voice lives in `core/persona.py`: a formal, dry-witted butler-secretary who knows the time of day. Chat and the daily brief are phrased by the chat model from that persona (the brief gets your real tasks, reminders, email and projects as facts, and falls back to a plain brief without its empty sections if the model can't be reached). Quick actions use hand-written lines with a few variations each, so they stay instant. Error messages stay plain.

Set how he addresses you with `profile.address` in `config/user.yaml` (default `sir`).

## How Jarvis thinks

In command, conversation and push-to-talk modes, each thing you say goes to one AI "brain" (`core/brain.py`). It sees his persona, the time, the last few exchanges (kept for 5 minutes, even across wake words) and every action he can run, offered as tools. Then it decides whether to talk, offer or act, and it can run several actions from one sentence.

- **Offer first.** If you only mention something ("I'm waiting on my grades on Moodle"), he offers ("Shall I open Moodle, sir?"). If you ask, he acts. If his reply ends with a question, he listens for your answer, even in command mode.
- **Same rules as before.** Every action runs through `config/permissions.yaml` and the audit log. He answers from what actually happened, so a failed action is reported, not claimed.
- **Spoken yes.** In voice, a confirm-first action is asked aloud, and only a plain "yes", "go ahead" or similar runs it. Code checks that answer, not the AI. Connecting Gmail stays a Control Center job.
- **Still instant.** Stop phrases, pending questions, and whole commands like "open Spotify" or "hide" skip the brain. "Daily brief" skips it too, though the brief itself is still phrased by the AI.
- **Fallback.** With no API key, or if the AI fails before doing anything, he uses the old keyword path. A turn is capped at about 15 seconds.
- **Cost.** Each turn that reaches the brain usually makes one or two calls (at most four) to `JARVIS_CHAT_MODEL` (default `gpt-4.1-mini`). Assist mode never uses it.

## Background Runner

Jarvis can run without keeping a terminal open.

Start both Control Center and voice mode:

```powershell
.\scripts\start_jarvis_background.ps1
```

Stop both:

```powershell
.\scripts\stop_jarvis_background.ps1
```

Install Desktop shortcuts:

```powershell
.\scripts\install_jarvis_shortcuts.ps1
```

Start Jarvis (Control Center, voice mode and the Sentinel) automatically when you sign in to Windows. This adds a `Jarvis` shortcut to your Startup folder that runs the background start script 15 seconds after sign-in. It needs no admin rights, and you can also switch it off in Task Manager > Startup apps:

```powershell
.\scripts\install_jarvis_startup.ps1          # turn on
.\scripts\install_jarvis_startup.ps1 -Remove  # turn off
```

Every start script skips anything that is already running, so the startup shortcut and the Desktop "Start Jarvis" shortcut never launch a second copy.

Logs are written to `data/logs/`.

## Sentinel (desktop body)

The Sentinel is Jarvis's body: a small wireframe sphere with one eye that floats over the desktop. He wanders and looks around, warps to a corner when you ask, and goes quiet beside full-screen games and videos. He runs as his own process, so if he crashes or isn't running, voice Jarvis carries on as normal. The design is in `docs/superpowers/specs/2026-12-01-sentinel-body-design.md`.

Install and run:

```powershell
pip install -r requirements-sentinel.txt
python main.py --sentinel
```

`scripts/start_jarvis_background.ps1` starts him with the rest of Jarvis, and `scripts/stop_jarvis_background.ps1` stops him. `scripts/start_sentinel.ps1` and `scripts/stop_sentinel.ps1` control him on his own.

How he behaves:

- **Wander:** he drifts around your monitors, pauses, and glances at your cursor and at windows that come to the front. If the cursor comes close, he moves aside.
- **Stay:** he warps to a spot and stays there until he's allowed to wander again. Dragging him also leaves him in stay mode where you drop him.
- **Full-screen:** when a game or video goes full-screen, he warps to a corner of a monitor that isn't full-screen and goes quiet: no roaming and no bubbles. Important messages turn him amber without a sound. Games that use exclusive full-screen hide him until you're out.
- **States:** his eye tightens while listening, nodes fire while thinking, and the pupil pulses while speaking, with the words in a bubble. He turns amber when something needs you; click him to read it.

Voice or typed commands:

- `go to the top right` (also `top left`, `bottom left`, `bottom right`, `your corner`, or a saved spot's name)
- `stay put` / `stay here`
- `you can wander` / `roam`
- `hide`
- `come back` (this also starts him if he isn't running)

Right-click him for Wander, Stay here, Go to, Save this spot, Dismiss, Hide, Settings and Quit. His tray icon (bottom-right of the taskbar) has the same quick controls and shows a badge when messages are waiting.

He has four looks, picked with one click at the top of the Control Center's **Sentinel** tab:

- **Classic:** the original blue wireframe.
- **Red Sentinel:** the same body in red.
- **Red orb:** OpenUltron's living orb, with no eye.
- **Red cloud:** that orb with Jarvis's eye looking out of it.

Amber means "needs you" in all of them (the Red orb also thinks in gold). If a look's animations can't be loaded, he wears Red Sentinel instead. After changing how a look is drawn, run `python scripts/make_look_previews.py` to redraw the pictures in the picker.

Every behaviour is adjustable in the Control Center's **Sentinel** tab, which saves to the `sentinel:` section of `config/device.yaml`. He picks up changes within a couple of seconds. **Send Test Signal** shows what a "needs you" message looks like.

## Tests

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

## Skill Architecture

Files in `skills/` are capability adapters, not the whole intelligence of Jarvis. A skill should do one concrete kind of work, such as opening websites, searching files, or producing a daily brief. The router decides which action to run, the safety layer checks whether it is allowed, and the audit layer records what happened.

As Jarvis gets smarter, the goal is not to hard-code every possible sentence. The goal is to add safe, reusable tools that an LLM router or future planner can choose from.

## Local Memory

Jarvis stores local task memory in `data/tasks.yaml`. This file is intentionally local and ignored by Git.
Jarvis stores local project memory in `data/projects.yaml`, also ignored by Git.
Jarvis stores local reminders in `data/reminders.yaml`, also ignored by Git.

Useful commands:

- `add task review Moodle due tomorrow`
- `can you add another task? I have an essay due on July 7th` followed by `CSC 7335 research paper`
- `remind me to submit the lab due 2026-07-10`
- `what are my tasks`
- `complete task 1`
- `add reminder check Moodle due tomorrow`
- `what are my reminders`
- `complete reminder 1`
- `add project CSC 7335 research paper due July 7th`
- `set next action for CSC 7335 research paper to outline the introduction`
- `set project CSC 7335 research paper status to active`
- `what are my projects`
- `daily brief`

The daily brief merges routine config, school sources, active projects, next actions, and open tasks.

The Control Center Dashboard shows open task counts, due dates, active projects, school sources, reminders, the spoken brief, and one recommended focus.

Jarvis also keeps one short pending conversation turn in memory. If he asks for a task description, your next response is treated as that description instead of a fresh command. Say `cancel` or `never mind` to clear the pending request.

## Talking over him, and knowing your voice

**Talk over him.** While Jarvis speaks, about a second of your voice stops him, and what you said becomes your next request. "Stop" silences him and ends the conversation, "wait" or "hey Jarvis" makes him listen, and "yeah" or a laugh doesn't stop him. It works best with a headset; on speakers he may hear himself. Switch it off with `interrupt.enabled: false`.

**Voice ID.** Say "Hey Jarvis, learn my voice" and repeat three sentences. From then on he answers only you, and other people's speech isn't sent to OpenAI. The voiceprint (256 numbers, no recordings) stays in `data/voice_id/`, which git ignores. It isn't a security lock: a recording of you, or a similar voice, could get through. With no voiceprint, or if the check breaks, he answers everyone.

- `learn my voice`, `forget my voice`
- `I have guests` / `my guests have left`: answers everyone, for at most 4 hours or until he restarts
- `turn voice ID on` / `turn voice ID off`

Once he knows your voice, only you can ask him to relearn or forget it, switch voice ID off or start guest mode. The Control Center's Voice tab can do all of that too, except teach him, which helps if a cold changes your voice.

Both features need two small models (about 100 MB), downloaded once:

```powershell
python main.py --get-voice-models
```

Every check's score is in `data/logs/voice-stdout.log`. If he misses you, lower `voice_id.threshold` in `config/device.yaml` a little; if he answers other people, raise it. Credits for the borrowed code and models are in `THIRD_PARTY_NOTICES.md`.

## Voice Provider Commands

These commands update `config/device.yaml` so they are available to the current voice session and future runs:

- `use ElevenLabs voice`
- `use Voice Studio`
- `use Windows voice`
- `use local voice`
- `mute Jarvis`
- `unmute Jarvis`
- `voice status`
- `set voice to <configured ElevenLabs profile name>`

ElevenLabs voice profiles live in `config/device.yaml` under `tts.elevenlabs.profiles`. Store only voice IDs there; keep the API key in `.env`.

## Operator / Supervisor Foundation

Jarvis has a Phase 1 supervised operator job queue. This is the first safe step toward autonomous project work. It only creates, lists, inspects, and cancels local job records; it does not yet control Claude, ChatGPT, Codex, browsers, or terminals.

Useful commands:

- `create operator job audit the Jarvis repo and propose next steps`
- `start supervised task build the system status page`
- `operator status`
- `show operator jobs`
- `cancel operator job 1`

The architecture plan lives in `OPERATOR_SUPERVISOR_PLAN.md`.
## Action Safety

Every action should be registered in `core/actions.py`, then enabled in `config/permissions.yaml` as one of:

- `auto_allow`: safe actions Jarvis can run immediately
- `require_confirmation`: actions Jarvis must ask before running
- `blocked`: actions Jarvis should refuse

All routed actions are logged as JSON lines in `data/audit.log`.

## Next robust-agent milestones

1. Add Moodle integration for assignments, due dates, and course announcements.
2. Add Gmail/email read-only digesting, with send actions requiring confirmation.
3. Add a morning brief that merges routine, Moodle, calendar, email, and active project state.
4. Add durable memory for projects and workflow advice.
5. Add a tray/background runner so voice mode can launch on startup.
