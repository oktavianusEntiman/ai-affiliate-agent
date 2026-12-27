import pytest
from pydantic import ValidationError as PydanticValidationError

from app.core.exceptions import ComplianceError, ValidationError
from app.models.account import AccountProfile
from app.models.affiliate import AffiliateProgram
from app.models.enums import AffiliateRegistrationStatus, Platform
from app.services.account_service import AccountService, build_default_example_accounts


def test_default_example_accounts_start_not_registered() -> None:
    accounts, programs = build_default_example_accounts()
    assert len(accounts) == 6
    assert all(p.registration_status == AffiliateRegistrationStatus.NOT_REGISTERED for p in programs)


def test_invalid_account_id_and_unsupported_platform() -> None:
    with pytest.raises(PydanticValidationError):
        AccountProfile(
            account_id="BADID",
            account_name="Bad",
            platform=Platform.TIKTOK,
            niche_id="gadget",
            niche_name="Gadget",
        )

    with pytest.raises(PydanticValidationError):
        AccountProfile(
            account_id="ACC-XX-TEST",
            account_name="Bad Platform",
            platform="UNKNOWN",  # type: ignore[arg-type]
            niche_id="gadget",
            niche_name="Gadget",
        )


def test_not_registered_blocked_and_approved_allowed() -> None:
    service = AccountService()
    account = AccountProfile(
        account_id="ACC-SH-GADGET",
        account_name="Shopee Gadget",
        platform=Platform.SHOPEE,
        niche_id="gadget",
        niche_name="Gadget",
    )
    service.register_account(account)

    not_reg = AffiliateProgram(
        program_id="PRG-SH-GADGET",
        account_id="ACC-SH-GADGET",
        platform=Platform.SHOPEE,
    )
    service.register_program(not_reg)

    with pytest.raises(ComplianceError, match="not eligible"):
        service.validate_publishing_eligibility("ACC-SH-GADGET")

    approved = AffiliateProgram(
        program_id="PRG-SH-GADGET",
        account_id="ACC-SH-GADGET",
        platform=Platform.SHOPEE,
        registration_status=AffiliateRegistrationStatus.APPROVED,
        approval_status=AffiliateRegistrationStatus.APPROVED,
    )
    service.register_program(approved)
    service.validate_publishing_eligibility("ACC-SH-GADGET")


def test_account_config_isolation_and_platform_mismatch() -> None:
    service = AccountService()
    account = AccountProfile(
        account_id="ACC-TT-HOME",
        account_name="TikTok Home",
        platform=Platform.TIKTOK,
        niche_id="home_living",
        niche_name="Home Living",
    )
    service.register_account(account)

    fetched = service.get_account("ACC-TT-HOME")
    fetched.account_name = "MUTATED"
    assert service.get_account("ACC-TT-HOME").account_name == "TikTok Home"

    with pytest.raises(ValidationError, match="Platform mismatch"):
        service.register_program(
            AffiliateProgram(
                program_id="PRG-WRONG",
                account_id="ACC-TT-HOME",
                platform=Platform.SHOPEE,
            )
        )
