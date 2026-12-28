from collections import defaultdict
from datetime import date, timedelta

from pydantic import BaseModel, Field

from app.core.timezone import now_jakarta_iso
from app.models.metrics import ContentMetric
from app.services.metrics_service import MetricsService


class EntityPerformance(BaseModel):
    entity_id: str
    views: int = 0
    clicks: int = 0
    orders: int = 0
    commission_idr: int = 0

    @property
    def ctr(self) -> float:
        if self.views == 0:
            return 0.0
        return self.clicks / self.views

    @property
    def cvr(self) -> float:
        if self.clicks == 0:
            return 0.0
        return self.orders / self.clicks


class PerformanceReport(BaseModel):
    period_label: str
    generated_at: str = Field(default_factory=now_jakarta_iso)
    entries_count: int = 0
    total_views: int = 0
    total_clicks: int = 0
    total_orders: int = 0
    total_commission_idr: int = 0
    by_platform: list[EntityPerformance] = Field(default_factory=list)
    top_accounts: list[EntityPerformance] = Field(default_factory=list)
    top_products: list[EntityPerformance] = Field(default_factory=list)
    top_contents: list[EntityPerformance] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)

    @property
    def avg_ctr(self) -> float:
        if self.total_views == 0:
            return 0.0
        return self.total_clicks / self.total_views

    @property
    def avg_cvr(self) -> float:
        if self.total_clicks == 0:
            return 0.0
        return self.total_orders / self.total_clicks


def _aggregate(
    metrics: list[ContentMetric],
    key_fn: str,
) -> list[EntityPerformance]:
    buckets: dict[str, dict[str, int]] = defaultdict(
        lambda: {"views": 0, "clicks": 0, "orders": 0, "commission_idr": 0}
    )
    for m in metrics:
        if key_fn == "platform":
            entity_id = m.platform.value
        else:
            entity_id = str(getattr(m, key_fn))
        bucket = buckets[entity_id]
        bucket["views"] += m.views
        bucket["clicks"] += m.clicks
        bucket["orders"] += m.orders
        bucket["commission_idr"] += m.commission_idr

    ranked = [
        EntityPerformance(
            entity_id=entity_id,
            views=vals["views"],
            clicks=vals["clicks"],
            orders=vals["orders"],
            commission_idr=vals["commission_idr"],
        )
        for entity_id, vals in buckets.items()
    ]
    ranked.sort(key=lambda item: (item.commission_idr, item.orders, item.clicks), reverse=True)
    return ranked


def _build_recommendations(
    top_products: list[EntityPerformance],
    top_contents: list[EntityPerformance],
    *,
    low_ctr_threshold: float = 0.02,
    min_views_for_ctr: int = 500,
    min_clicks_for_order_check: int = 30,
) -> list[str]:
    recs: list[str] = []

    if top_products and top_products[0].commission_idr > 0:
        best = top_products[0]
        recs.append(
            f"Produk terbaik {best.entity_id} menghasilkan Rp{best.commission_idr:,}; "
            "buat variasi konten dengan format lain."
        )

    for item in top_contents:
        if item.views >= min_views_for_ctr and item.ctr < low_ctr_threshold:
            recs.append(
                f"Konten {item.entity_id} punya views tinggi ({item.views}) tapi CTR rendah "
                f"({item.ctr * 100:.2f}%); evaluasi hook, judul, dan CTA."
            )
            break

    for item in top_contents:
        if item.clicks >= min_clicks_for_order_check and item.orders == 0:
            recs.append(
                f"Konten {item.entity_id} mencatat {item.clicks} klik tanpa order; "
                "tinjau kecocokan harga, promo, atau deskripsi produk."
            )
            break

    if not recs:
        recs.append("Teruskan konsistensi posting dan lengkapi pencatatan metrik mingguan.")

    return recs


class AnalyticsService:
    """Aggregates CONTENT_METRICS into performance reports with rule-based recommendations."""

    def __init__(self, metrics_service: MetricsService) -> None:
        self._metrics = metrics_service

    def build_report(
        self,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        days: int | None = None,
        top_n: int = 3,
    ) -> PerformanceReport:
        """Build a PerformanceReport for a given date range or rolling window."""
        eff_start = start_date
        eff_end = end_date

        if days is not None and eff_start is None and eff_end is None:
            today = date.fromisoformat(now_jakarta_iso()[:10])
            eff_end = today.isoformat()
            eff_start = (today - timedelta(days=max(days - 1, 0))).isoformat()

        if eff_start and eff_end:
            period_label = f"{eff_start} s.d. {eff_end}"
        elif eff_start:
            period_label = f"Sejak {eff_start}"
        elif eff_end:
            period_label = f"Hingga {eff_end}"
        else:
            period_label = "Semua Periode"

        rows = self._metrics.list_metrics(start_date=eff_start, end_date=eff_end)
        if not rows:
            return PerformanceReport(
                period_label=period_label,
                recommendations=["Belum ada data metrik pada periode ini."],
            )

        total_views = sum(m.views for m in rows)
        total_clicks = sum(m.clicks for m in rows)
        total_orders = sum(m.orders for m in rows)
        total_commission = sum(m.commission_idr for m in rows)

        by_platform = _aggregate(rows, "platform")
        top_accounts = _aggregate(rows, "account_id")[:top_n]
        top_products = _aggregate(rows, "product_id")[:top_n]
        all_contents = _aggregate(rows, "content_id")
        top_contents = all_contents[:top_n]
        recommendations = _build_recommendations(top_products, all_contents)

        return PerformanceReport(
            period_label=period_label,
            entries_count=len(rows),
            total_views=total_views,
            total_clicks=total_clicks,
            total_orders=total_orders,
            total_commission_idr=total_commission,
            by_platform=by_platform,
            top_accounts=top_accounts,
            top_products=top_products,
            top_contents=top_contents,
            recommendations=recommendations,
        )
