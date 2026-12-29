"""Wake-word driven voice loop for Jarvis."""

from __future__ import annotations

import os
import sys
import time
from collections import deque
from dataclasses import dataclass, replace
from typing import Callable

import numpy as np
from rich.console import Console

import core.local_speech as local_speech
import core.voice_id as voice_id
from core.assistant import AssistantSession
from core.chat import IGNORE
from core.confirm import use_spoken_confirmation
from core.config import load_device_config
from core.conversation import clear_pending, pending_summary
from core.interrupt import Interruption, InterruptWatcher, judge_words
from core.mic import Microphone
from core.persona import line
from core.speech import SAMPLE_RATE, Playback, Speaker, transcribe_audio
from core.voice_studio import keep_voice_studio_ready
from sentinel.link import send_voice_state

console = Console()

WAKE_FRAME = int(SAMPLE_RATE * 0.08)  # what the wake-word detector expects
WAKE_AUDIO_SECONDS = 2.0
UNCLEAR = "\0unclear"  # someone spoke, but it was too short to tell whether it was Ethan


def interrupting_enabled() -> bool:
    """Read each time he speaks, so the Control Center's switch works straight away."""
    try:
        return bool((load_device_config().get("interrupt") or {}).get("enabled", True))
    except Exception:
        return True


def open_microphone(sd, blocksize: int) -> Microphone:
    return Microphone(sd, blocksize)


@dataclass
class Ears:
    """What the wake-word loop needs to keep listening while Jarvis speaks."""

    stream: Microphone
    settings: "VoiceSettings"
    threshold: int
    wake: Callable[[np.ndarray], bool]
    reset_wake: Callable[[], None] = lambda: None
    gate: voice_id.VoiceGate | None = None
    interruption: Interruption | None = None  # set when he was talked over; the conversation loop takes it

    def take_interruption(self) -> Interruption | None:
        taken, self.interruption = self.interruption, None
        return taken

    def listen_over(self, playback: Playback, reply: str) -> None:
        """Listen until he finishes his reply or someone interrupts it."""
        if not interrupting_enabled():
            playback.wait()
            self.stream.clear()
            return
        watcher = InterruptWatcher(
            reply,
            self.threshold,
            local_speech.hear,
            self.gate.allows_interruption if self.gate else lambda audio: True,
            self.wake,
            self.gate.wake_allowed if self.gate else None,
        )
        self.stream.clear()
        overdue = None  # sound that arrived during his last words, while he was busy checking a word
        while True:
            if overdue is None and not playback.playing:
                overdue = int(self.stream.waiting_seconds * SAMPLE_RATE / WAKE_FRAME)
            if overdue is not None:
                overdue -= 1
                if overdue < 0:
                    break
            frame, _ = self.stream.read(WAKE_FRAME)
            self.interruption = watcher.feed(frame)
            if self.interruption:
                playback.stop()
                console.print(f"[dim](Interrupted: {self.interruption.heard or 'hey Jarvis'})[/dim]")
                return
        # Someone may be mid-word as he finishes. Everything older has been judged.
        started = watcher.unfinished()
        if len(started):
            self.stream.push_back(started)


