# ai-affiliate-agent

Modular Python monolith for a multi-account, multi-niche AI affiliate marketing agent (Stage A: personal Shopee & TikTok Shop affiliate with manual approval; Stage B: multi-tenant SaaS-ready).

## Phase 0 Status
- **STEP 0.1 — Foundation**: Implemented (config, env validation, logging with secret redaction, exceptions, Asia/Jakarta timezone, domain models, unit tests).
- **STEP 0.2 — Google Sheets**: Pending approval.
- **STEP 0.3 — Telegram & Health**: Pending.
- **STEP 0.4 — Job Management & Multi-Account**: Pending.
- **STEP 0.5 — GitHub Deployment**: Pending.

## Locked Configuration
- Python 3.11+ | Modular Monolith
- Runner: GitHub Actions (ephemeral) + external scheduler: cron-job.org
- Persistent storage (MVP): Google Sheets | Temporary storage: SQLite (never committed)
- Notifications: Telegram Bot | Content language: Indonesian | Publishing: Manual approval
- Budget: IDR 0

## Quick Start (Local)
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
python -m app.main
pytest
ruff check app tests
mypy app
