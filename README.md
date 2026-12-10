# Data Engineer Intern Practical Assessment

**Time Limit:** 60-75 minutes | **Stack:** Python 3, requests/httpx, SQLite, pytest

## Setup
1. `pip install -r requirements.txt`
2. Terminal 1: `python mock_api.py`
3. Terminal 2: `python pipeline.py`

## Your Mission
1. **API Collector (`fetch_all_assets`):** Dynamically paginate all pages; handle `429` (respect `Retry-After`) and `500` errors with retries/timeouts.
2. **Data Cleaning & Security (`clean_record`):** Inspect the raw API JSON—find and fix all data quality and PII/secret issues before saving to DB. Normalize `tenant_id` casing and handle null/string `risk_score`.
3. **Idempotent SQL (`init_db`, `save_assets`, `get_tenant_risk_summary`):** Running `pipeline.py` twice must keep 4 unique rows (`ON CONFLICT DO UPDATE`). Use parameterized queries and fix the SQL `JOIN`.
4. **Tests (`tests/test_pipeline.py`):** Add at least 3 `pytest` tests for PII scrubbing, idempotency, and edge cases.

## Submission
1. Push to your GitHub repo and ensure **GitHub Actions** passes (green check).
2. Submit your Repo URL + a **3-5 minute unedited screen recording** (Loom/Drive) running `pipeline.py` twice, running `pytest -v`, and explaining one undocumented data/security issue you found.
