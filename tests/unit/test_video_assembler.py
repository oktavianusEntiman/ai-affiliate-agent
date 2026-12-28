from pathlib import Path

import pytest

from app.services.storyboard_generator import StoryboardScene, VideoStoryboard
from app.services.video_assembler import VideoAssemblerService, VideoAssemblyError
from app.services.voiceover_service import SceneAudio


def _sample_storyboard() -> VideoStoryboard:
    return VideoStoryboard(
        content_id="CNT-772A899A",
        aspect_ratio="9:16",
        total_duration_seconds=20,
        scenes=[
            StoryboardScene(
                scene_number=1,
                role="hook",
                duration_seconds=5,
                voiceover_text="Masih ribet pakai mouse kabel?",
                overlay_text="Stop Ribet Kabel!",
                visual_prompt="Vertical 9:16 cluttered desk.",
            ),
            StoryboardScene(
                scene_number=2,
                role="highlight",
                duration_seconds=8,
                voiceover_text="Mouse wireless ringan ini pakai Bluetooth 5.1.",
                overlay_text="Bluetooth 5.1",
                visual_prompt="Vertical 9:16 close-up wireless mouse.",
            ),
            StoryboardScene(
                scene_number=3,
                role="cta",
                duration_seconds=7,
                voiceover_text="Cek detailnya di link Shopee ya!",
                overlay_text="Cek di Shopee",
                visual_prompt="Vertical 9:16 clean desk setup.",
            ),
        ],
    )


def test_assemble_renders_clips_and_concatenates_final_video(tmp_path: Path) -> None:
    commands: list[list[str]] = []

    def _fake_runner(cmd: list[str]) -> None:
        commands.append(cmd)
        Path(cmd[-1]).write_bytes(b"fake-mp4")

    audios = [
        SceneAudio(1, "hook", tmp_path / "s1.mp3", "id-ID-GadisNeural", "a"),
        SceneAudio(2, "highlight", tmp_path / "s2.mp3", "id-ID-GadisNeural", "b"),
        SceneAudio(3, "cta", tmp_path / "s3.mp3", "id-ID-GadisNeural", "c"),
    ]
    for a in audios:
        a.audio_path.write_bytes(b"mp3")

    img1 = tmp_path / "scene1.png"
    img1.write_bytes(b"png")

    service = VideoAssemblerService(runner=_fake_runner)
    result = service.assemble(
        storyboard=_sample_storyboard(),
        audios=audios,
        output_dir=tmp_path / "out",
        image_map={1: img1},
    )

    assert result.content_id == "CNT-772A899A"
    assert result.scene_count == 3
    assert result.output_path.name == "final_video.mp4"
    assert result.output_path.exists()
    # 3 scene clip renders + 1 concat pass
    assert len(commands) == 4
    assert str(img1) in commands[0]
    assert "lavfi" in commands[1]
    assert "concat" in commands[3]


def test_assemble_raises_when_no_matching_audio(tmp_path: Path) -> None:
    service = VideoAssemblerService(runner=lambda _cmd: None)
    with pytest.raises(VideoAssemblyError):
        service.assemble(
            storyboard=_sample_storyboard(),
            audios=[],
            output_dir=tmp_path / "out",
        )