import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.core.exceptions import AffiliateAgentError
from app.services.storyboard_generator import VideoStoryboard

DEFAULT_ID_VOICE = "id-ID-GadisNeural"
DEFAULT_SPEECH_RATE = "+0%"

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


async def _edge_tts_save(text: str, output_path: Path, voice: str, rate: str) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await communicate.save(str(output_path))


def default_edge_synthesizer(text: str, output_path: Path, voice: str, rate: str) -> None:
    """Synthesize speech to an MP3 file using free edge-tts neural voices."""
    try:
        asyncio.run(_edge_tts_save(text, output_path, voice, rate))
    except ImportError as exc:
        raise VoiceoverError(
            "Package 'edge-tts' is not installed. Run: pip install edge-tts"
        ) from exc
    except Exception as exc:
        raise VoiceoverError(
            f"edge-tts failed for '{output_path.name}': {exc}",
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
            clean_text = scene.voiceover_text.strip()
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