@dataclass
class VoiceSettings:
    wake_word: str = "hey jarvis"
    wake_threshold: float = 0.8
    wake_inference_framework: str = "onnx"
    vad_threshold: float = 0.3
    command_seconds: float = 45.0
    start_timeout_seconds: float = 8.0
    silence_seconds: float = 3.0
    min_command_seconds: float = 2.0
    pre_roll_seconds: float = 0.7
    speech_rms_threshold: int = 0
    speech_rms_multiplier: float = 2.4
    min_speech_rms_threshold: int = 120
    prompt_after_wake: bool = False
    wake_response: str = "Yes?"
    listen_delay_seconds: float = 0.0
    audible_cues: bool = True
    listen_cue_hz: int = 880
    done_cue_hz: int = 660
    cue_ms: int = 110
    cooldown_seconds: float = 1.0

    @classmethod
    def from_config(cls) -> "VoiceSettings":
        config = load_device_config().get("voice", {})
        settings = cls()

        for field_name in settings.__dataclass_fields__:
            if field_name in config:
                setattr(settings, field_name, config[field_name])

        settings.wake_word = _env_str("JARVIS_WAKE_WORD", settings.wake_word)
        settings.wake_threshold = _env_float("JARVIS_WAKE_THRESHOLD", settings.wake_threshold)
        settings.wake_inference_framework = _env_str(
            "JARVIS_WAKE_INFERENCE_FRAMEWORK", settings.wake_inference_framework
        )
        settings.vad_threshold = _env_float("JARVIS_VAD_THRESHOLD", settings.vad_threshold)
        settings.command_seconds = _env_float("JARVIS_COMMAND_SECONDS", settings.command_seconds)
        settings.start_timeout_seconds = _env_float(
            "JARVIS_START_TIMEOUT_SECONDS", settings.start_timeout_seconds
        )
        settings.silence_seconds = _env_float("JARVIS_SILENCE_SECONDS", settings.silence_seconds)
        settings.min_command_seconds = _env_float(
            "JARVIS_MIN_COMMAND_SECONDS", settings.min_command_seconds
        )
        settings.pre_roll_seconds = _env_float("JARVIS_PRE_ROLL_SECONDS", settings.pre_roll_seconds)
        settings.speech_rms_threshold = _env_int(
            "JARVIS_SPEECH_RMS_THRESHOLD", settings.speech_rms_threshold
        )
        settings.speech_rms_multiplier = _env_float(
            "JARVIS_SPEECH_RMS_MULTIPLIER", settings.speech_rms_multiplier
        )
        settings.min_speech_rms_threshold = _env_int(
            "JARVIS_MIN_SPEECH_RMS_THRESHOLD", settings.min_speech_rms_threshold
        )
        settings.prompt_after_wake = _env_bool("JARVIS_PROMPT_AFTER_WAKE", settings.prompt_after_wake)
        settings.wake_response = _env_str("JARVIS_WAKE_RESPONSE", settings.wake_response)
        settings.listen_delay_seconds = _env_float(
            "JARVIS_LISTEN_DELAY_SECONDS", settings.listen_delay_seconds
        )
        settings.audible_cues = _env_bool("JARVIS_AUDIBLE_CUES", settings.audible_cues)
        settings.listen_cue_hz = _env_int("JARVIS_LISTEN_CUE_HZ", settings.listen_cue_hz)
        settings.done_cue_hz = _env_int("JARVIS_DONE_CUE_HZ", settings.done_cue_hz)
        settings.cue_ms = _env_int("JARVIS_CUE_MS", settings.cue_ms)
        settings.cooldown_seconds = _env_float("JARVIS_WAKE_COOLDOWN", settings.cooldown_seconds)

        return settings


def _env_str(name: str, default: str) -> str:
    return os.getenv(name, default)


def _env_float(name: str, default: float) -> float:
    value = os.getenv(name)
    return default if value is None else float(value)


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    return default if value is None else int(value)


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.lower() not in {"0", "false", "no", "off"}


def _require_audio_stack():
    try:
        import sounddevice as sd
        from openwakeword.model import Model
        import openwakeword.utils
    except ImportError as exc:
        missing = exc.name or "voice dependency"
        raise RuntimeError(
            f"Voice mode needs optional audio packages. Missing: {missing}. "
            "Install requirements-voice.txt, then run again."
        ) from exc

    return sd, Model, openwakeword.utils


