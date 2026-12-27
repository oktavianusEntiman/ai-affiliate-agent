# GitHub Secrets & cron-job.org Setup Guide

## 1. Required GitHub Repository Secrets

Navigate to **Repository Settings -> Secrets and variables -> Actions -> New repository secret**:

| Secret Name | Purpose |
|---|---|
| `GOOGLE_SPREADSHEET_ID` | Target Google Spreadsheet ID (from URL) |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | Full JSON content of the Google Cloud Service Account |
| `TELEGRAM_BOT_TOKEN` | Telegram Bot API token from `@BotFather` |
| `TELEGRAM_CHAT_ID` | Target chat/user ID for health reports and alerts |

> **Note:** `GEMINI_API_KEY` is **NOT** required in Phase 0. Never commit `.env` or service account JSON files.

## 2. GitHub Fine-Grained PAT (for cron-job.org)

1. Go to **GitHub Settings -> Developer settings -> Personal access tokens -> Fine-grained tokens**.
2. Select **Only select repositories** -> choose `ai-affiliate-agent`.
3. Under **Repository permissions**, grant **only**:
   - **Actions**: `Read and write`
   - **Metadata**: `Read-only` (default)
4. Do **not** grant `Contents: Read and write` or admin permissions.

## 3. cron-job.org Configuration (Primary External Scheduler)

- **URL:** `https://api.github.com/repos/oktavianusentiman/ai-affiliate-agent/actions/workflows/affiliate_pipeline.yml/dispatches`
- **Method:** `POST`
- **Headers:**
  - `Accept: application/vnd.github+json`
  - `Authorization: Bearer <FINE_GRAINED_PAT>`
  - `X-GitHub-Api-Version: 2022-11-28`
  - `Content-Type: application/json`
- **Body:**
  ```json
  {
    "ref": "main",
    "inputs": {
      "mode": "health_check"
    }
  }
Expected Response: HTTP 204 No Content.
