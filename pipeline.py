import json
import re
import sqlite3
import time
from typing import Any

import requests

API_BASE_URL = "http://127.0.0.1:8000/api/v1/assets"
DB_PATH = "assets.db"
REQUEST_TIMEOUT = (3.05, 10)
MAX_RETRIES = 5

_SECRET_KEYS = re.compile(r"(?:api[_-]?key|secret|token|password|credential|authorization)", re.I)
_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)


def init_db(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute(
        "CREATE TABLE IF NOT EXISTS asset_owners "
        "(owner_id TEXT PRIMARY KEY, owner_name TEXT NOT NULL, department TEXT NOT NULL)"
    )
    cur.executemany(
        "INSERT OR IGNORE INTO asset_owners VALUES (?, ?, ?)",
        [
            ("own-1", "Alice Sharma", "Security"),
            ("own-2", "Bob Verma", "Data Platform"),
            ("own-3", "Charlie Rao", "AI Engineering"),
        ],
    )
    cur.execute(
        "CREATE TABLE IF NOT EXISTS cloud_assets "
        "(asset_id TEXT PRIMARY KEY, name TEXT, tenant_id TEXT, owner_id TEXT, "
        "provider TEXT, risk_score INTEGER, region TEXT, raw_metadata TEXT)"
    )
    conn.commit()
    return conn


def fetch_all_assets(base_url: str = API_BASE_URL) -> list[dict]:
    """Fetch every API page, retrying transient failures with bounded waits."""
    all_records: list[dict] = []
    page = 1
    seen_pages: set[int] = set()
    with requests.Session() as session:
        while page is not None:
            if page in seen_pages:
                raise ValueError(f"API pagination loop detected at page {page}")
            seen_pages.add(page)
            for attempt in range(MAX_RETRIES + 1):
                try:
                    response = session.get(
                        base_url, params={"page": page}, timeout=REQUEST_TIMEOUT
                    )
                except requests.RequestException:
                    if attempt == MAX_RETRIES:
                        raise
                    time.sleep(min(0.25 * (2**attempt), 4))
                    continue
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt == MAX_RETRIES:
                        response.raise_for_status()
                    if response.status_code == 429:
                        retry_after = response.headers.get("Retry-After", "1")
                        try:
                            delay = max(0.0, float(retry_after))
                        except ValueError:
                            delay = 1.0
                    else:
                        delay = min(0.25 * (2**attempt), 4)
                    time.sleep(delay)
                    continue
                response.raise_for_status()
                payload = response.json()
                all_records.extend(payload.get("data", []))
                next_page = payload.get("next_page")
                if next_page is None:
                    total_pages = payload.get("total_pages")
                    page = page + 1 if total_pages is not None and page < total_pages else None
                else:
                    page = int(next_page)
                break
    return all_records


def _scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: "[REDACTED]" if _SECRET_KEYS.search(str(key)) else _scrub(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith(("{", "[")):
            try:
                embedded = json.loads(stripped)
            except (TypeError, ValueError):
                pass
            else:
                return json.dumps(_scrub(embedded), sort_keys=True)
        return _EMAIL.sub("[REDACTED]", value)
    return value


def clean_record(raw: dict) -> dict:
    metadata = raw.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    safe_metadata = _scrub(metadata)
    risk = raw.get("risk_score")
    try:
        risk_score = int(risk) if risk is not None and str(risk).strip() else None
    except (TypeError, ValueError):
        risk_score = None
    return {
        "asset_id": raw["asset_id"],
        "name": raw["name"],
        "tenant_id": str(raw["tenant_id"]).strip().casefold(),
        "owner_id": raw["owner_id"],
        "provider": raw["provider"],
        "risk_score": risk_score,
        "region": safe_metadata.get("region"),
        "raw_metadata": json.dumps(safe_metadata, sort_keys=True),
    }


def save_assets(conn: sqlite3.Connection, records: list[dict]) -> None:
    conn.executemany(
        """INSERT INTO cloud_assets
           (asset_id, name, tenant_id, owner_id, provider, risk_score, region, raw_metadata)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(asset_id) DO UPDATE SET
             name=excluded.name, tenant_id=excluded.tenant_id, owner_id=excluded.owner_id,
             provider=excluded.provider, risk_score=excluded.risk_score,
             region=excluded.region, raw_metadata=excluded.raw_metadata""",
        [
            (
                record["asset_id"], record["name"], record["tenant_id"],
                record["owner_id"], record["provider"], record["risk_score"],
                record["region"], record["raw_metadata"],
            )
            for record in records
        ],
    )
    conn.commit()


def get_tenant_risk_summary(conn: sqlite3.Connection) -> list[tuple]:
    cur = conn.cursor()
    cur.execute(
        """SELECT a.tenant_id, o.department, COUNT(a.asset_id), ROUND(AVG(a.risk_score), 2)
           FROM cloud_assets AS a
           JOIN asset_owners AS o ON a.owner_id = o.owner_id
           GROUP BY a.tenant_id, o.department ORDER BY a.tenant_id, o.department"""
    )
    return cur.fetchall()


def run_pipeline(db_path: str = DB_PATH, base_url: str = API_BASE_URL) -> None:
    conn = init_db(db_path)
    try:
        save_assets(conn, [clean_record(record) for record in fetch_all_assets(base_url)])
    finally:
        conn.close()


if __name__ == "__main__":
    run_pipeline()
    print("Pipeline finished.")
