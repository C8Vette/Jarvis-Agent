# Interrupting Jarvis, and voice ID (design)

Date: 2026-12-29. Size: a project. Status: draft for Ethan's approval (builder-checked).

## Why

Ethan wants to talk to Jarvis like a person. Two things get in the way today:
- **He can't be interrupted.** While he speaks, the voice loop is stuck inside `winsound.PlaySound` and nobody reads the microphone. Ethan has to wait him out or quit him.
- **He answers anyone.** Any voice that says "hey Jarvis" wakes him, and in a follow-up window any voice counts as Ethan's: a friend, a video, the TV.

Both ideas come from OpenUltron (https://github.com/codeWithNitish01/OpenUltron), whose code was read, not run.

Voice ID does not solve Ethan talking to *someone else* near Jarvis (the Doctor Strange log). That is still his voice. The AI's "not meant for me" check (`core/chat.py` `IGNORE`) keeps handling that.

## Goals

- Ethan talks over Jarvis and Jarvis stops, then treats what Ethan said as the next request, with no need to repeat it.
- "Stop" said over him silences him in about a second. A longer interruption silences him about half a second after its first second.
- "Yeah", "mm-hm" or a laugh does not stop him.
- Once he has learned Ethan's voice, other voices can't wake him, follow up or interrupt.
- Guest mode lets other people use him, and it's only on when Ethan has asked for it.
- Ethan is never locked out: the Control Center always works.

## Non-goals

- Interrupting while he is *thinking* (before he speaks). Same as today.
- Echo cancellation. A headset is the promised case; speakers are best effort.
- Recognising several people by name.
- Push-to-talk: unchanged, no voice ID. Pressing the key is the proof.
- Moving normal speech-to-text off OpenAI.

## Anti-goals (a failure even if it works)

- Jarvis interrupting himself.
- Ignoring Ethan often enough that he has to say "hey Jarvis" three times.
- A broken or missing voice model making Jarvis deaf.
- Ethan's voiceprint or recordings leaving this PC, or landing in the public repo or the vault.
- More beeping than today.

## Constraints

- Windows 11, Python 3.12, the existing `.venv`. Microphone: Razer Seiren Mini. Sound goes to an ASTRO A30 headset at the time of writing.
- Downloads, all covered by approving this design:
  - `faster-whisper` and what it needs, about 64 MB, from PyPI;
  - the `tiny.en` speech model, about 76 MB, from Hugging Face (`Systran/faster-whisper-tiny.en`);
  - the voice ID model, 26.5 MB, from Hugging Face (`Wespeaker/wespeaker-voxceleb-resnet34-LM`), checked against the SHA-256 that OpenUltron pins.
- `data/` is git-ignored, so the models and the voiceprint live in `data/voice_id/` and `data/speech_models/`. Neither model is committed.
- Licences: code adapted from OpenUltron is Apache 2.0, and the voice ID model is CC BY 4.0. Add `THIRD_PARTY_NOTICES.md` with both credits and OpenUltron's NOTICE text, and a header in each adapted file saying where it came from and that it was changed.

## Approaches considered (Ethan picked A)

- **A (chosen). His voice, plus a few words.** About a second of Ethan's voice stops Jarvis. For anything shorter, a small speech model on the PC checks the words. Costs about 140 MB and some processor time while Jarvis talks; no AI bill for the checking.
- **B. His voice only.** No speech model, but a quick "stop" is too short to recognise, and self-interruption on speakers is likelier.
- **C. Only "hey Jarvis" interrupts.** Least work, but not how you interrupt a person.

For other people, Ethan chose **ignore them, with a guest mode**, over always ignoring them, and over letting anyone wake him.

## How it works

### 1. Speaking without going deaf

- Each voice provider in `core/speech.py` produces audio (mono 16-bit samples plus a sample rate) instead of playing it. One shared player starts it without waiting, and can stop it at once. This includes the two plain Windows voices, which can write to a WAV file.
- The player keeps using `winsound` (asynchronous play, then stop), because it follows whatever Windows' current sound output is.
- The one exception is a non-PCM ElevenLabs format, which opens in the default player as today and can't be interrupted. The config uses PCM.
- Fallback between providers is unchanged: if one can't produce audio, the next is tried.
- The microphone is read on its own (a callback feeding a queue), so no audio is lost while a check runs. The queue is emptied only when he finishes thinking or speaking without being interrupted, so old audio is never treated as new speech. It is never emptied after a wake word: "Hey Jarvis, what about tomorrow?" in one breath keeps every word, idle or over him.

### 2. Noticing an interruption

While he speaks, three things are checked:

1. **"Hey Jarvis"**, with the wake-word detector already in use.
2. **A second of speech.** When the last second or so has been loud enough to be speech, he checks a rolling window, again every 0.4 s or so while it stays loud. It counts if all of these are true:
   - the voice is allowed (see part 3);
   - the local speech model hears at least two real words;
   - they aren't all acknowledgements ("yeah", "okay", "right", "mm-hm", "haha", "thanks");
   - they aren't mostly his own words (70% or more of them appear in the reply he's speaking).
