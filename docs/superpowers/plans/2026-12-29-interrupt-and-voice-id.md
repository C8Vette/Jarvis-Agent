# Interrupting Jarvis, and Voice ID: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ethan can talk over Jarvis and be heard, and Jarvis answers only Ethan unless guest mode is on.

**Architecture:** Voice providers return audio instead of playing it, and one stoppable player plays it while the loop keeps reading a queued microphone. Pure logic in `core/interrupt.py` decides what counts as an interruption. `core/voice_id.py` scores voices and holds the voiceprint and guest mode. A per-conversation `VoiceGate` applies those scores to wakes and recordings.

**Tech Stack:** Python 3.12, numpy, onnxruntime, faster-whisper 1.2.1 (`tiny.en`), WeSpeaker ResNet34 ONNX, openWakeWord, winsound, pytest.

**Spec:** `docs/superpowers/specs/2026-12-29-interrupt-and-voice-id-design.md`

## Global Constraints

- Tests use no microphone, sound, network, downloads or real models. Run with `.venv/Scripts/python.exe -m pytest -q`.
- Voiceprint, guest mode and the ignored-voice note live in `data/voice_id/`; the speech model in `data/speech_models/tiny.en`. Both are git-ignored. No recording is ever saved.
- Threshold 0.30, wake cutoff 0.15, learned threshold = lowest own score minus 0.05, clamped to 0.25..threshold. Under 0.8 s of speech can't be judged. Guest mode lasts 4 hours.
- Voice model SHA-256: `7bb2f06e9df17cdf1ef14ee8a15ab08ed28e8d0ef5054ee135741560df2ec068`.
- Other people's speech is never sent to OpenAI while voice ID is working.
- Push-to-talk and `--listen-test` keep today's behaviour.
- Files adapted from OpenUltron say so in a header; `THIRD_PARTY_NOTICES.md` carries both credits.
- Spoken lines go through `core/persona.py` `line()`.

## Review Focus

1. The microphone is unplugged mid-conversation: the loop must fail visibly as today, not wait for ever. (Task 3)
2. Ethan starts talking just as Jarvis finishes: his first words must not be lost. (Task 3)
3. A video plays non-stop after a wake: listening must still end, without uploading it. (Task 5)
4. The voiceprint or guest-mode file is corrupt: Jarvis must keep hearing people. (Task 4)
5. ElevenLabs returns an odd number of bytes or an empty body: he must fall back, not crash. (Task 1)

---

### Task 1: Voices produce audio, and playback can be stopped

**Files:** Modify `core/speech.py`, `tests/test_voice_studio.py` (its `played` fixture). Test: `tests/test_playback.py`.

**Produces:**
- `SpokenAudio(samples: np.ndarray, rate: int)` with `.seconds: float`. Empty samples mean "nothing to play here" (muted, or already handed to the default player).
- `TTSProvider.synthesize(text: str) -> SpokenAudio | None`; `None` means failed, with `last_error` set.
- `Speaker.prepare(text: str) -> SpokenAudio | None`; `Speaker.say(text) -> bool` prepares, plays and waits.
- `Playback(audio)` with `.start()`, `.playing: bool`, `.stop()`, `.wait()`. `play_audio(audio) -> None` starts and waits.

- [ ] **Step 1: Failing tests**, with a fake `winsound` module recording calls and a fake clock:
  - `test_prepare_returns_audio_without_playing`
  - `test_playback_starts_without_waiting_and_ends_by_itself`: `playing` is true, then false once `seconds` + 0.2 s have passed; the temporary file is gone.
  - `test_stop_silences_at_once`: `PlaySound(None, 0)` is called, `playing` is false, the file is gone.
  - `test_rate_follows_the_elevenlabs_format`: `pcm_22050` gives `rate == 22050`.
  - `test_bad_audio_falls_back` for `b""` and an odd byte count: the next voice is used and `last_error` names ElevenLabs. An odd count drops the last byte; an empty body is a failure.
  - `test_muted_gives_empty_audio`
