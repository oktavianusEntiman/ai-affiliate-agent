from app.compliance.policy import ensure_publishing_compliant
from app.core.exceptions import ValidationError
from app.models.account import AccountProfile
from app.models.affiliate import AffiliateProgram
from app.models.enums import AffiliateRegistrationStatus, Platform
from app.repositories.sheets_repository import SheetsRepository
from app.services.affiliate_state import transition_affiliate_status
from app.services.audit_service import AuditService


def build_default_example_accounts() -> tuple[list[AccountProfile], list[AffiliateProgram]]:
    """Return Phase 0/1 example accounts (all start as NOT_REGISTERED)."""
    specs: tuple[tuple[str, str, Platform, str, str], ...] = (
        ("ACC-TT-GADGET", "TikTok Gadget ID", Platform.TIKTOK, "gadget", "Gadget"),
        ("ACC-TT-HOME", "TikTok Home Living ID", Platform.TIKTOK, "home_living", "Home Living"),
        ("ACC-SH-GADGET", "Shopee Gadget ID", Platform.SHOPEE, "gadget", "Gadget"),
        ("ACC-SH-HOME", "Shopee Home Living ID", Platform.SHOPEE, "home_living", "Home Living"),
        ("ACC-YT-GADGET", "YouTube Gadget ID", Platform.YOUTUBE, "gadget", "Gadget"),
        ("ACC-IG-HOME", "Instagram Home Living ID", Platform.INSTAGRAM, "home_living", "Home Living"),
    )
    accounts: list[AccountProfile] = []
    programs: list[AffiliateProgram] = []

    for account_id, name, platform, niche_id, niche_name in specs:
        accounts.append(
            AccountProfile(
                account_id=account_id,
                account_name=name,
                platform=platform,
                niche_id=niche_id,
                niche_name=niche_name,
            )
        )
        programs.append(
            AffiliateProgram(
                program_id=f"PRG-{account_id.removeprefix('ACC-')}",
                account_id=account_id,
                platform=platform,
                registration_status=AffiliateRegistrationStatus.NOT_REGISTERED,
                approval_status=AffiliateRegistrationStatus.NOT_REGISTERED,
            )
        )

    return accounts, programs


class AccountService:
    """Manages isolated multi-account configurations and affiliate eligibility checks."""

    def __init__(
        self,
        *,
        repository: SheetsRepository | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._repository = repository
        self._audit = audit_service or AuditService()
        self._accounts: dict[str, AccountProfile] = {}
        self._programs: dict[str, AffiliateProgram] = {}

    def register_account(self, account: AccountProfile) -> None:
        if account.account_id in self._accounts:
            raise ValidationError(
                f"Account ID '{account.account_id}' is already registered",
                details={"account_id": account.account_id},
            )
        self._accounts[account.account_id] = account.model_copy(deep=True)

    def register_program(self, program: AffiliateProgram) -> None:
        account = self.get_account(program.account_id)
        if account.platform != program.platform:
            raise ValidationError(
                f"Platform mismatch for account '{account.account_id}'",
                details={
                    "account_platform": account.platform.value,
                    "program_platform": program.platform.value,
                },
            )
        self._programs[program.program_id] = program.model_copy(deep=True)

    def get_account(self, account_id: str) -> AccountProfile:
        if account_id not in self._accounts:
            raise ValidationError(
                f"Account ID '{account_id}' not found",
                details={"account_id": account_id},
            )
        return self._accounts[account_id].model_copy(deep=True)

    def get_program_for_account(self, account_id: str) -> AffiliateProgram | None:
        for program in self._programs.values():
            if program.account_id == account_id:
                return program.model_copy(deep=True)
        return None

    def list_accounts(self, *, platform: Platform | None = None) -> list[AccountProfile]:
        values = list(self._accounts.values())
        if platform is not None:
            values = [acc for acc in values if acc.platform == platform]
        return [acc.model_copy(deep=True) for acc in values]

    def list_programs(self) -> list[AffiliateProgram]:
        return [prg.model_copy(deep=True) for prg in self._programs.values()]

    def load_from_repository(self) -> tuple[int, int]:
        """Load accounts and affiliate programs from Google Sheets repository."""
        if self._repository is None:
            raise ValidationError("SheetsRepository is required to load accounts")

        self._accounts.clear()
        self._programs.clear()

        for row in self._repository.list_all("ACCOUNT_PROFILES"):
            account = AccountProfile.model_validate(row)
            self._accounts[account.account_id] = account

        for row in self._repository.list_all("AFFILIATE_PROGRAMS"):
            program = AffiliateProgram.model_validate(row)
            self._programs[program.program_id] = program

        return len(self._accounts), len(self._programs)

    def seed_default_accounts_if_empty(self, *, actor: str = "system") -> bool:
        """Seed 6 default accounts only if ACCOUNT_PROFILES and AFFILIATE_PROGRAMS are empty."""
        if self._repository is None:
            raise ValidationError("SheetsRepository is required to seed accounts")

        existing_accounts = self._repository.list_all("ACCOUNT_PROFILES")
        existing_programs = self._repository.list_all("AFFILIATE_PROGRAMS")
        if existing_accounts or existing_programs:
            self.load_from_repository()
            return False

        accounts, programs = build_default_example_accounts()
        for acc in accounts:
            self._repository.insert_unique("ACCOUNT_PROFILES", acc.model_dump())
            self._accounts[acc.account_id] = acc.model_copy(deep=True)

        for prg in programs:
            self._repository.insert_unique("AFFILIATE_PROGRAMS", prg.model_dump())
            self._programs[prg.program_id] = prg.model_copy(deep=True)

        self._audit.record(
            actor=actor,
            action="accounts_seeded",
            resource_type="account_profiles",
            resource_id="default_6",
            result="SUCCESS",
            metadata={"accounts_count": len(accounts), "programs_count": len(programs)},
        )
        return True

    def update_affiliate_status(
        self,
        account_id: str,
        target_status: AffiliateRegistrationStatus,
        *,
        notes: str = "",
        registration_date: str | None = None,
        actor: str = "manual_cli",
    ) -> AffiliateProgram:
        """Transition an account's affiliate status, persist if configured, and audit log."""
        self.get_account(account_id)
        program = self.get_program_for_account(account_id)
        if program is None:
            raise ValidationError(
                f"No affiliate program configured for account '{account_id}'",
                details={"account_id": account_id},
            )

        previous = program.registration_status
        updated = transition_affiliate_status(
            program,
            target_status,
            notes=notes,
            registration_date=registration_date,
        )
        self._programs[updated.program_id] = updated.model_copy(deep=True)

        if self._repository is not None:
            self._repository.upsert("AFFILIATE_PROGRAMS", updated.model_dump())

        self._audit.record(
            actor=actor,
            action="affiliate_status_updated",
            resource_type="affiliate_program",
            resource_id=updated.program_id,
            result="SUCCESS",
            metadata={
                "account_id": account_id,
                "from_status": previous.value,
                "to_status": target_status.value,
            },
        )
        return updated.model_copy(deep=True)

    def validate_publishing_eligibility(self, account_id: str) -> None:
        account = self.get_account(account_id)
        program = self.get_program_for_account(account_id)
        if program is None:
            raise ValidationError(
                f"No affiliate program configured for account '{account_id}'",
                details={"account_id": account_id},
            )
        ensure_publishing_compliant(account, program)
