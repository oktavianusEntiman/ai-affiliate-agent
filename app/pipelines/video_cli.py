import argparse
import json
from pathlib import Path

from app.core.config import get_settings
from app.core.exceptions import AffiliateAgentError
from app.core.logging import configure_logging
from app.integrations.gemini.client import GeminiClient
from app.integrations.google_sheets.client import GoogleSheetsClient
from app.repositories.sheets_repository import SheetsRepository
from app.services.account_service import AccountService
from app.services.audit_service import AuditService
from app.services.content_service import ContentService
from app.services.storyboard_generator import (
    StoryboardGeneratorService,
    VideoStoryboard,
)
from app.services.video_assembler import VideoAssemblerService
from app.services.voiceover_service import DEFAULT_ID_VOICE, VoiceoverService


def _resolve_images(images_dir: Path | None) -> dict[int, Path]:
    """Optional helper: map scene_01.png/jpg, scene_02.png/jpg, ... to scene numbers."""
    if images_dir is None or not images_dir.exists():
        return {}
    mapping: dict[int, Path] = {}
    for ext in ("png", "jpg", "jpeg", "webp"):
        for img_path in images_dir.glob(f"scene_*.{ext}"):
            parts = img_path.stem.split("_")
            if len(parts) >= 2 and parts[1].isdigit():
                mapping.setdefault(int(parts[1]), img_path)
    return mapping


def main() -> int:
    parser = argparse.ArgumentParser(description="ai-affiliate-agent Phase 5 local video CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    render_cmd = sub.add_parser("render", help="Generate storyboard, TTS voiceover, and 9:16 MP4")
    render_cmd.add_argument("--content-id", required=True, help="Content ID in CONTENT_QUEUE")
    render_cmd.add_argument("--output-dir", default="output/videos", help="Output base directory")
    render_cmd.add_argument("--images-dir", default=None, help="Optional folder with scene_01.png etc.")
    render_cmd.add_argument("--voice", default=DEFAULT_ID_VOICE, help="edge-tts voice name")
    render_cmd.add_argument("--target-seconds", type=int, default=25)
    render_cmd.add_argument("--reuse-storyboard", action="store_true", help="Reuse existing storyboard.json if present")

    args = parser.parse_args()
    settings = get_settings()
    logger = configure_logging(settings.log_level)

    try:
        settings.validate_required_secrets(require_google=True, require_telegram=False)
        sheets_client = GoogleSheetsClient(settings)
        repo = SheetsRepository(sheets_client)
        audit = AuditService(repository=repo, log_level=settings.log_level)

        account_service = AccountService(repository=repo, audit_service=audit)
        account_service.load_from_repository()

        content_service = ContentService(
            account_service=account_service,
            repository=repo,
            audit_service=audit,
        )
        content_service.load_from_repository()

        item = content_service.get_content(args.content_id)
        out_dir = Path(args.output_dir)
        work_dir = out_dir / item.content_id
        work_dir.mkdir(parents=True, exist_ok=True)

        sb_path = work_dir / "storyboard.json"
        if args.reuse_storyboard and sb_path.exists():
            storyboard = VideoStoryboard.model_validate_json(sb_path.read_text(encoding="utf-8"))
            print(f"[1/3] Storyboard dimuat ulang: {sb_path} ({len(storyboard.scenes)} adegan)")
        else:
            gemini = GeminiClient(settings)
            storyboard_svc = StoryboardGeneratorService(gemini_client=gemini)
            storyboard = storyboard_svc.generate(item, target_seconds=args.target_seconds)
            sb_path.write_text(
                json.dumps(storyboard.model_dump(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(f"[1/3] Storyboard tersimpan: {sb_path} ({len(storyboard.scenes)} adegan)")

        # 2. Synthesize Indonesian voiceover MP3s via free edge-tts
        vo_svc = VoiceoverService(voice=args.voice)
        audios = vo_svc.synthesize_storyboard(storyboard, output_dir=out_dir)
        print(f"[2/3] Voiceover selesai: {len(audios)} file MP3 (voice={args.voice})")

        # 3. Assemble 1080x1920 vertical video via FFmpeg
        images_dir = Path(args.images_dir) if args.images_dir else None
        image_map = _resolve_images(images_dir)
        assembler = VideoAssemblerService()
        video = assembler.assemble(
            storyboard=storyboard,
            audios=audios,
            output_dir=out_dir,
            image_map=image_map,
        )
        print(f"[3/3] Video selesai: {video.output_path} ({video.scene_count} klip)")
    except AffiliateAgentError as exc:
        logger.error(
            "video_cli failed",
            extra={"extra_fields": {"error_code": exc.error_code, "message": exc.message}},
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())