- [ ] **Step 2:** Run `pytest tests/test_playback.py -q`. Expected: FAIL (no `SpokenAudio`).
- [ ] **Step 3: Implement.** `pyttsx3` uses `save_to_file` + `runAndWait`; the Windows voice uses `SetOutputToWaveFile` with the path in the `JARVIS_WAV_PATH` environment variable. Playback uses `SND_FILENAME | SND_ASYNC | SND_NODEFAULT`. A non-PCM ElevenLabs format opens the default player as today and returns empty audio.
- [ ] **Step 4:** Point the `played` fixture at `play_audio` and `LocalPyttsx3Provider.synthesize`. Run both files. Expected: PASS.
- [ ] **Step 5: Commit** `feat(voice): voices produce audio, and playback can be stopped`

### Task 2: Deciding what is an interruption

**Files:** Create `core/interrupt.py`, `core/local_speech.py`. Test: `tests/test_interrupt.py`.

**Produces:**
- `judge_words(heard: str, reply: str, long: bool) -> str | None`, returning `"quiet"`, `"listen"`, `"speech"` or `None`.
- `Interruption(kind: str, audio: np.ndarray, heard: str = "")`, kinds `wake`, `quiet`, `listen`, `speech`.
- `InterruptWatcher(reply, threshold, hear, allowed, wake)` with `.feed(frame: np.ndarray) -> Interruption | None` and `.unfinished() -> np.ndarray` (speech in progress when he finished). `hear(audio) -> str | None` (`None`: no speech model), `allowed(audio) -> bool`, `wake(frame) -> bool`.
- `local_speech.start_loading(say)`, `local_speech.hear(audio) -> str | None`, `local_speech.download()`.

- [ ] **Step 1: Failing tests.**
  - `judge_words`, parametrised. Quiet: "stop", "Stop.", "Jarvis, stop", "that's enough", "be quiet", "never mind". Listen: "Jarvis", "wait", "hold on", "actually". `None`: "yeah", "okay okay", "mm-hm", "haha", "", one unknown short word, and "stop" when the reply contains "stop".
  - Long: "what about tomorrow" is speech; "yeah right okay" is `None`; a repeat of his own words (70% or more) is `None`; one word is `None` unless it's a cut-off word.
  - Watcher, 80 ms frames: a sentence fires `speech` between 1.0 and 1.5 s and its audio starts before the first loud frame; a 0.4 s "stop" fires `quiet` within 0.5 s of ending; a refused voice never fires `speech`, and is checked again 0.4 s later; `wake` wins over everything; silence never calls `hear`; with `hear` returning `None`, an allowed long voice still fires; kept audio is at most 3 s.
- [ ] **Step 2:** Run. Expected: FAIL (no module).
- [ ] **Step 3: Implement.** A burst starts at the first loud frame with 0.5 s before it, and ends after 0.4 s of quiet. Long checks run once 1.0 s has passed and at least 60% of the last second was loud, then every 0.4 s. When a burst ends unfired, the whole burst is judged once.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5: Commit** `feat(voice): decide what counts as interrupting him`

### Task 3: Listening while he speaks

**Files:** Create `core/mic.py`. Modify `core/voice.py`, `core/assistant.py` (`AssistantTurn.interrupted: bool = False`), `core/chat.py` (`history_messages`), `config/device.yaml` (`interrupt: {enabled: true}`), `tests/test_mic_levels.py` (fake microphone). Test: `tests/test_mic.py`, `tests/test_talk_over.py`.

**Consumes:** Tasks 1 and 2.

**Produces:**
- `Microphone(sd, blocksize)`: a context manager with `.read(frames) -> (np.ndarray, bool)`, `.clear()`, `.push_back(audio)`. `voice.open_microphone(sd, blocksize)` returns one.
- `voice.Ears(stream, settings, threshold, wake, gate=None)` with `.interruption: Interruption | None`. The loop attaches it as `session.ears`; `_handle_command` keeps its three arguments.
- `speak(speaker, text, ears=None)`.
- `record_command(stream, settings, threshold, opening=None, cue="now")`: `opening` is audio already heard, `cue` is `"now"`, `"on_pause"` (after 0.6 s of quiet) or `"never"`.

