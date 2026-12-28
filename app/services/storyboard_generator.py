import json

from pydantic import BaseModel, Field
from pydantic import ValidationError as PydanticValidationError

from app.core.exceptions import ValidationError
from app.integrations.gemini.client import GeminiClient
from app.models.content import ContentItem


class StoryboardScene(BaseModel):
    scene_number: int = Field(..., ge=1)
    role: str = Field(..., min_length=2)
    duration_seconds: float = Field(..., ge=2.0, le=15.0)
    voiceover_text: str = Field(..., min_length=5)
    overlay_text: str = Field(..., min_length=2)
    visual_prompt: str = Field(..., min_length=5)


class VideoStoryboard(BaseModel):
    content_id: str = Field(..., min_length=3)
    aspect_ratio: str = Field(default="9:16")
    total_duration_seconds: float = Field(..., ge=8.0, le=60.0)
    scenes: list[StoryboardScene] = Field(..., min_length=3, max_length=6)


def build_storyboard_prompt(item: ContentItem, *, target_seconds: int = 25) -> str:
    """Build a Gemini prompt that turns an affiliate ContentItem into a 9:16 video storyboard."""
    return (
        "Kamu adalah sutradara video pendek afiliasi (Shopee Video / Reels / TikTok) berbahasa Indonesia.\n"
        "ATURAN WAJIB (KEPATUHAN):\n"
        "1. Gunakan HANYA fakta dari judul, isi konten, dan media_prompt yang diberikan.\n"
        "2. DILARANG mengarang testimoni palsu, spesifikasi baru, atau diskon/urgensi palsu.\n"
        "3. Gaya voiceover santai, ramah, sapaan \"kamu\", enak dibaca lantang.\n"
        f"4. Buat 4 adegan berurutan (hook, problem, highlight, cta) dengan total durasi sekitar {target_seconds} detik.\n"
        "5. Kembalikan JSON valid saja sesuai skema ini:\n"
        "{\n"
        f'  "content_id": "{item.content_id}",\n'
        '  "aspect_ratio": "9:16",\n'
        '  "total_duration_seconds": 25,\n'
        '  "scenes": [\n'
        "    {\n"
        '      "scene_number": 1,\n'
        '      "role": "hook",\n'
        '      "duration_seconds": 5,\n'
        '      "voiceover_text": "...",\n'
        '      "overlay_text": "...",\n'
        '      "visual_prompt": "vertical 9:16 shot, ..."\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "   - visual_prompt ditulis dalam bahasa Inggris untuk panduan visual vertikal 9:16.\n"
        "   - WAJIB faceless: sertakan frasa 'no human face, no portrait, product-focused or hands-only POV'.\n"
        "   - Jika menampilkan halaman produk/kartu harga, WAJIB cantumkan harga persis dari Isi Konten/Judul. Jika tidak perlu UI, tulis 'no text, no price tag, no UI overlay'.\n\n"
        "DATA KONTEN:\n"
        f"- Content ID: {item.content_id}\n"
        f"- Platform: {item.platform.value}\n"
        f"- Judul: {item.title}\n"
        f"- Isi Konten:\n{item.body_text}\n"
        f"- Media Prompt Dasar: {item.media_prompt or '-'}\n"
    )


class StoryboardGeneratorService:
    """Generates structured 9:16 short-video storyboards from approved ContentItems."""

    def __init__(self, *, gemini_client: GeminiClient) -> None:
        self._gemini = gemini_client

    def generate(
        self,
        item: ContentItem,
        *,
        target_seconds: int = 25,
    ) -> VideoStoryboard:
        prompt = build_storyboard_prompt(item, target_seconds=target_seconds)
        raw_json = self._gemini.generate_json(prompt)

        try:
            payload = json.loads(raw_json)
            payload.setdefault("content_id", item.content_id)
            storyboard = VideoStoryboard.model_validate(payload)
        except (json.JSONDecodeError, PydanticValidationError) as exc:
            raise ValidationError(
                f"Gemini returned invalid storyboard JSON: {exc}",
                details={"content_id": item.content_id},
            ) from exc

        return storyboard