3. **A short burst** (it ends before a second). The local speech model checks for a cut-off word. It must not be a word in the reply he's speaking.
   - *Be quiet:* "stop", "enough", "quiet", "shut up", "never mind", plus today's stop phrases.
   - *Listen:* "Jarvis", "wait", "hold on", "actually".

A short burst can't be matched to a voice, so anyone nearby could stop him with one. That's harmless, because all it does is make him quiet: a *listen* word plays no tone, and he only goes on if the words that follow pass the voice check (part 4).

If the wake word and a longer interruption both fire, the wake word wins, and the audio is kept either way.

If he's asking a question, a quick "yes" during it doesn't count. He finishes, then listens as today.

### 3. What happens next

| What he heard | What he does |
|---|---|
| A longer interruption | Stops. Keeps recording from where Ethan started until he pauses, then handles it as the next request. |
| "Hey Jarvis" | Stops and keeps recording, so a request in the same breath is kept. He plays the listening tone only if Ethan pauses after it. |
| A *listen* word | Stops and listens, with no tone. If nothing allowed follows, he goes quiet. |
| A *be quiet* word, or a longer interruption that turns out to be a stop phrase | Stops and ends the conversation, with no spoken goodbye. |
| He stopped, but it turns out not to be for him, or no words are found | Stays quiet and ends the conversation. He doesn't start the reply again. |

- An interruption always gets its turn, even in command mode or at the turn limit.
- The turn is marked as interrupted, and the AI sees that note in the recent conversation. So "go on" picks the reply up again.
- The Sentinel shows "listening" as soon as he stops.

### 4. Voice ID

**Learning.** Ethan says "Hey Jarvis, learn my voice". Jarvis says three short sentences, one at a time, and Ethan repeats each. One of them starts with "Hey Jarvis". He keeps only the voiceprint (256 numbers), never the recordings. A sentence that's too short or too quiet is asked again, up to twice, and then he gives up and keeps whatever voiceprint he had.

**Checking.** Everything is checked on the PC, before anything is sent to OpenAI, so other people's speech is no longer uploaded.
- *Three answers:* a check says "Ethan", "someone else" or "couldn't tell". Couldn't tell covers clips with under 0.8 s of speech, a missing model and errors. Each rule below says what it does with that.
- *Wake word:* ignored only if the voice is clearly someone else's (a score under 0.15). "Hey Jarvis" is barely long enough to judge, so if he's unsure he listens.
- *Confirming the conversation:* it counts as Ethan's once any clip in it scores as Ethan. Until then, a request too short to judge is judged joined to the wake-word audio. If that still isn't enough, he asks for it again instead of acting. After that, short replies like "yes" are allowed.
- *Each request and follow-up:* checked at the normal threshold.
- *More than one voice in a recording:* the voice is checked in windows of about 1.5 s while recording. Only Ethan's voice keeps a recording going, so a video can't hold it open. The clip is cut to run from his first window to his last before it's uploaded. Another voice alone is dropped without a sound, and it doesn't use up or extend the time he waits. Two people talking at the same moment is best effort.
- *Threshold:* 0.30, OpenUltron's tested value. Missing Ethan is the worse mistake, so learning may lower it, never raise it: to 0.05 under the lowest score among his own three sentences, but not below 0.25. Both numbers are settings, and every score goes in the voice log, so they can be tuned from real use.

