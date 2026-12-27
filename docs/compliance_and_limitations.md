# Compliance Policy & Architectural Limitations (Phase 0)

## 1. Platform Compliance
- **Shopee Affiliate** and **TikTok Shop Affiliate** have separate terms of service and developer policies.
- Phase 0 strictly prohibits scraping restricted catalogs, bypassing authentication/rate limits, automated login, fake testimonials, unverified claims, or click/view/order manipulation.
- Future phases must rely only on officially authorized APIs or permitted manual imports.
- Publishing remains strictly `MANUAL_APPROVAL`; accounts whose affiliate program status is not `APPROVED` cannot pass compliance checks.

## 2. Storage & Concurrency Limitations (MVP)
- **GitHub Actions runners are ephemeral**: no local files or SQLite databases persist across runs.
- **Google Sheets is not a transactional relational database**:
  - Delivery semantics are **best-effort at-most-once per runner**, not distributed exactly-once.
  - Workflow-level `concurrency` (`cancel-in-progress: false`) reduces overlapping runs from GitHub Actions, while `JobManager` enforces in-process locking and idempotency checks against `JOB_EXECUTIONS`.
- SQLite is reserved exclusively for temporary local processing or tests and is ignored by Git.