- [ ] **Step 1: Failing tests.**
  - Microphone: blocks are joined and split to any size; `clear`; `push_back` is read first; it holds at most 60 s; `test_dead_microphone_raises`: no audio for 5 s raises `RuntimeError`.
  - Talking over him, with a scripted stream and playback, one test per row of the spec's part 3 table: the interruption's audio opens the next recording; "hey Jarvis" keeps the same-breath request and beeps only on a pause; a *listen* word never beeps; *quiet*, and a longer stop phrase, end the conversation with nothing more said; an ignored or empty one ends it.
  - `test_interruption_gets_a_turn_in_command_mode` and `test_interruption_gets_a_turn_at_the_limit`
  - `test_words_as_he_finishes_are_kept`: unfinished speech is pushed back; otherwise the queue is cleared.
  - `test_interrupting_can_be_switched_off`
  - `test_ai_is_told_he_was_cut_off`: `history_messages` adds a system message "He interrupted you before you finished saying that." after that reply only.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3: Implement.** Push-to-talk keeps the plain stream and has no `Ears`. The queue is cleared when he starts speaking, and after a turn that isn't spoken. After a conversation, reset the wake model and restart its cooldown, so an old "hey Jarvis" can't wake him again.
- [ ] **Step 4:** Run the new tests and every existing voice test. Expected: PASS.
- [ ] **Step 5: Commit** `feat(voice): talk over Jarvis and he stops to listen`

### Task 4: Knowing Ethan's voice

**Files:** Create `core/voice_id.py`, `THIRD_PARTY_NOTICES.md`. Modify `config/device.yaml` (`voice_id: {enabled: true, threshold: 0.3, wake_cutoff: 0.15}`), `tests/conftest.py` (point `voice_id.DIR` at a temporary folder for every test). Test: `tests/test_voice_id.py`.

**Produces:**
- `Check(verdict: str, score: float | None, broken: bool = False)`; verdicts `OWNER`, `OTHER`, `UNSURE`.
- `check(audio, cutoff: float | None = None) -> Check`: below `cutoff` (default: the threshold in force) is `OTHER`, at or above the threshold is `OWNER`, between is `UNSURE`.
- `has_voiceprint()`, `checking() -> bool` (enabled, a voiceprint exists, model present, not guest mode), `speech_seconds(audio)`, `enroll(clips) -> bool`, `forget() -> bool`, `status() -> dict`, `note_ignored(score)`, `download()`.
- `start_guest_mode()`, `end_guest_mode()`, `guest_mode() -> bool`.
- `set_current_clip(audio | None)`, `current_is_owner() -> bool`.

- [ ] **Step 1: Failing tests**, with `embed` replaced by a stand-in: the three verdicts and both cutoffs; under 0.8 s is `UNSURE`; a missing model or an `embed` error is `UNSURE` and `broken`; `test_corrupt_files_never_make_him_deaf` for the voiceprint and guest file; learning averages the clips, lowers the threshold only, to no less than 0.25, refuses clips that don't sound alike (lowest under 0.15) and leaves the old voiceprint; no audio file is written; guest mode expires after 4 hours; `current_is_owner` is true with no clip or no voiceprint, and otherwise only for `OWNER`, including in guest mode, when switched off and when broken; `test_fbank_shape`: 1 s gives `(98, 80)`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3: Implement**, adapting `fbank` and `embed` from OpenUltron's `voice_id.py`. `voice.json` holds the learned date and threshold. Writes go to a temporary file first.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5: Commit** `feat(voice): know Ethan's voice, on this PC only`

### Task 5: Only answering Ethan

**Files:** Modify `core/voice_id.py` (`VoiceGate`), `core/voice.py`. Test: `tests/test_voice_gate.py`.

**Consumes:** Tasks 3 and 4.

**Produces:** `VoiceGate(wake_audio=None)` with `.active`, `.confirmed`, `.wake_allowed() -> bool`, `.allows_interruption(audio) -> bool`, `.window(audio) -> str`, `.judge(audio) -> str`, `.restart(audio | None)`. `record_command(..., gate=None)`. `_listen_once` returns `UNCLEAR` when it needs the request again.

