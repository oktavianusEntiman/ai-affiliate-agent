import json
from unittest.mock import MagicMock

import pytest

from app.core.config import Settings
from app.core.exceptions import ValidationError
from app.integrations.gemini.client import GeminiAPIError, GeminiClient
from app.models.account import AccountProfile
from app.models.enums import ContentFormat, ContentStatus, Platform
from app.models.product import ProductItem
from app.services.account_service import AccountService
from app.services.content_service import ContentService
from app.services.draft_generator import DraftGeneratorService, build_draft_prompt


def _make_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        GEMINI_API_KEY="AIzaTESTSECRETKEY1234567890",
        GEMINI_MODEL="gemini-2.5-flash",
    )


def _sample_product() -> ProductItem:
    return ProductItem(
        product_id="PRD-GADGET-01",
        niche_id="gadget",
        platform=Platform.SHOPEE,
        product_name="Mouse Wireless Ringan",
        category="Aksesoris",
        price_idr=129000,
        affiliate_url="https://s.shopee.co.id/mouse01",
        verified_claims=["Bluetooth 5.1", "Garansi resmi 1 tahun"],
    )


def _make_content_service() -> ContentService:
    accounts = AccountService()
    accounts.register_account(
        AccountProfile(
            account_id="ACC-SH-GADGET",
            account_name="Shopee Gadget ID",
            platform=Platform.SHOPEE,
            niche_id="gadget",
            niche_name="Gadget",
        )
    )
    return ContentService(account_service=accounts)


def test_build_draft_prompt_includes_guardrails_and_verified_claims() -> None:
    prompt = build_draft_prompt(
        _sample_product(),
        platform=Platform.SHOPEE,
        content_format=ContentFormat.PRODUCT_REVIEW,
    )
    assert "Bluetooth 5.1" in prompt
    assert "Garansi resmi 1 tahun" in prompt
    assert "DILARANG membuat testimoni palsu" in prompt


def test_generate_and_save_draft_success() -> None:
    fake_gemini = MagicMock(spec=GeminiClient)
    fake_gemini.generate_json.return_value = json.dumps(
        {
            "title": "Review Mouse Wireless Ringan Rp129.000",
            "body_text": "Hadir dengan koneksi Bluetooth 5.1 dan garansi resmi 1 tahun.",
            "media_prompt": "Minimalist desk flat-lay with compact wireless mouse",
        }
    )

    content_service = _make_content_service()
    generator = DraftGeneratorService(
        gemini_client=fake_gemini,
        content_service=content_service,
    )
    saved = generator.generate_and_save_draft(
        account_id="ACC-SH-GADGET",
        product=_sample_product(),
        content_id="CNT-GEM-001",
    )

    assert saved.content_id == "CNT-GEM-001"
    assert saved.status == ContentStatus.DRAFT
    assert saved.language == "id"
    assert "Bluetooth 5.1" in saved.body_text


def test_generate_and_save_draft_rejects_invalid_json() -> None:
    fake_gemini = MagicMock(spec=GeminiClient)
    fake_gemini.generate_json.return_value = "bukan json"

    generator = DraftGeneratorService(
        gemini_client=fake_gemini,
        content_service=_make_content_service(),
    )
    with pytest.raises(ValidationError, match="invalid draft JSON"):
        generator.generate_and_save_draft(
            account_id="ACC-SH-GADGET",
            product=_sample_product(),
        )


def test_gemini_client_redacts_api_key_on_error() -> None:
    settings = _make_settings()
    mock_session = MagicMock()
    mock_response = MagicMock()
    mock_response.status_code = 400
    mock_response.text = f"Bad request for key {settings.gemini_api_key.get_secret_value()}"
    mock_session.post.return_value = mock_response

    client = GeminiClient(settings, session=mock_session, max_retries=0)
    with pytest.raises(GeminiAPIError) as exc_info:
        client.generate_json("test prompt")

    assert settings.gemini_api_key.get_secret_value() not in str(exc_info.value)


def test_gemini_client_retries_429_and_succeeds() -> None:
    settings = _make_settings()
    mock_session = MagicMock()

    resp_429 = MagicMock(status_code=429, text="Rate limit")
    resp_ok = MagicMock(status_code=200)
    resp_ok.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [{"text": '{"title":"OK","body_text":"Cukup panjang untuk tes","media_prompt":""}'}]
                }
            }
        ]
    }
    mock_session.post.side_effect = [resp_429, resp_ok]

    client = GeminiClient(settings, session=mock_session, max_retries=1, backoff_seconds=0.0)
    raw = client.generate_json("test prompt")
    assert '"title":"OK"' in raw
    assert mock_session.post.call_count == 2
