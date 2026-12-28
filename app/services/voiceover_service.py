import asyncio
import json
import os
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.core.exceptions import AffiliateAgentError
from app.services.storyboard_generator import VideoStoryboard

_UNITS = (
    "",
    "satu",
    "dua",
    "tiga",
    "empat",
    "lima",
    "enam",
    "tujuh",
    "delapan",
    "sembilan",
    "sepuluh",
    "sebelas",
)


def _int_to_id_words(n: int) -> str:
    """Convert non-negative integer into natural Indonesian spoken words."""
    if n == 0:
        return "nol"
    if n < 12:
        return _UNITS[n]
    if n < 20:
        return f"{_int_to_id_words(n - 10)} belas"
    if n < 100:
        rem = n % 10
        return f"{_int_to_id_words(n // 10)} puluh" + (f" {_int_to_id_words(rem)}" if rem else "")
    if n < 200:
        rem = n - 100
        return "seratus" + (f" {_int_to_id_words(rem)}" if rem else "")
    if n < 1000:
        rem = n % 100
        return f"{_int_to_id_words(n // 100)} ratus" + (f" {_int_to_id_words(rem)}" if rem else "")
    if n < 2000:
        rem = n - 1000
        return "seribu" + (f" {_int_to_id_words(rem)}" if rem else "")
    if n < 1_000_000:
        rem = n % 1000
        return f"{_int_to_id_words(n // 1000)} ribu" + (f" {_int_to_id_words(rem)}" if rem else "")
    if n < 1_000_000_000:
        rem = n % 1_000_000
        return f"{_int_to_id_words(n // 1_000_000)} juta" + (f" {_int_to_id_words(rem)}" if rem else "")
    return str(n)


def normalize_text_for_tts(text: str) -> str:
    """Normalize Indonesian currency, abbreviations, and decimals for clearer TTS pronunciation."""
    result = text

    # Rp129rb / Rp 129 rb -> seratus dua puluh sembilan ribu rupiah
    result = re.sub(
        r"(?i)\brp\.?\s*(\d+)\s*rb\b",
        lambda m: f"{_int_to_id_words(int(m.group(1)))} ribu rupiah",
        result,
    )
    # Rp129.000 / Rp 129,000 / Rp129000 -> seratus dua puluh sembilan ribu rupiah
    result = re.sub(
        r"(?i)\brp\.?\s*(\d{1,3}(?:[.,]\d{3})+|\d+)\b",
        lambda m: f"{_int_to_id_words(int(re.sub(r'[.,]', '', m.group(1))))} rupiah",
        result,
    )
    # Singkatan umum
    result = re.sub(r"(?i)\b(\d+)\s*rb\b", lambda m: f"{_int_to_id_words(int(m.group(1)))} ribu", result)
    result = re.sub(r"(?i)\bthn\.?\b", "tahun", result)
    # Desimal versi (contoh: Bluetooth 5.1 -> Bluetooth lima titik satu)
    result = re.sub(
        r"\b(\d+)\.(\d+)\b",
        lambda m: f"{_int_to_id_words(int(m.group(1)))} titik {_int_to_id_words(int(m.group(2)))}",
        result,
    )
    return re.sub(r"\s+", " ", result).strip()

DEFAULT_ID_VOICE = "id-ID-GadisNeural"
DEFAULT_SPEECH_RATE = "+0%"
# ElevenLabs default multilingual premade voice ("Rachel" - expressive & clear in Indonesian)
DEFAULT_ELEVENLABS_VOICE_ID = "21m00Tcm4TlvDq8ikWAM"
DEFAULT_ELEVENLABS_MODEL = "eleven_multilingual_v2"

SynthesizerFn = Callable[[str, Path, str, str], None]


@dataclass(frozen=True)
class SceneAudio:
    scene_number: int
    role: str
    audio_path: Path
    voice: str
    text: str


class VoiceoverError(AffiliateAgentError):
    """Raised when TTS synthesis fails."""

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message, error_code="VOICEOVER_ERROR", details=details or {})