**If it breaks.** With no voiceprint, no model, or an error, ordinary requests are let in, as today, and the log says so. Interrupting still works, on words alone.

**Only Ethan** may teach a new voice over an existing one, forget the voice, switch voice ID off, or start guest mode. Once a voiceprint exists, doing these by voice needs a clip that scores as Ethan. "Couldn't tell" is refused, and he points to the Control Center. This holds in guest mode, when the model is broken, and when voice ID is switched off. Typed commands and the Control Center count as Ethan.

**Confirm-first actions** (`require_confirmation`) follow the same rule: a "yes" too short to judge gets "Say 'yes, go ahead, Jarvis' so I know it's you, sir", and that phrase counts as a yes. No confirm-first action runs by voice today, so this is for later ones.

### 5. Guest mode

- **On:** "I have guests", "guest mode on". He says that he'll answer everyone.
- **Off:** "my guests have left", "guest mode off". Anyone can turn it off. It also ends after 4 hours and whenever Jarvis restarts, so it can't be left on by accident.
- Guests can use anything that runs without confirmation. That includes hearing Ethan's tasks, reminders and email summary.

### 6. Control Center, Voice tab

- Switches: interrupting, voice ID, guest mode.
- Status: whether he has learned Ethan's voice and when, and the last voice he ignored, with its time and score.
- "Forget my voice", which asks first.
- A line saying how to teach him: "Say 'Hey Jarvis, learn my voice'".

This tab is the way back in if a cold changes Ethan's voice.

## Where things go

- `core/voice_id.py` (new): the model, voiceprint, checks, and guest mode.
- `core/interrupt.py` (new): decides from audio and words whether something is an interruption. It holds no microphone or playback code, so it can be tested with made-up input.
- `core/local_speech.py` (new): loads the small speech model once, in the background, and turns a short clip into text.
- `core/speech.py`: providers produce audio; the shared player.
- `core/voice.py`: the microphone queue, listening while he speaks, and the turn rules.
- Settings: `voice_id` and `interrupt` sections in `config/device.yaml`. Guest mode's end time and the ignored-voice note live in `data/voice_id/`.
- New actions for learning, forgetting, voice ID on/off and guest mode on/off go through the action registry, `config/permissions.yaml` and the brain's tools like every other action.

## Testing

- Automatic tests use made-up audio and stand-ins for the models: no microphone, sound, downloads or network.
- Cover: every row of the tables above; requests in the same breath as "hey Jarvis"; mixed voices; unconfirmed conversations; all three check answers for every rule; "yeah" and laughter; his own words; the turn limits; each fail-open case; the Ethan-only rules in guest mode; guest mode expiring; fallback between voices; stopping mid-sentence.
- With the real models, before Ethan tries it: compare several different synthetic voices, and time each check. Target: under 0.3 s for the word check and under 0.1 s for the voice check.
- With Ethan, on his headset: learn his voice; ten wakes in a row; interrupt with a sentence, "stop" and "hey Jarvis"; say "yeah" and laugh; play a video with people talking; guest mode on and off.

## Left to the builder

- The exact loudness rule while he speaks, and the exact window sizes.
- The three sentences, and his spoken lines, in his voice (`core/persona.py`).
- How the Control Center tells the voice loop about a changed setting. Rereading the file, as the voice settings do, is enough.
