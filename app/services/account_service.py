from app.compliance.policy import ensure_publishing_compliant
from app.core.exceptions import ValidationError
from app.models.account import AccountProfile
from app.models.affiliate import AffiliateProgram
from app.models.enums import AffiliateRegistrationStatus, Platform


def build_default_example_accounts() -> tuple[list[AccountProfile], list[AffiliateProgram]]:
    """Return Phase 0 example accounts (all start as NOT_REGISTERED)."""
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

    def __init__(self) -> None:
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
        values = self._accounts.values()
        if platform is not None:
            values = [acc for acc in values if acc.platform == platform]  # type: ignore[assignment]
        return [acc.model_copy(deep=True) for acc in values]

    def validate_publishing_eligibility(self, account_id: str) -> None:
        account = self.get_account(account_id)
        program = self.get_program_for_account(account_id)
        if program is None:
            raise ValidationError(
                f"No affiliate program configured for account '{account_id}'",
                details={"account_id": account_id},
            )
        ensure_publishing_compliant(account, program)