- [ ] **Step 1: Failing tests.**
  - Wake: `OTHER` under 0.15 is ignored, `UNSURE` is let in; the ignored note is written.
  - Requests: Ethan's passes and confirms; another voice is never transcribed and there's no "done" tone; a short "my tasks" after an unsure wake is judged joined to the wake audio; still unsure gives `UNCLEAR` and he asks again; a short "yes" passes once confirmed.
  - Mixed voices, 1.5 s windows: Ethan then a video ends 3 s after Ethan stops, and is cut to his windows; a video then Ethan keeps only Ethan.
  - `test_endless_video_still_ends`: other voices don't use up the 8 s wait, but listening ends after 16 s in total.
  - With no voiceprint, guest mode, voice ID off or a broken model, recordings match today's exactly.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3: Implement.** The gate is made at each wake from the last 2 s of audio. Each judged clip is logged as `Voice: 0.42 (Ethan)`.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5: Commit** `feat(voice): answer only Ethan`

### Task 6: Teaching him, guest mode, and what only Ethan may do

**Files:** Create `skills/voice_id.py`. Modify `core/actions.py`, `config/permissions.yaml`, `core/router.py`, `core/brain.py` (tool hints), `core/persona.py`, `core/conversation.py`, `core/confirm.py`, `core/voice.py`. Test: `tests/test_voice_id_skill.py`.

**Consumes:** Tasks 3 to 5.

**Produces:** actions `learn_voice`, `forget_voice`, `set_voice_id` (on/off), `set_guest_mode` (on/off), all `auto_allow`. `voice.learn_voice(ears, speaker) -> bool`.

- [ ] **Step 1: Failing tests.**
  - Fast phrases with no AI: "learn my voice", "forget my voice", "I have guests", "guest mode on/off", "my guests have left", "turn voice ID on/off".
  - Only Ethan: each is refused, naming the Control Center, when the clip isn't his; guest mode off and voice ID on are open to anyone; learning is open when there's no voiceprint; typed commands always work.
  - "Learn my voice" typed or by push-to-talk explains to say it by voice.
  - Learning: says three lines, one starting "Hey Jarvis"; asks again for a short or quiet clip, at most twice; then gives up and keeps the old voiceprint.
  - Confirm-first: a "yes" that can't be judged gets "Say 'yes, go ahead, Jarvis' so I know it's you, sir." and stays pending; "yes, go ahead, Jarvis" from Ethan runs it.
  - Starting the voice loop ends guest mode.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3: Implement.** The action only asks for learning; the voice loop does it after the turn, because it owns the microphone.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5: Commit** `feat(voice): teach him your voice, and guest mode`

### Task 7: Control Center, setup and docs

**Files:** Modify `core/control_center.py`, `ui/control_center/index.html`, `ui/control_center/app.js`, `main.py` (`--get-voice-models`), `requirements-voice.txt` (`faster-whisper==1.2.1`), `README.md`. Test: `tests/test_control_center_voice_id.py`.

**Produces:** `/api/state` gains `voice_id` (from `status()`). `POST /api/voice-id` with `{"action": "guest_on" | "guest_off" | "forget"}`. `/api/device` accepts `voice_id` and `interrupt`.

- [ ] **Step 1: Failing tests:** the settings survive a save; a bad number is refused with 400; each action works over HTTP with the token, is refused without it, and an unknown one gives 400; the page has the three switches, the status, "Forget my voice" and the teaching line.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3: Implement.** "Forget my voice" asks with the browser's `confirm()` first.
- [ ] **Step 4:** Run the whole suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat(control-center): interrupting, voice ID and guest mode`

### Task 8: Check with the real models

Not automated, no sound played, no microphone. A throwaway script outside the repo.

- [ ] Synthesise the same and different lines with every voice available (Windows, Voice Studio, ElevenLabs). Record same-voice and different-voice scores, and the time per check. Targets: under 0.1 s per voice check, under 0.3 s per word check.
- [ ] Run "stop", "wait", "Jarvis", "yeah", laughter-like noise and a sentence through the real speech model and `judge_words`.
- [ ] Run a whole scripted conversation (recorded synthetic speech fed as the microphone) through `speak` with the real models: a sentence, "stop" and "hey Jarvis" over him.
- [ ] Adjust window sizes or filters if a check fails, with a test for each change.