def make_console_safe() -> None:
    """Print characters the console can't show as '?' instead of crashing (a transcript can contain anything)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass


def play_cue(frequency: int, duration_ms: int, enabled: bool = True) -> None:
    if not enabled:
        return
    try:
        import winsound

        winsound.Beep(frequency, duration_ms)
    except Exception:
        pass


_TTS_WARNINGS_SHOWN: set[str] = set()


def speak(speaker: Speaker, text: str, ears: Ears | None = None) -> None:
    audio = speaker.prepare(text)
    if audio is not None:
        if ears:
            ears.reset_wake()  # so the "hey Jarvis" that started this can't interrupt him
        playback = Playback(audio)
        try:
            try:
                playback.start()
            except Exception as exc:  # no sound output: carry on silently rather than end voice mode
                _warn_once("TTS failed", f"Couldn't play the sound: {exc}")
                return
            if ears:
                ears.listen_over(playback, text)
            else:
                playback.wait()
        finally:
            playback.stop()
        if speaker.last_error:
            _warn_once("Primary TTS warning", speaker.last_error)
    else:
        _warn_once("TTS failed", speaker.last_error or speaker.provider_status)


def _warn_once(title: str, warning: str) -> None:
    warning = warning[:180]
    if warning not in _TTS_WARNINGS_SHOWN:
        _TTS_WARNINGS_SHOWN.add(warning)
        console.print(f"[yellow]{title}:[/yellow] {warning}")


def _model_names(prediction: dict) -> list[str]:
    return [name for name, score in prediction.items() if isinstance(score, (int, float))]


def _wake_score(prediction: dict, wake_word: str) -> float:
    if wake_word in prediction:
        return float(prediction[wake_word])

    compact = wake_word.replace(" ", "_")
    if compact in prediction:
        return float(prediction[compact])

    target = wake_word.replace(" ", "").lower()
    for name, score in prediction.items():
        candidate = name.replace("_", "").replace(" ", "").lower()
        if target in candidate:
            return float(score)
    return 0.0


def _rms(frame: np.ndarray) -> float:
    if frame.size == 0:
        return 0.0
    samples = frame.astype(np.float32)
    return float(np.sqrt(np.mean(samples * samples)))


def _trim_silence(audio: np.ndarray, threshold: int, padding_seconds: float = 0.2) -> np.ndarray:
    frame_size = int(SAMPLE_RATE * 0.08)
    padding = int(SAMPLE_RATE * padding_seconds)
    active_frames = []

    for start in range(0, len(audio), frame_size):
        frame = audio[start:start + frame_size]
        if _rms(frame) >= threshold:
            active_frames.append((start, min(start + frame_size, len(audio))))

    if not active_frames:
        return audio

    start = max(0, active_frames[0][0] - padding)
    end = min(len(audio), active_frames[-1][1] + padding)
    return audio[start:end]


def calibrate_noise_floor(stream, seconds: float = 0.8) -> float:
    block_frames = int(SAMPLE_RATE * 0.08)
    target_frames = int(SAMPLE_RATE * seconds)
    frames_read = 0
    rms_values = []

    while frames_read < target_frames:
        frame, _ = stream.read(block_frames)
        chunk = frame.reshape(-1)
        rms_values.append(_rms(chunk))
        frames_read += len(chunk)

    if not rms_values:
        return 0.0
    return float(np.median(rms_values))


def effective_speech_threshold(settings: VoiceSettings, noise_floor: float) -> int:
    if settings.speech_rms_threshold > 0:
        return settings.speech_rms_threshold

    dynamic_threshold = int(noise_floor * settings.speech_rms_multiplier)
    return max(settings.min_speech_rms_threshold, dynamic_threshold)


class MicLevels:
    """How loud the room is, kept up to date while Jarvis waits for the wake word.

    Measuring only once at startup meant one noisy moment left him half-deaf until a restart.
    """

    WINDOW_FRAMES = 150  # 12 s of 80 ms frames
    WAKE_FRAMES = 25  # the last 2 s hold "hey Jarvis" itself, so they aren't room noise
    MIN_NOISE_FRAMES = 25  # below this, trust the startup measurement

    def __init__(self, startup_noise_floor: float) -> None:
        self._startup = startup_noise_floor
        self._levels: deque[float] = deque(maxlen=self.WINDOW_FRAMES + self.WAKE_FRAMES)

    def add(self, frame: np.ndarray) -> None:
        self._levels.append(_rms(frame))

    @property
    def noise_floor(self) -> float:
        room = list(self._levels)[: -self.WAKE_FRAMES]
        return float(np.median(room)) if len(room) >= self.MIN_NOISE_FRAMES else self._startup

    def speech_threshold(self, settings: VoiceSettings) -> int:
        """How loud he must be to count as speaking, judged just after the wake word."""
        threshold = effective_speech_threshold(settings, self.noise_floor)
        if settings.speech_rms_threshold > 0 or not self._levels:
            return threshold
        # He was just heard saying "hey Jarvis": half that loudness must be enough. But stay above
        # the noise, or the noise itself counts as speech and the recording never ends.
        wake_loudness = max(list(self._levels)[-self.WAKE_FRAMES :])
        reachable = max(0.5 * wake_loudness, 1.2 * self.noise_floor, settings.min_speech_rms_threshold)
        return min(threshold, int(reachable))


PAUSE_BEFORE_CUE = 0.6
WAKE_WORD_TAIL_BLOCKS = 2  # a quarter second straight after "hey Jarvis" is the end of "Jarvis"


def record_command(
    stream,
    settings: VoiceSettings,
    speech_threshold: int,
    opening: np.ndarray | None = None,
    cue: str = "now",
    gate: voice_id.VoiceGate | None = None,
) -> np.ndarray | None:
    """Record one request. `opening` is the start of it, if he's already talking. The listening
    tone plays "now", "on_pause" (only if he stops to wait for it) or "never". With a gate, only
    Ethan's voice counts; None means someone spoke, but it's unclear whether it was him."""
    if gate and gate.active:
        return _record_only_ethan(stream, settings, speech_threshold, opening, cue, gate)
    max_record_frames = int(SAMPLE_RATE * settings.command_seconds)
    max_wait_frames = int(SAMPLE_RATE * settings.start_timeout_seconds)
    block_frames = int(SAMPLE_RATE * 0.12)
    silence_limit = max(1, int(settings.silence_seconds / 0.12))
    min_blocks = max(1, int(settings.min_command_seconds / 0.12))
    frames = []
    heard_speech = False
    silent_blocks = 0
    waited_frames = 0
    speech_frames = 0
    loud_blocks = 0
    if opening is not None and len(opening):
        frames.append(opening)
        speech_frames = len(opening)
        heard_speech = True

    console.print("[dim]Listening for your command...[/dim]")
    if cue == "now":
        play_cue(settings.listen_cue_hz, settings.cue_ms, settings.audible_cues)

    while speech_frames < max_record_frames:
        frame, _ = stream.read(block_frames)
        chunk = frame.reshape(-1).copy()
        is_speech = _rms(chunk) >= speech_threshold

        frames.append(chunk)
        speech_frames += len(chunk)

        if not heard_speech:
            waited_frames += len(chunk)

        if is_speech and not heard_speech:
            heard_speech = True
            waited_frames = 0
            console.print("[dim]Heard speech...[/dim]")

        if heard_speech and not is_speech:
            silent_blocks += 1
        elif is_speech:
            silent_blocks = 0
            loud_blocks += 1

        if cue == "on_pause" and heard_speech and silent_blocks * 0.12 >= PAUSE_BEFORE_CUE:
            if loud_blocks <= WAKE_WORD_TAIL_BLOCKS:
                heard_speech, silent_blocks, waited_frames = False, 0, int(SAMPLE_RATE * PAUSE_BEFORE_CUE)
                frames.clear()
            else:
                cue = "never"  # he carried straight on, and that was his request
        if cue == "on_pause" and not heard_speech and waited_frames >= SAMPLE_RATE * PAUSE_BEFORE_CUE:
            cue = "played"
            play_cue(settings.listen_cue_hz, settings.cue_ms, settings.audible_cues)

        if not heard_speech and waited_frames >= max_wait_frames:
            return np.array([], dtype=np.int16)

        if heard_speech and len(frames) >= min_blocks and silent_blocks >= silence_limit:
            break

    if not heard_speech:
        return np.array([], dtype=np.int16)

    play_cue(settings.done_cue_hz, settings.cue_ms, settings.audible_cues)
    audio = np.concatenate(frames) if frames else np.array([], dtype=np.int16)
    return _trim_silence(audio, speech_threshold, settings.pre_roll_seconds)


def _record_only_ethan(
    stream,
    settings: VoiceSettings,
    speech_threshold: int,
    opening: np.ndarray | None,
    cue: str,
    gate: voice_id.VoiceGate,
) -> np.ndarray | None:
    """Like record_command, but the sound is judged about every 1.5 s, and at each pause. Only his
    voice keeps the recording going, and the result is cut to run from his first words to his last."""
    BLOCK = 0.12
    window_blocks, pause_blocks, padding = 13, round(PAUSE_BEFORE_CUE / BLOCK), 7
    silence_blocks = max(1, int(settings.silence_seconds / BLOCK))
    min_blocks = max(1, int(settings.min_command_seconds / BLOCK))
    max_wait_blocks = int(settings.start_timeout_seconds / BLOCK)

    chunks: list[np.ndarray] = []
    first = last = None  # his first and last blocks
    certain = False
    burst = pending = last_loud = None  # where this run of sound began, and the part not judged yet
    loud_blocks = others_blocks = 0
    verdict, judged_at = None, 0
    if opening is not None and len(opening):
        chunks.append(opening)
        first, last, certain, verdict = 0, 0, True, voice_id.OWNER

    console.print("[dim]Listening for your command...[/dim]")
    if cue == "now":
        play_cue(settings.listen_cue_hz, settings.cue_ms, settings.audible_cues)

    while True:
        frame, _ = stream.read(int(SAMPLE_RATE * BLOCK))
        now = len(chunks)
        chunks.append(frame.reshape(-1).copy())
        if _rms(chunks[-1]) >= speech_threshold:
            burst = now if burst is None else burst
            pending = now if pending is None else pending
            last_loud = now
            loud_blocks += 1
        paused = burst is not None and now - last_loud >= pause_blocks

        if paused and cue == "on_pause" and first is None and loud_blocks <= WAKE_WORD_TAIL_BLOCKS:
            pending = None
        if pending is not None and (paused or now - pending + 1 >= window_blocks):
            sound = np.concatenate(chunks[burst : last_loud + 1])[-int(1.5 * SAMPLE_RATE) :]
            heard = gate.judge(sound)
            if heard != voice_id.UNSURE:
                verdict, judged_at = heard, now
            elif verdict and now - judged_at <= silence_blocks:
                heard = verdict  # a stray word most likely belongs to whoever was just speaking
            if heard == voice_id.OTHER:
                others_blocks += last_loud - pending + 1
            elif heard == voice_id.OWNER or not certain:  # stray words can't keep his recording open
                if first is None:
                    first = pending
                    console.print("[dim]Heard speech...[/dim]")
                last = last_loud
                certain = certain or heard == voice_id.OWNER
                cue = "never" if cue == "on_pause" else cue
            pending = None
        if paused:
            burst, loud_blocks = None, 0

        if cue == "on_pause" and first is None and burst is None and now + 1 >= pause_blocks:
            cue = "played"
            play_cue(settings.listen_cue_hz, settings.cue_ms, settings.audible_cues)

        if first is not None and sum(map(len, chunks[first:])) >= SAMPLE_RATE * settings.command_seconds:
            break
        if pending is not None:
            continue  # find out whose voice this is before deciding to stop
        if first is None:
            # Other people don't use up his time to start speaking, up to twice that time.
            if len(chunks) - others_blocks >= max_wait_blocks or len(chunks) >= 2 * max_wait_blocks:
                return np.array([], dtype=np.int16)
        elif len(chunks) >= min_blocks and now - last >= silence_blocks:
            break

    if not certain:
        whose = gate.judge_short(np.concatenate(chunks[first : last + 1]))
        if whose != voice_id.OWNER:
            return None if whose == voice_id.UNSURE else np.array([], dtype=np.int16)
    play_cue(settings.done_cue_hz, settings.cue_ms, settings.audible_cues)
    audio = np.concatenate(chunks[max(0, first - padding) : last + 1 + padding])
    return _trim_silence(audio, speech_threshold, settings.pre_roll_seconds)


def _listen_once(
    stream,
    settings: VoiceSettings,
    speech_threshold: int,
    interruption: Interruption | None = None,
    gate: voice_id.VoiceGate | None = None,
) -> str:
    opening, cue = None, "now"
    if interruption:
        opening = interruption.audio if interruption.kind == "speech" else None
        cue = "on_pause" if interruption.kind == "wake" else "never"
    voice_id.set_current_clip(None)
    command_audio = record_command(stream, settings, speech_threshold, opening, cue, gate)
    if command_audio is None:
        return UNCLEAR
    if command_audio.size == 0:
        return ""
    if gate:
        voice_id.set_current_clip(command_audio)  # for the few things only Ethan may do

    send_voice_state("thinking")
    console.print("[dim]Transcribing...[/dim]")
    return transcribe_audio(command_audio)


def _handle_command(session: AssistantSession, speaker: Speaker, command: str) -> Speaker:
    if not command:
        response = line("not_caught")
    else:
        console.print(f"[bold green]You:[/bold green] {command}")
        console.print("[dim]Thinking...[/dim]")
        try:
            response = session.process_text(command)
        finally:
            voice_id.set_current_clip(None)
        if response == IGNORE:
            console.print("[dim](Not meant for me; going quiet.)[/dim]\n")
            send_voice_state("idle")
            return speaker

    console.print(f"[bold blue]Jarvis:[/bold blue] {response}\n")
    ears = getattr(session, "ears", None)
    if session.should_speak:
        send_voice_state("speaking", response)
        speaker = Speaker()
        if ears:
            speak(speaker, response, ears)
        else:
            speak(speaker, response)
        send_voice_state("listening" if ears and ears.interruption else "idle")
    else:
        if ears:
            ears.stream.clear()  # sound from while he was thinking
        send_voice_state("idle", response)
    return speaker


LESSON = [
    "Hey Jarvis, what does the rest of my week look like?",
    "Remind me to email my professor on Friday afternoon.",
    "Open my notes and tell me what I should work on next.",
]
LESSON_TRIES = 3
LESSON_MIN_SECONDS = 1.2


def learn_voice(ears: Ears, speaker: Speaker) -> bool:
    """Have Ethan repeat three sentences, and learn his voice from them. The recordings aren't kept."""

    def tell(text: str) -> None:
        console.print(f"[bold blue]Jarvis:[/bold blue] {text}\n")
        send_voice_state("speaking", text)
        speak(speaker, text)
        ears.stream.clear()
        send_voice_state("listening")

    settings = replace(ears.settings, silence_seconds=1.2)
    clips = []
    for sentence in LESSON:
        request = f"Repeat after me: {sentence}"
        for _ in range(LESSON_TRIES):
            tell(request)
            clip = record_command(ears.stream, settings, ears.threshold)
            if clip.size and judge_words(local_speech.hear(clip), "", long=False) == "quiet":
                tell("Very well. I've changed nothing.")
                return False
            if voice_id.speech_seconds(clip) >= LESSON_MIN_SECONDS:
                clips.append(clip)
                break
            request = f"I didn't get enough of that. Once more: {sentence}"
        else:
            tell("I couldn't hear you well enough, so I've changed nothing. We can try again whenever you like.")
            return False
    try:
        learned = voice_id.enroll(clips)
    except Exception as exc:
        console.print(f"[yellow]Couldn't learn the voice:[/yellow] {exc}")
        learned = False
    if learned:
        tell("I know your voice now, and I'll answer only you. If you have company, say: I have guests.")
    else:
        tell("Those didn't sound like one voice, so I've changed nothing. Try again somewhere quieter.")
    return learned


