from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError as PydanticValidationError

from app.core.exceptions import ValidationError
from app.models.enums import Platform, ProductSourceType
from app.models.product import ProductItem
from app.services.audit_service import AuditService
from app.services.product_service import ProductService


class _FakeProductRepo:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "PRODUCT_CATALOG": [],
            "AUDIT_LOG": [],
        }

    def list_all(self, worksheet_name: str) -> list[dict[str, Any]]:
        return list(self.tables.get(worksheet_name, []))

    def insert_unique(self, worksheet_name: str, row: dict[str, Any]) -> None:
        self.tables.setdefault(worksheet_name, []).append(dict(row))


def test_product_validation_rejects_http_url_and_negative_price() -> None:
    with pytest.raises(PydanticValidationError):
        ProductItem(
            product_id="PRD-001",
            niche_id="gadget",
            platform=Platform.SHOPEE,
            product_name="Earbuds",
            price_idr=-1000,
            affiliate_url="https://shopee.co.id/item-1",
        )

    with pytest.raises(PydanticValidationError):
        ProductItem(
            product_id="PRD-002",
            niche_id="gadget",
            platform=Platform.SHOPEE,
            product_name="Earbuds",
            price_idr=150000,
            affiliate_url="http://insecure.example/item",
        )


def test_add_duplicate_rejected_and_filtering_works() -> None:
    repo = _FakeProductRepo()
    audit = AuditService(repository=repo)  # type: ignore[arg-type]
    service = ProductService(repository=repo, audit_service=audit)  # type: ignore[arg-type]

    p1 = ProductItem(
        product_id="PRD-GADGET-01",
        niche_id="gadget",
        platform=Platform.SHOPEE,
        product_name="Mouse Wireless",
        category="Aksesoris",
        price_idr=129000,
        affiliate_url="https://s.shopee.co.id/mouse01",
        verified_claims=["Bluetooth 5.1", "Garansi 1 tahun"],
    )
    service.add_product(p1)

    with pytest.raises(ValidationError, match="Duplicate product_id"):
        service.add_product(p1)

    p2 = ProductItem(
        product_id="PRD-HOME-01",
        niche_id="home_living",
        platform=Platform.TIKTOK,
        product_name="Lampu Meja LED",
        price_idr=89000,
        affiliate_url="https://vt.tiktok.com/lampu01",
    )
    service.add_product(p2)

    assert len(service.list_products(niche_id="gadget")) == 1
    assert len(service.list_products(platform=Platform.TIKTOK)) == 1
    assert len(repo.tables["PRODUCT_CATALOG"]) == 2
    assert len(repo.tables["AUDIT_LOG"]) == 2


def test_csv_import_and_duplicate_skip(tmp_path: Path) -> None:
    csv_file = tmp_path / "products.csv"
    csv_file.write_text(
        "product_id,niche_id,platform,product_name,category,price_idr,affiliate_url,verified_claims\n"
        "PRD-CSV-01,gadget,SHOPEE,Kabel USB-C 100W,Aksesoris,55000,https://s.shopee.co.id/k1,100W;Braided\n"
        "PRD-CSV-01,gadget,SHOPEE,Kabel USB-C Dup,Aksesoris,55000,https://s.shopee.co.id/k1,100W\n",
        encoding="utf-8",
    )

    service = ProductService()
    summary = service.import_csv(csv_file)
    assert summary == {"imported": 1, "skipped_duplicates": 1}
    loaded = service.list_products()
    assert loaded[0].source_type == ProductSourceType.CSV_IMPORT
    assert loaded[0].verified_claims == ["100W", "Braided"]