def _elevenlabs_save(text: str, output_path: Path, api_key: str, voice_id: str) -> None:
    """Synthesize expressive Indonesian speech via ElevenLabs HTTPS REST API."""
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
    payload = json.dumps(
        {
            "text": text,
            "model_id": os.getenv("ELEVENLABS_MODEL_ID", DEFAULT_ELEVENLABS_MODEL),
            "voice_settings": {
                "stability": 0.40,          # lebih rendah = intonasi lebih ekspresif
                "similarity_boost": 0.78,
                "style": 0.35,              # menambah dinamika gaya bicara
                "use_speaker_boost": True,
            },
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            output_path.write_bytes(resp.read())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")[:300]
        raise VoiceoverError(f"ElevenLabs HTTP {exc.code}: {body}") from exc


async def _edge_tts_save(text: str, output_path: Path, voice: str, rate: str) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch="+2Hz")
    await asyncio.wait_for(communicate.save(str(output_path)), timeout=30.0)


def _gtts_save(text: str, output_path: Path) -> None:
    from gtts import gTTS  # type: ignore[import-untyped]

    tts = gTTS(text=text, lang="id", slow=False)
    tts.save(str(output_path))


def default_edge_synthesizer(text: str, output_path: Path, voice: str, rate: str) -> None:
    """Synthesize speech using ElevenLabs (if key set) -> edge-tts -> gTTS fallback."""
    eleven_key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    if eleven_key:
        voice_id = os.getenv("ELEVENLABS_VOICE_ID", DEFAULT_ELEVENLABS_VOICE_ID).strip()
        try:
            _elevenlabs_save(text, output_path, eleven_key, voice_id)
            return
        except Exception as exc:  # noqa: BLE001
            print(f"[TTS] ElevenLabs gagal ({exc}), lanjut mencoba edge-tts...")

    edge_error: Exception | None = None
    for _ in range(2):
        try:
            asyncio.run(_edge_tts_save(text, output_path, voice, rate))
            return
        except ImportError as exc:
            edge_error = exc
            break
        except Exception as exc:  # noqa: BLE001
            edge_error = exc

    print(f"[TTS] edge-tts gagal ({edge_error}), fallback ke gTTS...")
    try:
        _gtts_save(text, output_path)
    except ImportError as exc:
        raise VoiceoverError(
            f"edge-tts failed ({edge_error}) and fallback 'gTTS' is not installed. "
            "Run: pip install gTTS",
            details={"voice": voice, "output_path": str(output_path)},
        ) from exc
    except Exception as exc:
        raise VoiceoverError(
            f"Both edge-tts ({edge_error}) and gTTS ({exc}) failed for '{output_path.name}'",
            details={"voice": voice, "output_path": str(output_path)},
        ) from exc


class VoiceoverService:
    """Generates per-scene Indonesian MP3 voiceover files from a VideoStoryboard."""

    def __init__(
        self,
        *,
        voice: str = DEFAULT_ID_VOICE,
        rate: str = DEFAULT_SPEECH_RATE,
        synthesizer: SynthesizerFn | None = None,
    ) -> None:
        self._voice = voice
        self._rate = rate
        self._synthesizer = synthesizer or default_edge_synthesizer

    def synthesize_storyboard(
        self,
        storyboard: VideoStoryboard,
        *,
        output_dir: Path,
    ) -> list[SceneAudio]:
        """Create one MP3 file per storyboard scene inside output_dir."""
        target_dir = output_dir / storyboard.content_id
        target_dir.mkdir(parents=True, exist_ok=True)

        results: list[SceneAudio] = []
        for scene in sorted(storyboard.scenes, key=lambda s: s.scene_number):
            clean_text = normalize_text_for_tts(scene.voiceover_text)
            if not clean_text:
                continue
            out_file = target_dir / f"scene_{scene.scene_number:02d}_{scene.role}.mp3"
            self._synthesizer(clean_text, out_file, self._voice, self._rate)
            results.append(
                SceneAudio(
                    scene_number=scene.scene_number,
                    role=scene.role,
                    audio_path=out_file,
                    voice=self._voice,
                    text=clean_text,
                )
            )
        return results