def _run_conversation_session(
    stream,
    settings: VoiceSettings,
    speech_threshold: int,
    speaker: Speaker,
    mode_name: str | None = None,
    ears: Ears | None = None,
) -> Speaker:
    """One wake: a fresh session that listens until it's done. In command mode that's one turn,
    plus one more if his reply asked a question (an offer or a confirmation). Talking over him
    always gets a turn."""
    session = AssistantSession(mode_name=mode_name, source="voice")
    session.ears = ears
    gate = ears.gate if ears else None
    asked_again = False
    interruption = None
    if session.mode.continuous_session:
        console.print(
            f"[dim]{session.mode.label} session active. "
            f"Say 'stop listening' when you are done.[/dim]"
        )
    last_heard = time.monotonic()
    turns = 0
    turn_limit = session.mode.session_max_turns
    extra_turn_given = False

    while turns < turn_limit:
        if time.monotonic() - last_heard > session.mode.session_idle_timeout_seconds:
            console.print("[dim]Conversation session timed out.[/dim]\n")
            break

        send_voice_state("listening")
        command = _listen_once(stream, settings, speech_threshold, interruption, gate)
        if command == UNCLEAR and not asked_again:
            asked_again = True
            console.print("[dim](Too short to tell whose voice that was.)[/dim]")
            speaker = _handle_command(session, speaker, "")
            interruption = ears.take_interruption()
            if interruption and interruption.kind == "quiet":
                break
            last_heard = time.monotonic()
            continue
        if command == UNCLEAR:
            command = ""
        if not command:
            console.print("[dim]No follow-up heard.[/dim]\n" if turns else "[dim]No command heard.[/dim]\n")
            break

        last_heard = time.monotonic()
        turns += 1
        stop_after_response = session.is_stop_phrase(command)
        if interruption and stop_after_response:
            clear_pending()  # told to stop mid-sentence: just stop, with no goodbye
            break
        speaker = _handle_command(session, speaker, command)
        interruption = ears.take_interruption() if ears else None
        if ears and voice_id.take_learning_request() and not interruption:
            learn_voice(ears, speaker)
            break
        if interruption and session.turns:
            session.turns[-1].interrupted = True
        if stop_after_response or (session.turns and session.turns[-1].response == IGNORE):
            break
        if interruption:
            if interruption.kind == "quiet":
                clear_pending()
                break
            turn_limit = max(turn_limit, turns + 1)
        waiting = bool(pending_summary())  # he needs a yes before he can go on
        asked = waiting or (bool(session.turns) and session.turns[-1].response.rstrip().endswith("?"))
        if asked and turns >= turn_limit and (waiting or not extra_turn_given):
            turn_limit += 1  # listen for his answer to the question
            extra_turn_given = True
        # Start the follow-up window once he has finished speaking, not when he heard you.
        last_heard = time.monotonic()

    send_voice_state("idle")
    return speaker


