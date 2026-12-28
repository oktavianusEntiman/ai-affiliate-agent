import shutil
import subprocess
import textwrap
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.core.exceptions import AffiliateAgentError
from app.services.storyboard_generator import StoryboardScene, VideoStoryboard
from app.services.voiceover_service import SceneAudio

VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
VIDEO_FPS = 30

CommandRunner = Callable[[list[str]], None]

_FONT_CANDIDATES = (
    Path("C:/Windows/Fonts/arialbd.ttf"),
    Path("C:/Windows/Fonts/arial.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
)


@dataclass(frozen=True)
class AssembledVideo:
    content_id: str
    output_path: Path
    scene_count: int
    clip_paths: list[Path]


class VideoAssemblyError(AffiliateAgentError):
    """Raised when FFmpeg video assembly fails."""

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message, error_code="VIDEO_ASSEMBLY_ERROR", details=details or {})


def find_default_font() -> Path | None:
    """Return the first available bold/standard TTF font on the current OS."""
    for candidate in _FONT_CANDIDATES:
        if candidate.exists():
            return candidate
    return None


def _escape_drawtext(text: str) -> str:
    """Escape characters that break FFmpeg drawtext filter parsing."""
    escaped = text.replace("\\", "\\\\")
    escaped = escaped.replace(":", "\\:")
    escaped = escaped.replace("'", "\\'")
    escaped = escaped.replace("%", "\\%")
    return escaped


def _wrap_overlay_text(text: str, *, width: int = 20) -> str:
    """Wrap overlay text into short lines that fit comfortably on a 1080px vertical frame."""
    clean = " ".join(text.strip().split())
    if not clean:
        return ""
    return textwrap.fill(clean, width=width)


def build_drawtext_filter(text: str, *, font_path: Path | None = None) -> str | None:
    """Build an FFmpeg drawtext filter string for a centered headline overlay."""
    wrapped = _wrap_overlay_text(text)
    if not wrapped:
        return None
    escaped_text = _escape_drawtext(wrapped)

    parts = [
        f"text='{escaped_text}'",
        "fontcolor=white",
        "fontsize=68",
        "line_spacing=18",
        "box=1",
        "boxcolor=black@0.58",
        "boxborderw=28",
        "x=(w-text_w)/2",
        "y=(h-text_h)/2",
    ]
    if font_path is not None:
        ff_font = font_path.as_posix().replace(":", "\\:")
        parts.insert(0, f"fontfile='{ff_font}'")
    return "drawtext=" + ":".join(parts)


def default_ffmpeg_runner(command: list[str]) -> None:
    """Execute an FFmpeg command and raise VideoAssemblyError on failure."""
    if shutil.which(command[0]) is None:
        raise VideoAssemblyError(
            f"Executable '{command[0]}' not found in PATH. Install FFmpeg first."
        )
    proc = subprocess.run(command, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise VideoAssemblyError(
            f"FFmpeg command failed (exit={proc.returncode}): {proc.stderr.strip()[-400:]}",
            details={"returncode": proc.returncode},
        )


def build_scene_command(
    *,
    scene: StoryboardScene,
    audio_path: Path,
    image_path: Path | None,
    output_clip: Path,
    enable_overlay: bool = True,
    font_path: Path | None = None,
) -> list[str]:
    """Build FFmpeg command to render a single 9:16 vertical scene clip synced to audio."""
    cmd: list[str] = ["ffmpeg", "-y"]
    if image_path is not None and image_path.exists():
        cmd.extend(["-loop", "1", "-i", str(image_path)])
    else:
        cmd.extend(
            [
                "-f",
                "lavfi",
                "-i",
                f"color=c=#18181b:s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:r={VIDEO_FPS}",
            ]
        )

    cmd.extend(["-i", str(audio_path)])
    if image_path is not None and image_path.exists():
        # Ken Burns smooth zoom-in (upscale 2x first to keep motion smooth)
        filters = [
            f"scale={VIDEO_WIDTH * 2}:{VIDEO_HEIGHT * 2}:force_original_aspect_ratio=increase",
            f"crop={VIDEO_WIDTH * 2}:{VIDEO_HEIGHT * 2}",
            (
                f"zoompan=z='min(1.0+0.0012*in,1.15)':"
                f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"d=1:s={VIDEO_WIDTH}x{VIDEO_HEIGHT}:fps={VIDEO_FPS}"
            ),
        ]
    else:
        filters = [
            f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:force_original_aspect_ratio=increase",
            f"crop={VIDEO_WIDTH}:{VIDEO_HEIGHT}",
            f"fps={VIDEO_FPS}",
        ]
    if enable_overlay:
        resolved_font = font_path if font_path is not None else find_default_font()
        drawtext = build_drawtext_filter(scene.overlay_text, font_path=resolved_font)
        if drawtext:
            filters.append(drawtext)
    filters.append("format=yuv420p")

    cmd.extend(
        [
            "-vf",
            ",".join(filters),
            "-c:v",
            "libx264",
            "-tune",
            "stillimage",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "44100",
            "-shortest",
            str(output_clip),
        ]
    )
    return cmd


class VideoAssemblerService:
    """Assembles vertical 9:16 MP4 videos from storyboard scenes, images, and MP3 voiceovers."""

    def __init__(self, *, runner: CommandRunner | None = None) -> None:
        self._runner = runner or default_ffmpeg_runner

    def assemble(
        self,
        *,
        storyboard: VideoStoryboard,
        audios: list[SceneAudio],
        output_dir: Path,
        image_map: dict[int, Path] | None = None,
    ) -> AssembledVideo:
        """Render per-scene clips and concatenate them into final_video.mp4."""
        audio_by_scene = {a.scene_number: a for a in audios}
        images = image_map or {}

        work_dir = output_dir / storyboard.content_id
        clips_dir = work_dir / "clips"
        clips_dir.mkdir(parents=True, exist_ok=True)

        clip_paths: list[Path] = []
        for scene in sorted(storyboard.scenes, key=lambda s: s.scene_number):
            scene_audio = audio_by_scene.get(scene.scene_number)
            if scene_audio is None:
                continue
            clip_path = clips_dir / f"clip_{scene.scene_number:02d}_{scene.role}.mp4"
            cmd = build_scene_command(
                scene=scene,
                audio_path=scene_audio.audio_path,
                image_path=images.get(scene.scene_number),
                output_clip=clip_path,
            )
            self._runner(cmd)
            clip_paths.append(clip_path)

        if not clip_paths:
            raise VideoAssemblyError(
                f"No matching scene audio files found for '{storyboard.content_id}'."
            )

        concat_file = work_dir / "concat.txt"
        concat_lines = [
            f"file '{clip.resolve().as_posix()}'" for clip in clip_paths
        ]
        concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

        final_path = work_dir / "final_video.mp4"
        concat_cmd = [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_file),
            "-c",
            "copy",
            str(final_path),
        ]
        self._runner(concat_cmd)

        return AssembledVideo(
            content_id=storyboard.content_id,
            output_path=final_path,
            scene_count=len(clip_paths),
            clip_paths=clip_paths,
        )