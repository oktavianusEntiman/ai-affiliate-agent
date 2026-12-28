import csv
from pathlib import Path

from pydantic import ValidationError as PydanticValidationError

from app.core.exceptions import ValidationError
from app.models.enums import Platform, ProductSourceType, ProductStatus
from app.models.product import ProductItem
from app.repositories.sheets_repository import SheetsRepository
from app.services.audit_service import AuditService


class ProductService:
    """Manages manual/CSV-imported product catalog without scraping."""

    def __init__(
        self,
        *,
        repository: SheetsRepository | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._repository = repository
        self._audit = audit_service or AuditService()
        self._products: dict[str, ProductItem] = {}

    def load_from_repository(self) -> int:
        """Load product catalog rows from Google Sheets."""
        if self._repository is None:
            raise ValidationError("SheetsRepository is required to load products")
        self._products.clear()
        for row in self._repository.list_all("PRODUCT_CATALOG"):
            item = ProductItem.model_validate(row)
            self._products[item.product_id] = item
        return len(self._products)

    def add_product(self, product: ProductItem, *, actor: str = "manual_cli") -> ProductItem:
        """Add a single validated product, rejecting duplicate product_id."""
        if product.product_id in self._products:
            raise ValidationError(
                f"Duplicate product_id '{product.product_id}'",
                details={"product_id": product.product_id},
            )

        if self._repository is not None:
            self._repository.insert_unique("PRODUCT_CATALOG", product.to_sheet_row())

        stored = product.model_copy(deep=True)
        self._products[stored.product_id] = stored

        self._audit.record(
            actor=actor,
            action="product_added",
            resource_type="product",
            resource_id=stored.product_id,
            result="SUCCESS",
            metadata={
                "platform": stored.platform.value,
                "niche_id": stored.niche_id,
                "source_type": stored.source_type.value,
            },
        )
        return stored.model_copy(deep=True)

    def import_csv(self, csv_path: Path, *, actor: str = "csv_import") -> dict[str, int]:
        """Import products from a local CSV file with duplicate skipping."""
        if not csv_path.exists():
            raise ValidationError(
                f"CSV file not found: {csv_path}",
                details={"csv_path": str(csv_path)},
            )

        imported = 0
        skipped_duplicates = 0

        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row_index, row in enumerate(reader, start=2):
                product_id = str(row.get("product_id", "")).strip()
                if product_id in self._products:
                    skipped_duplicates += 1
                    continue

                try:
                    item = ProductItem(
                        product_id=product_id,
                        niche_id=str(row.get("niche_id", "")).strip(),
                        platform=Platform(str(row.get("platform", "")).strip().upper()),
                        product_name=str(row.get("product_name", "")).strip(),
                        category=str(row.get("category", "")).strip(),
                        price_idr=int(str(row.get("price_idr", "0")).strip()),
                        affiliate_url=str(row.get("affiliate_url", "")).strip(),
                        source_type=ProductSourceType.CSV_IMPORT,
                        verified_claims=ProductItem.parse_verified_claims(row.get("verified_claims", "")),
                        status=ProductStatus(
                            str(row.get("status", "ACTIVE")).strip().upper() or "ACTIVE"
                        ),
                    )
                except (ValueError, PydanticValidationError) as exc:
                    raise ValidationError(
                        f"Invalid product data at CSV row {row_index}: {exc}",
                        details={"row": row_index, "product_id": product_id},
                    ) from exc

                self.add_product(item, actor=actor)
                imported += 1

        return {"imported": imported, "skipped_duplicates": skipped_duplicates}

    def list_products(
        self,
        *,
        niche_id: str | None = None,
        platform: Platform | None = None,
        active_only: bool = True,
    ) -> list[ProductItem]:
        """List products filtered by niche, platform, and active status."""
        items = list(self._products.values())
        if active_only:
            items = [i for i in items if i.status == ProductStatus.ACTIVE]
        if niche_id is not None:
            items = [i for i in items if i.niche_id == niche_id]
        if platform is not None:
            items = [i for i in items if i.platform == platform]
        return [i.model_copy(deep=True) for i in items]