def run_voice_loop(mode_name: str | None = None) -> None:
    """Start the always-on wake-word loop."""
    make_console_safe()
    use_spoken_confirmation()
    sd, Model, oww_utils = _require_audio_stack()
    voice_id.end_guest_mode()
    keep_voice_studio_ready(say=console.print)
    local_speech.start_loading(say=console.print)
    settings = VoiceSettings.from_config()
    speaker = Speaker()
    session = AssistantSession(mode_name=mode_name, source="voice")

    if session.mode.name == "push_to_talk":
        run_push_to_talk_loop(mode_name=session.mode.name)
        return

    console.print("[bold cyan]Jarvis voice mode[/bold cyan]")
    console.print(f"Mode: [bold]{session.mode.label}[/bold]. {session.mode.description}")
    console.print(f"Wake word: [bold]{settings.wake_word}[/bold]. Press Ctrl+C to stop.")
    console.print(f"[dim]TTS provider: {speaker.provider_status}[/dim]")

    try:
        oww_utils.download_models()
    except Exception as exc:
        console.print(f"[yellow]Could not download/update wake-word models:[/yellow] {exc}")

    model = Model(
        wakeword_models=[settings.wake_word],
        vad_threshold=settings.vad_threshold,
        inference_framework=settings.wake_inference_framework,
    )
    frame_size = WAKE_FRAME
    last_activation = 0.0

    def is_wake_word(frame: np.ndarray) -> bool:
        return _wake_score(model.predict(frame), settings.wake_word) >= settings.wake_threshold

    try:
        with open_microphone(sd, frame_size) as stream:
            noise_floor = calibrate_noise_floor(stream)
            speech_threshold = effective_speech_threshold(settings, noise_floor)
            console.print(
                f"[dim]Mic noise floor: {noise_floor:.0f}. Speech threshold: {speech_threshold}.[/dim]"
            )
            levels = MicLevels(noise_floor)
            known_models_printed = False
            wake_audio = deque(maxlen=round(WAKE_AUDIO_SECONDS * SAMPLE_RATE / frame_size))
            while True:
                frame, _ = stream.read(frame_size)
                levels.add(frame.reshape(-1))
                wake_audio.append(frame.reshape(-1))
                prediction = model.predict(frame.reshape(-1))

                if not known_models_printed:
                    names = ", ".join(_model_names(prediction))
                    if names:
                        console.print(f"[dim]Loaded wake models: {names}[/dim]")
                    known_models_printed = True

                score = _wake_score(prediction, settings.wake_word)
                now = time.monotonic()
                if score < settings.wake_threshold or now - last_activation < settings.cooldown_seconds:
                    continue

                gate = voice_id.VoiceGate(say=console.print)
                if not gate.wake_allowed(np.concatenate(wake_audio)):
                    console.print("[dim](That \"hey Jarvis\" wasn't Ethan, so I'm ignoring it.)[/dim]")
                    continue

                last_activation = now
                speech_threshold = levels.speech_threshold(settings)
                console.print(
                    f"[green]Wake word detected[/green] ({score:.2f}) "
                    f"[dim]Room noise: {levels.noise_floor:.0f}. Speech threshold: {speech_threshold}.[/dim]"
                )
                send_voice_state("listening")
                session.refresh_mode()
                if settings.prompt_after_wake:
                    speak(speaker, settings.wake_response)
                    if settings.listen_delay_seconds > 0:
                        time.sleep(settings.listen_delay_seconds)

                speaker = _run_conversation_session(
                    stream,
                    settings,
                    speech_threshold,
                    speaker,
                    mode_name=session.mode.name,
                    ears=Ears(stream, settings, speech_threshold, is_wake_word, model.reset, gate),
                )
                # Start afresh, so a "hey Jarvis" from this conversation can't wake him again.
                model.reset()
                stream.clear()
                wake_audio.clear()
                last_activation = time.monotonic()
    except KeyboardInterrupt:
        console.print("\n[bold cyan]Jarvis voice mode stopped.[/bold cyan]")


