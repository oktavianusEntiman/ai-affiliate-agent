from typing import Any

import pytest

from app.core.exceptions import ComplianceError
from app.models.affiliate import AffiliateProgram
from app.models.enums import AffiliateRegistrationStatus, Platform
from app.services.account_service import AccountService
from app.services.affiliate_state import can_transition, transition_affiliate_status
from app.services.audit_service import AuditService


class _FakeRepo:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "ACCOUNT_PROFILES": [],
            "AFFILIATE_PROGRAMS": [],
            "AUDIT_LOG": [],
        }

    def list_all(self, worksheet_name: str) -> list[dict[str, Any]]:
        return list(self.tables.get(worksheet_name, []))

    def insert_unique(self, worksheet_name: str, row: dict[str, Any]) -> None:
        self.tables.setdefault(worksheet_name, []).append(dict(row))

    def upsert(self, worksheet_name: str, row: dict[str, Any]) -> str:
        table = self.tables.setdefault(worksheet_name, [])
        pk_map = {
            "ACCOUNT_PROFILES": "account_id",
            "AFFILIATE_PROGRAMS": "program_id",
            "AUDIT_LOG": "audit_id",
        }
        pk = pk_map[worksheet_name]
        for idx, existing in enumerate(table):
            if existing.get(pk) == row.get(pk):
                table[idx] = dict(row)
                return "UPDATED"
        table.append(dict(row))
        return "INSERTED"


def test_valid_and_invalid_transitions() -> None:
    prg = AffiliateProgram(
        program_id="PRG-SH-GADGET",
        account_id="ACC-SH-GADGET",
        platform=Platform.SHOPEE,
    )
    assert can_transition(
        AffiliateRegistrationStatus.NOT_REGISTERED, AffiliateRegistrationStatus.APPLIED
    )
    assert not can_transition(
        AffiliateRegistrationStatus.NOT_REGISTERED, AffiliateRegistrationStatus.APPROVED
    )

    with pytest.raises(ComplianceError, match="Invalid affiliate status transition"):
        transition_affiliate_status(prg, AffiliateRegistrationStatus.APPROVED)

    applied = transition_affiliate_status(
        prg, AffiliateRegistrationStatus.APPLIED, notes="Submitted form"
    )
    assert applied.registration_status == AffiliateRegistrationStatus.APPLIED
    assert applied.affiliate_link_status == "DISABLED"
    assert applied.registration_date != ""

    approved = transition_affiliate_status(applied, AffiliateRegistrationStatus.APPROVED)
    assert approved.registration_status == AffiliateRegistrationStatus.APPROVED
    assert approved.affiliate_link_status == "ENABLED"


def test_seed_is_idempotent_and_update_persists_with_audit() -> None:
    repo = _FakeRepo()
    audit = AuditService(repository=repo)  # type: ignore[arg-type]
    service = AccountService(repository=repo, audit_service=audit)  # type: ignore[arg-type]

    assert service.seed_default_accounts_if_empty() is True
    assert len(repo.tables["ACCOUNT_PROFILES"]) == 6
    assert len(repo.tables["AFFILIATE_PROGRAMS"]) == 6

    # Second seed must NOT overwrite existing rows
    assert service.seed_default_accounts_if_empty() is False
    assert len(repo.tables["ACCOUNT_PROFILES"]) == 6

    # Transition ACC-SH-GADGET: NOT_REGISTERED -> APPLIED -> APPROVED
    service.update_affiliate_status(
        "ACC-SH-GADGET",
        AffiliateRegistrationStatus.APPLIED,
        notes="Registered via Shopee app",
    )
    service.update_affiliate_status(
        "ACC-SH-GADGET",
        AffiliateRegistrationStatus.APPROVED,
        notes="Approved by Shopee",
    )
    service.validate_publishing_eligibility("ACC-SH-GADGET")

    actions = [entry.action for entry in audit.list_entries()]
    assert actions == [
        "accounts_seeded",
        "affiliate_status_updated",
        "affiliate_status_updated",
    ]
