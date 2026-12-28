from pathlib import Path

from app.services.storyboard_generator import StoryboardScene, VideoStoryboard
from app.services.voiceover_service import VoiceoverService


def _sample_storyboard() -> VideoStoryboard:
    return VideoStoryboard(
        content_id="CNT-772A899A",
        aspect_ratio="9:16",
        total_duration_seconds=20,
        scenes=[
            StoryboardScene(
                scene_number=2,
                role="highlight",
                duration_seconds=8,
                voiceover_text="Mouse wireless ringan ini pakai Bluetooth 5.1.",
                overlay_text="Bluetooth 5.1",
                visual_prompt="Vertical 9:16 close-up wireless mouse.",
            ),
            StoryboardScene(
                scene_number=1,
                role="hook",
                duration_seconds=5,
                voiceover_text="Masih ribet pakai mouse kabel?",
                overlay_text="Stop Ribet Kabel!",
                visual_prompt="Vertical 9:16 cluttered desk.",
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


def test_synthesize_storyboard_orders_scenes_and_writes_paths(tmp_path: Path) -> None:
    calls: list[tuple[str, str, str, str]] = []

    def _fake_synth(text: str, output_path: Path, voice: str, rate: str) -> None:
        calls.append((text, output_path.name, voice, rate))
        output_path.write_bytes(b"fake-mp3")

    service = VoiceoverService(
        voice="id-ID-ArdiNeural",
        rate="+5%",
        synthesizer=_fake_synth,
    )
    audios = service.synthesize_storyboard(_sample_storyboard(), output_dir=tmp_path)

    assert [a.scene_number for a in audios] == [1, 2, 3]
    assert [a.audio_path.name for a in audios] == [
        "scene_01_hook.mp3",
        "scene_02_highlight.mp3",
        "scene_03_cta.mp3",
    ]
    assert all(a.audio_path.exists() for a in audios)
    assert calls[0][2] == "id-ID-ArdiNeural"
    assert calls[0][3] == "+5%"