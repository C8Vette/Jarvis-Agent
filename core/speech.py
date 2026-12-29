"""Speech input/output helpers for Jarvis voice mode."""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
import wave
from dataclasses import dataclass
from pathlib import Path

import httpx
import numpy as np
from dotenv import load_dotenv
from openai import OpenAI

from core.config import load_device_config

load_dotenv(override=True)

SAMPLE_RATE = 16000


def write_wav(path: Path, audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> None:
    """Write mono int16 PCM audio to a WAV file."""
    pcm = np.asarray(audio, dtype=np.int16)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm.tobytes())


def transcribe_audio(audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> str:
    """Transcribe recorded speech with OpenAI audio transcription."""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return ""

    client = OpenAI(api_key=api_key)
    model = os.getenv("JARVIS_TRANSCRIBE_MODEL", "whisper-1")

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        path = Path(tmp.name)

    try:
        write_wav(path, audio, sample_rate)
        with path.open("rb") as audio_file:
            # Telling Whisper the language stops it "hearing" other scripts in background noise.
            language = os.getenv("JARVIS_TRANSCRIBE_LANGUAGE", "en").strip()
            options = {"language": language} if language else {}
            response = client.audio.transcriptions.create(model=model, file=audio_file, **options)
        return getattr(response, "text", "").strip()
    finally:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


@dataclass
class TTSSettings:
    enabled: bool = True
    provider: str = "windows"
    fallback_provider: str = "local"
    local_rate: int = 185
    elevenlabs_api_key_env_var: str = "ELEVENLABS_API_KEY"
    elevenlabs_active_voice: str = ""
    elevenlabs_voice_id: str = ""
    elevenlabs_model_id: str = "eleven_multilingual_v2"
    elevenlabs_output_format: str = "pcm_16000"
    elevenlabs_stability: float = 0.45
    elevenlabs_similarity_boost: float = 0.75
    voicestudio_url: str = "http://127.0.0.1:3900/elevenlabs"
    voicestudio_voice: str = "Jarvis"

    @classmethod
    def from_config(cls) -> "TTSSettings":
        config = load_device_config().get("tts", {})
        local = config.get("local", {})
        elevenlabs = config.get("elevenlabs", {})
        voicestudio = config.get("voicestudio", {}) or {}
        active_voice = str(elevenlabs.get("active_voice", "")).strip()
        profiles = elevenlabs.get("profiles", {})
        profile_voice_id = ""
        if active_voice and isinstance(profiles, dict):
            active_profile = profiles.get(active_voice, {})
            if isinstance(active_profile, dict):
                profile_voice_id = str(active_profile.get("voice_id", "")).strip()

        settings = cls(
            enabled=bool(config.get("enabled", True)),
            provider=str(config.get("provider", "local")),
            fallback_provider=str(config.get("fallback_provider", "local")),
            local_rate=int(local.get("rate", 185)),
            elevenlabs_api_key_env_var=str(elevenlabs.get("api_key_env", "ELEVENLABS_API_KEY")),
            elevenlabs_active_voice=active_voice,
            elevenlabs_voice_id=profile_voice_id or str(elevenlabs.get("voice_id", "")),
            elevenlabs_model_id=str(elevenlabs.get("model_id", "eleven_multilingual_v2")),
            elevenlabs_output_format=str(elevenlabs.get("output_format", "pcm_16000")),
            elevenlabs_stability=float(elevenlabs.get("stability", 0.45)),
            elevenlabs_similarity_boost=float(elevenlabs.get("similarity_boost", 0.75)),
            voicestudio_url=str(voicestudio.get("url") or cls.voicestudio_url),
            voicestudio_voice=str(voicestudio.get("voice") or cls.voicestudio_voice),
        )

        settings.enabled = _env_bool("JARVIS_TTS_ENABLED", settings.enabled)
        settings.provider = os.getenv("JARVIS_TTS_PROVIDER", settings.provider)
        settings.fallback_provider = os.getenv("JARVIS_TTS_FALLBACK_PROVIDER", settings.fallback_provider)
        settings.local_rate = _env_int("JARVIS_TTS_RATE", settings.local_rate)
        settings.elevenlabs_active_voice = os.getenv("ELEVENLABS_ACTIVE_VOICE", settings.elevenlabs_active_voice)
        settings.elevenlabs_voice_id = os.getenv("ELEVENLABS_VOICE_ID", settings.elevenlabs_voice_id)
        settings.elevenlabs_model_id = os.getenv("ELEVENLABS_MODEL_ID", settings.elevenlabs_model_id)
        settings.elevenlabs_output_format = os.getenv(
            "ELEVENLABS_OUTPUT_FORMAT", settings.elevenlabs_output_format
        )
        return settings


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.lower() not in {"0", "false", "no", "off"}


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    return default if value is None else int(value)


@dataclass(frozen=True)
class SpokenAudio:
    """One spoken reply as mono 16-bit samples. Empty means there's nothing for Jarvis to play."""

    samples: np.ndarray
    rate: int = SAMPLE_RATE

    @property
    def seconds(self) -> float:
        return len(self.samples) / self.rate

    @classmethod
    def nothing(cls) -> "SpokenAudio":
        return cls(np.array([], dtype=np.int16))

    @classmethod
    def from_pcm(cls, data: bytes, rate: int = SAMPLE_RATE) -> "SpokenAudio":
        samples = np.frombuffer(data[: len(data) // 2 * 2], dtype=np.int16)
        if not len(samples):
            raise ValueError("the voice sent no audio")
        return cls(samples, rate)

    @classmethod
    def from_wav(cls, path: Path) -> "SpokenAudio":
        with wave.open(str(path), "rb") as wav:
            channels = wav.getnchannels()
            if wav.getsampwidth() != 2:
                raise ValueError("the voice didn't send 16-bit audio")
            audio = cls.from_pcm(wav.readframes(wav.getnframes()), wav.getframerate())
        return cls(audio.samples[::channels], audio.rate)


def _delete(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _temporary_wav() -> Path:
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        return Path(tmp.name)


class Playback:
    """Plays one reply through whatever Windows' sound output is now, and can stop it at once."""

    TAIL_SECONDS = 0.2  # the sound card runs a little behind

    def __init__(self, audio: SpokenAudio) -> None:
        self._audio = audio
        self._path: Path | None = None
        self._ends_at = 0.0

    def start(self) -> None:
        if not len(self._audio.samples):
            return
        import winsound

        self._path = _temporary_wav()
        try:
            write_wav(self._path, self._audio.samples, self._audio.rate)
            winsound.PlaySound(
                str(self._path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
            )
        except Exception:
            self._finish()
            raise
        self._ends_at = time.monotonic() + self._audio.seconds + self.TAIL_SECONDS

    @property
    def playing(self) -> bool:
        if self._path is None:
            return False
        if time.monotonic() < self._ends_at:
            return True
        self.stop()  # Windows holds the file open until it's told to let go
        return False

    def stop(self) -> None:
        if self._path is None:
            return
        import winsound

        try:
            winsound.PlaySound(None, 0)
        except RuntimeError:
            pass  # no sound output any more, so nothing is playing
        finally:
            self._finish()

    def wait(self) -> None:
        try:
            while self.playing:
                time.sleep(0.02)
        finally:
            self.stop()

    def _finish(self) -> None:
        if self._path is not None:
            _delete(self._path)
            self._path = None


def play_audio(audio: SpokenAudio) -> None:
    playback = Playback(audio)
    playback.start()
    playback.wait()


class TTSProvider:
    name = "base"
    last_error = ""

    def available(self) -> bool:
        return True

    def synthesize(self, text: str) -> SpokenAudio | None:
        """The spoken text, without playing it. None means it failed, and last_error says why."""
        raise NotImplementedError


class NullTTSProvider(TTSProvider):
    name = "none"

    def available(self) -> bool:
        return False

    def synthesize(self, text: str) -> SpokenAudio | None:
        self.last_error = "TTS provider is disabled"
        return None


class LocalPyttsx3Provider(TTSProvider):
    name = "local"

    def __init__(self, settings: TTSSettings) -> None:
        self._settings = settings
        self._engine = None
        self._attempts = 0
        self._max_attempts = 2
        self.last_error = ""

    def _ensure_engine(self) -> bool:
        if self._engine:
            return True
        if self._attempts >= self._max_attempts:
            return False
        self._attempts += 1
        try:
            import pyttsx3

            self._engine = pyttsx3.init()
            self._engine.setProperty("rate", self._settings.local_rate)
            self.last_error = ""
        except Exception as exc:
            self.last_error = str(exc)
            self._engine = None
        return self._engine is not None

    def available(self) -> bool:
        return self._ensure_engine()

    def synthesize(self, text: str) -> SpokenAudio | None:
        if not self._ensure_engine():
            return None
        path = _temporary_wav()
        try:
            self._engine.save_to_file(text, str(path))
            self._engine.runAndWait()
            audio = SpokenAudio.from_wav(path)
            self.last_error = ""
            return audio
        except Exception as exc:
            self.last_error = str(exc)
            return None
        finally:
            _delete(path)


class WindowsSpeechProvider(TTSProvider):
    name = "windows"

    def __init__(self, settings: TTSSettings) -> None:
        self._settings = settings
        self.last_error = ""

    def synthesize(self, text: str) -> SpokenAudio | None:
        path = _temporary_wav()
        script = (
            "$text = [Console]::In.ReadToEnd(); "
            "Add-Type -AssemblyName System.Speech; "
            "$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$speaker.Rate = {max(-10, min(10, int((self._settings.local_rate - 185) / 20)))}; "
            "$speaker.SetOutputToWaveFile($env:JARVIS_WAV_PATH); "
            "$speaker.Speak($text); $speaker.Dispose();"
        )
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", script],
                input=text,
                text=True,
                capture_output=True,
                timeout=30,
                env={**os.environ, "JARVIS_WAV_PATH": str(path)},
            )
            if result.returncode != 0:
                self.last_error = (result.stderr or result.stdout or "Windows speech failed").strip()
                return None
            audio = SpokenAudio.from_wav(path)
            self.last_error = ""
            return audio
        except Exception as exc:
            self.last_error = str(exc)
            return None
        finally:
            _delete(path)


class ElevenLabsProvider(TTSProvider):
    name = "elevenlabs"

    def __init__(self, settings: TTSSettings) -> None:
        self._settings = settings
        self._api_key = os.getenv(settings.elevenlabs_api_key_env_var, "")
        self.last_error = ""
        self._disabled_for_session = False

    def available(self) -> bool:
        if self._disabled_for_session:
            self.last_error = ""
            return False
        if not self._api_key:
            self.last_error = f"missing {self._settings.elevenlabs_api_key_env_var}"
            return False
        if not self._settings.elevenlabs_voice_id:
            self.last_error = "missing ElevenLabs voice_id"
            return False
        self.last_error = ""
        return True

    def synthesize(self, text: str) -> SpokenAudio | None:
        if not self.available():
            return None

        url = f"https://api.elevenlabs.io/v1/text-to-speech/{self._settings.elevenlabs_voice_id}"
        params = {"output_format": self._settings.elevenlabs_output_format}
        payload = {
            "text": text,
            "model_id": self._settings.elevenlabs_model_id,
            "voice_settings": {
                "stability": self._settings.elevenlabs_stability,
                "similarity_boost": self._settings.elevenlabs_similarity_boost,
            },
        }
        headers = {
            "xi-api-key": self._api_key,
            "accept": "audio/wav" if "pcm" in self._settings.elevenlabs_output_format else "audio/mpeg",
            "content-type": "application/json",
        }

        try:
            response = httpx.post(url, params=params, json=payload, headers=headers, timeout=30)
            response.raise_for_status()
            return self._to_audio(response.content)
        except httpx.HTTPStatusError as exc:
            details = exc.response.text[:300] if exc.response is not None else ""
            self.last_error = f"HTTP {exc.response.status_code}: {details}"
            if exc.response.status_code == 402 or "paid_plan_required" in details:
                self._disabled_for_session = True
            return None
        except Exception as exc:
            self.last_error = str(exc)
            return None

    def _to_audio(self, audio: bytes) -> SpokenAudio:
        output_format = self._settings.elevenlabs_output_format
        if output_format.startswith("pcm_"):
            return SpokenAudio.from_pcm(audio, int(output_format.removeprefix("pcm_")))

        # Other formats go to Windows' default player, which Jarvis can't stop.
        suffix = ".mp3"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(audio)
            path = Path(tmp.name)
        os.startfile(path)
        return SpokenAudio.nothing()


class VoiceStudioProvider(TTSProvider):
    """Voice Studio, an open-source voice app running on this PC. It accepts ElevenLabs-style
    requests, needs no key from the same machine, and its voices can't be withdrawn."""

    name = "voicestudio"
    # Connecting to an app on this PC is instant when it's open. Speaking can take a while:
    # after a quiet spell it loads its voice model first.
    CHECK_TIMEOUT = httpx.Timeout(3.0, connect=0.5)
    SPEAK_TIMEOUT = httpx.Timeout(60.0, connect=0.5)

    def __init__(self, settings: TTSSettings) -> None:
        self._url = settings.voicestudio_url.rstrip("/")
        self._voice = settings.voicestudio_voice.strip()
        self._voice_id = ""
        self.last_error = ""

    def available(self) -> bool:
        self._voice_id = ""
        try:
            response = httpx.get(f"{self._url}/v1/voices", timeout=self.CHECK_TIMEOUT)
            response.raise_for_status()
            voices = response.json().get("voices", [])
        except Exception as exc:
            self.last_error = f"Voice Studio isn't answering (is it open?): {exc}"
            return False

        wanted = self._voice.lower()
        for voice in voices:
            if wanted in {str(voice.get("name", "")).strip().lower(), str(voice.get("voice_id", "")).lower()}:
                self._voice_id = str(voice["voice_id"])
                self.last_error = ""
                return True
        self.last_error = f'Voice Studio has no voice called "{self._voice}"'
        return False

    def synthesize(self, text: str) -> SpokenAudio | None:
        if not self._voice_id and not self.available():
            return None
        try:
            response = httpx.post(
                f"{self._url}/v1/text-to-speech/{self._voice_id}",
                params={"output_format": f"pcm_{SAMPLE_RATE}"},
                json={"text": text},
                timeout=self.SPEAK_TIMEOUT,
            )
            response.raise_for_status()
            audio = SpokenAudio.from_pcm(response.content)
            self.last_error = ""
            return audio
        except Exception as exc:
            self.last_error = str(exc)
            return None


class Speaker:
    """Config-driven TTS facade with provider fallback."""

    def __init__(self, settings: TTSSettings | None = None) -> None:
        self.settings = settings or TTSSettings.from_config()
        self.primary = self._build_provider(self.settings.provider)
        self.fallback = self._build_provider(self.settings.fallback_provider)
        self.providers = [self.primary, self.fallback]
        if self.fallback.name in {"elevenlabs", "voicestudio"}:
            # Both can fail (no internet, app closed), so the plain voice still backs them up.
            self.providers.append(self._build_provider("local"))
        self.last_error = ""
        self.last_provider_used = ""

    @property
    def provider_name(self) -> str:
        for provider in self.providers:
            if provider.available():
                return provider.name
        return "none"

    @property
    def provider_status(self) -> str:
        active = self.provider_name
        status = f"{active} (requested: {self.primary.name}, fallback: {self.fallback.name})"
        if active == "none":
            errors = [f"{provider.name}: {provider.last_error}" for provider in self.providers if provider.last_error]
            if errors:
                status += " unavailable: " + "; ".join(errors)
        return status

    def _build_provider(self, name: str) -> TTSProvider:
        normalized = name.strip().lower()
        if normalized in {"", "none", "off", "disabled"}:
            return NullTTSProvider()
        if normalized in {"local", "pyttsx3"}:
            return LocalPyttsx3Provider(self.settings)
        if normalized in {"windows", "sapi", "system"}:
            return WindowsSpeechProvider(self.settings)
        if normalized in {"elevenlabs", "eleven_labs", "11labs"}:
            return ElevenLabsProvider(self.settings)
        if normalized in {"voicestudio", "voice_studio", "voice studio"}:
            return VoiceStudioProvider(self.settings)
        return NullTTSProvider()

    def prepare(self, text: str) -> SpokenAudio | None:
        """The reply as audio, from the first voice that can manage it. None when none can."""
        self.last_error = ""
        self.last_provider_used = ""
        if not self.settings.enabled or not text.strip():
            return SpokenAudio.nothing()

        errors = []
        for provider in self.providers:
            audio = provider.synthesize(text) if provider.available() else None
            if audio is not None:
                self.last_provider_used = provider.name
                self.last_error = "; ".join(errors)
                return audio
            if provider.last_error:
                errors.append(f"{provider.name}: {provider.last_error}")
        self.last_error = "; ".join(errors)
        return None

    def say(self, text: str) -> bool:
        """Speak and wait until it's finished."""
        audio = self.prepare(text)
        if audio is None:
            return False
        try:
            play_audio(audio)
        except Exception as exc:
            self.last_error = f"Couldn't play the sound: {exc}"
            return False
        return True