def run_push_to_talk_loop(mode_name: str | None = None) -> None:
    """Terminal-friendly push-to-talk mode until a real tray hotkey exists."""
    make_console_safe()
    use_spoken_confirmation()
    sd, _, _ = _require_audio_stack()
    settings = VoiceSettings.from_config()
    speaker = Speaker()
    session = AssistantSession(mode_name=mode_name or "push_to_talk", source="push_to_talk")
    frame_size = int(SAMPLE_RATE * 0.08)

    console.print("[bold cyan]Jarvis push-to-talk mode[/bold cyan]")
    console.print("Press Enter to listen. Type Ctrl+C to stop.\n")

    try:
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=frame_size) as stream:
            noise_floor = calibrate_noise_floor(stream)
            speech_threshold = effective_speech_threshold(settings, noise_floor)
            console.print(
                f"[dim]Mic noise floor: {noise_floor:.0f}. Speech threshold: {speech_threshold}.[/dim]"
            )
            while True:
                console.input("[bold green]Push to talk:[/bold green] ")
                send_voice_state("listening")
                command = _listen_once(stream, settings, speech_threshold)
                speaker = _handle_command(session, speaker, command)
    except KeyboardInterrupt:
        console.print("\n[bold cyan]Jarvis push-to-talk mode stopped.[/bold cyan]")


def run_listen_test() -> None:
    """Record one dictation-style utterance and print the transcription."""
    sd, _, _ = _require_audio_stack()
    settings = VoiceSettings.from_config()
    frame_size = int(SAMPLE_RATE * 0.08)

    console.print("[bold cyan]Jarvis listen test[/bold cyan]")
    console.print("Speak after the beep. This will not run any action.\n")

    try:
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=frame_size) as stream:
            noise_floor = calibrate_noise_floor(stream)
            speech_threshold = effective_speech_threshold(settings, noise_floor)
            console.print(
                f"[dim]Mic noise floor: {noise_floor:.0f}. Speech threshold: {speech_threshold}.[/dim]"
            )
            audio = record_command(stream, settings, speech_threshold)
            if audio.size == 0:
                console.print("[yellow]No speech detected.[/yellow]")
                return

            console.print("[dim]Transcribing...[/dim]")
            text = transcribe_audio(audio)
            console.print(f"[bold green]Transcript:[/bold green] {text or '(empty)'}")
    except KeyboardInterrupt:
        console.print("\n[bold cyan]Jarvis listen test stopped.[/bold cyan]")
