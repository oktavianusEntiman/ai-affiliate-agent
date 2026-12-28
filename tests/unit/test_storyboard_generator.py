import json
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import ValidationError
from app.models.content import ContentItem
from app.models.enums import ContentFormat, ContentStatus, Platform
from app.services.storyboard_generator import StoryboardGeneratorService


def _sample_item() -> ContentItem:
    return ContentItem(
        content_id="CNT-772A899A",
        account_id="ACC-SH-GADGET",
        product_id="PRD-TEST-01",
        platform=Platform.SHOPEE,
        content_format=ContentFormat.PRODUCT_REVIEW,
        title="Mouse Wireless Rp129rb, Ringan & Nyaman Buat Laptopan!",
        body_text=(
            "Buat kamu yang cari kepraktisan tanpa ribet kabel, mouse wireless ringan ini "
            "dibekali Bluetooth 5.1 yang stabil dan garansi resmi 1 tahun. Harganya cuma Rp129,000, "
            "yuk cek detail dan ketersediaannya di Shopee ya!"
        ),
        media_prompt="Close-up of a lightweight wireless mouse next to a laptop on a wooden desk.",
        affiliate_url="https://s.shopee.co.id/testmouse01",
        status=ContentStatus.APPROVED,
    )


def test_storyboard_generator_parses_valid_json() -> None:
    payload = {
        "content_id": "CNT-772A899A",
        "aspect_ratio": "9:16",
        "total_duration_seconds": 22,
        "scenes": [
            {
                "scene_number": 1,
                "role": "hook",
                "duration_seconds": 5,
                "voiceover_text": "Masih ribet pakai mouse kabel pas laptopan?",
                "overlay_text": "Stop Ribet Kabel!",
                "visual_prompt": "Vertical 9:16 shot of cluttered desk with wired mouse.",
            },
            {
                "scene_number": 2,
                "role": "highlight",
                "duration_seconds": 9,
                "voiceover_text": "Mouse wireless ringan ini pakai Bluetooth 5.1 dan garansi resmi 1 tahun.",
                "overlay_text": "Bluetooth 5.1 • Garansi 1 Thn",
                "visual_prompt": "Vertical 9:16 close-up of sleek wireless mouse beside laptop.",
            },
            {
                "scene_number": 3,
                "role": "cta",
                "duration_seconds": 8,
                "voiceover_text": "Harganya cuma Rp129 ribu, cek detailnya di link Shopee ya!",
                "overlay_text": "Rp129rb • Cek di Shopee",
                "visual_prompt": "Vertical 9:16 minimal desk setup with soft daylight.",
            },
        ],
    }
    gemini = MagicMock()
    gemini.generate_json.return_value = json.dumps(payload)

    service = StoryboardGeneratorService(gemini_client=gemini)
    result = service.generate(_sample_item())

    assert result.content_id == "CNT-772A899A"
    assert result.aspect_ratio == "9:16"
    assert len(result.scenes) == 3
    assert result.scenes[0].role == "hook"


def test_storyboard_generator_raises_on_invalid_json() -> None:
    gemini = MagicMock()
    gemini.generate_json.return_value = "not-json"

    service = StoryboardGeneratorService(gemini_client=gemini)
    with pytest.raises(ValidationError):
        service.generate(_sample_item())