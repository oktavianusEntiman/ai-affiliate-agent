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
    """Map scene_01.png/jpg, scene_02.png/jpg, ... to scene numbers."""
    if images_dir is None or not images_dir.exists():
        return {}
    mapping: dict[int, Path] = {}
    for ext in ("png", "jpg", "jpeg", "webp"):
        for img_path in images_dir.glob(f"scene_*.{ext}"):
            parts = img_path.stem.split("_")
            if len(parts) >= 2 and parts[1].isdigit():
                mapping.setdefault(int(parts[1]), img_path)
    return mapping


def _write_image_prompts(storyboard: VideoStoryboard, images_dir: Path) -> Path:
    """Create images directory and export prompts.txt for manual/AI visual prep."""
    images_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        f"Content ID: {storyboard.content_id}",
        f"Target folder: {images_dir}",
        "Simpan gambar vertikal 9:16 (PNG/JPG/WEBP) sesuai nama file di bawah:",
        "",
    ]
    for scene in sorted(storyboard.scenes, key=lambda s: s.scene_number):
        lines.extend(
            [
                f"scene_{scene.scene_number:02d}.png  ({scene.role}, ~{scene.duration_seconds}s)",
                f"  Overlay : {scene.overlay_text}",
                f"  Prompt  : {scene.visual_prompt}",
                "",
            ]
        )
    prompts_path = images_dir / "prompts.txt"
    prompts_path.write_text("\n".join(lines), encoding="utf-8")
    return prompts_path


def _load_content_item(content_id: str, settings: object) -> object:
    from app.core.config import Settings

    assert isinstance(settings, Settings)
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
    return content_service.get_content(content_id)


def main() -> int:
    parser = argparse.ArgumentParser(description="ai-affiliate-agent Phase 5 local video CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    render_cmd = sub.add_parser("render", help="Generate storyboard, TTS voiceover, and 9:16 MP4")
    render_cmd.add_argument("--content-id", required=True, help="Content ID in CONTENT_QUEUE")
    render_cmd.add_argument("--output-dir", default="output/videos", help="Output base directory")
    render_cmd.add_argument(
        "--images-dir",
        default=None,
        help="Optional folder with scene_01.png etc. (defaults to output/videos/<ID>/images)",
    )
    render_cmd.add_argument("--voice", default=DEFAULT_ID_VOICE, help="edge-tts fallback voice")
    render_cmd.add_argument("--target-seconds", type=int, default=25)
    render_cmd.add_argument(
        "--reuse-storyboard",
        action="store_true",
        help="Reuse existing storyboard.json if present",
    )

    prep_cmd = sub.add_parser(
        "prepare-images",
        help="Create images/ folder and prompts.txt from existing storyboard.json",
    )
    prep_cmd.add_argument("--content-id", required=True, help="Content ID")
    prep_cmd.add_argument("--output-dir", default="output/videos", help="Output base directory")

    args = parser.parse_args()
    settings = get_settings()
    logger = configure_logging(settings.log_level)

    try:
        out_dir = Path(args.output_dir)
        work_dir = out_dir / args.content_id
        sb_path = work_dir / "storyboard.json"

        if args.command == "prepare-images":
            if not sb_path.exists():
                print(f"storyboard.json belum ada di {sb_path}. Jalankan render dulu.")
                return 1
            storyboard = VideoStoryboard.model_validate_json(sb_path.read_text(encoding="utf-8"))
            images_dir = work_dir / "images"
            prompts_path = _write_image_prompts(storyboard, images_dir)
            print(f"Folder gambar siap: {images_dir}")
            print(f"Daftar prompt     : {prompts_path}")
            return 0

        work_dir.mkdir(parents=True, exist_ok=True)

        # 1. Storyboard
        if args.reuse_storyboard and sb_path.exists():
            storyboard = VideoStoryboard.model_validate_json(sb_path.read_text(encoding="utf-8"))
            print(f"[1/3] Storyboard dimuat ulang: {sb_path} ({len(storyboard.scenes)} adegan)")
        else:
            from app.models.content import ContentItem

            item = _load_content_item(args.content_id, settings)
            assert isinstance(item, ContentItem)
            gemini = GeminiClient(settings)
            storyboard_svc = StoryboardGeneratorService(gemini_client=gemini)
            storyboard = storyboard_svc.generate(item, target_seconds=args.target_seconds)
            sb_path.write_text(
                json.dumps(storyboard.model_dump(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(f"[1/3] Storyboard tersimpan: {sb_path} ({len(storyboard.scenes)} adegan)")

        # 2. Voiceover
        vo_svc = VoiceoverService(voice=args.voice)
        audios = vo_svc.synthesize_storyboard(storyboard, output_dir=out_dir)
        print(f"[2/3] Voiceover selesai: {len(audios)} file MP3 (voice={args.voice})")

        # 3. Assemble video (auto-detect work_dir/images if --images-dir omitted)
        images_dir = Path(args.images_dir) if args.images_dir else work_dir / "images"
        image_map = _resolve_images(images_dir)
        assembler = VideoAssemblerService()
        video = assembler.assemble(
            storyboard=storyboard,
            audios=audios,
            output_dir=out_dir,
            image_map=image_map,
        )
        print(
            f"[3/3] Video selesai: {video.output_path} "
            f"({video.scene_count} klip, {len(image_map)} gambar terpasang)"
        )
    except AffiliateAgentError as exc:
        logger.error(
            "video_cli failed",
            extra={"extra_fields": {"error_code": exc.error_code, "message": exc.message}},
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())