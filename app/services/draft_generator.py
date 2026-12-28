import json
import uuid

from pydantic import BaseModel, Field
from pydantic import ValidationError as PydanticValidationError

from app.core.exceptions import ValidationError
from app.integrations.gemini.client import GeminiClient
from app.models.content import ContentItem
from app.models.enums import ContentFormat, ContentStatus, Platform
from app.models.product import ProductItem
from app.services.content_service import ContentService


class GeneratedDraft(BaseModel):
    title: str = Field(..., min_length=3)
    body_text: str = Field(..., min_length=10)
    media_prompt: str = Field(default="")


def build_draft_prompt(
    product: ProductItem,
    *,
    platform: Platform,
    content_format: ContentFormat,
) -> str:
    """Build a friendly, persuasive, compliant Indonesian affiliate prompt using verified facts only."""
    claims_text = (
        "\n".join(f"- {claim}" for claim in product.verified_claims)
        if product.verified_claims
        else "- (Tidak ada klaim spesifikasi tambahan; jangan mengarang spesifikasi.)"
    )
    return (
        "Kamu adalah kreator konten afiliasi Indonesia yang ramah, santai, jujur, dan persuasif "
        "seperti teman yang kasih rekomendasi berguna (bukan gaya brosur atau iklan TV).\n"
        "ATURAN WAJIB (KEPATUHAN):\n"
        "1. Gunakan HANYA fakta dari data produk dan daftar klaim terverifikasi di bawah ini.\n"
        "2. DILARANG membuat testimoni palsu, pengalaman pribadi fiktif, klaim kesehatan/hasil berlebihan, "
        "atau diskon/stok/urgensi palsu yang tidak disebutkan.\n"
        "3. Tulis dalam bahasa Indonesia yang natural dan cocok untuk format "
        f"{content_format.value} di platform {platform.value}.\n"
        "4. Kembalikan JSON valid saja dengan tepat 3 kunci: "
        '{"title": "...", "body_text": "...", "media_prompt": "..."}.\n'
        "   - media_prompt ditulis singkat dalam bahasa Inggris untuk panduan visual produk.\n\n"
        "PANDUAN GAYA BAHASA & PENJUALAN:\n"
        "- Gunakan sapaan \"kamu\" (hindari \"Anda\").\n"
        "- Hindari pembuka klise seperti \"Sedang mencari...\", \"Dapatkan produk ini...\", "
        "atau \"Solusi terbaik untuk Anda...\".\n"
        "- Buat title yang singkat, menarik, dan relatable (boleh sebut harga bila relevan).\n"
        "- Susun body_text dalam 2 paragraf pendek (3-5 kalimat total):\n"
        "  1) Hook santai: angkat situasi atau kebutuhan nyata yang relevan dengan kategori produk.\n"
        "  2) Alasan beli yang natural: selipkan harga dan klaim terverifikasi dengan mengalir.\n"
        "  3) Soft CTA ramah: ajak pembaca cek detail atau stok terbaru di platform tanpa memaksa.\n\n"
        "DATA PRODUK:\n"
        f"- Nama Produk: {product.product_name}\n"
        f"- Kategori: {product.category or '-'}\n"
        f"- Harga: Rp{product.price_idr:,}\n"
        f"- Niche: {product.niche_id}\n"
        f"- Platform: {platform.value}\n"
        "- Klaim Terverifikasi:\n"
        f"{claims_text}\n"
    )


class DraftGeneratorService:
    """Generates compliant Indonesian affiliate drafts via Gemini and saves them as DRAFT."""

    def __init__(
        self,
        *,
        gemini_client: GeminiClient,
        content_service: ContentService,
    ) -> None:
        self._gemini = gemini_client
        self._content_service = content_service

    def generate_and_save_draft(
        self,
        *,
        account_id: str,
        product: ProductItem,
        content_format: ContentFormat = ContentFormat.PRODUCT_REVIEW,
        content_id: str | None = None,
        actor: str = "gemini_draft_generator",
    ) -> ContentItem:
        """Generate a draft from verified product data and store it in DRAFT status."""
        prompt = build_draft_prompt(
            product,
            platform=product.platform,
            content_format=content_format,
        )
        raw_json = self._gemini.generate_json(prompt)

        try:
            payload = json.loads(raw_json)
            draft_output = GeneratedDraft.model_validate(payload)
        except (json.JSONDecodeError, PydanticValidationError) as exc:
            raise ValidationError(
                f"Gemini returned invalid draft JSON: {exc}",
                details={"product_id": product.product_id},
            ) from exc

        cid = content_id or f"CNT-{uuid.uuid4().hex[:8].upper()}"
        item = ContentItem(
            content_id=cid,
            account_id=account_id,
            product_id=product.product_id,
            platform=product.platform,
            content_format=content_format,
            language="id",
            title=draft_output.title.strip(),
            body_text=draft_output.body_text.strip(),
            media_prompt=draft_output.media_prompt.strip(),
            affiliate_url=product.affiliate_url,
            status=ContentStatus.DRAFT,
        )
        return self._content_service.create_draft(item, actor=actor)
