import json

from pipeline import (
    clean_record,
    fetch_all_assets,
    get_tenant_risk_summary,
    init_db,
    save_assets,
)
from mock_api import PAGES


def _asset(**overrides):
    record = {
        "asset_id": "ast-1",
        "name": "storage",
        "tenant_id": "Tenant_A",
        "owner_id": "own-1",
        "provider": "AWS",
        "risk_score": "42",
        "metadata": {
            "region": "us-east-1",
            "api_key": "sk-live-secret",
            "contact_email": "alice@example.com",
            "raw_config": '{"secret_token":"secret-value"}',
        },
    }
    record.update(overrides)
    return record


def test_db_initializes_owners(tmp_path):
    conn = init_db(str(tmp_path / "test.db"))
    assert conn.execute("SELECT COUNT(*) FROM asset_owners").fetchone()[0] == 3
    conn.close()


def test_clean_record_scrubs_nested_pii_and_secrets():
    cleaned = clean_record(_asset())
    metadata = json.loads(cleaned["raw_metadata"])
    assert cleaned["tenant_id"] == "tenant_a"
    assert metadata["api_key"] == "[REDACTED]"
    assert metadata["contact_email"] == "[REDACTED]"
    assert "secret-value" not in metadata["raw_config"]
    assert cleaned["risk_score"] == 42


def test_save_assets_is_idempotent_and_updates_existing_rows(tmp_path):
    conn = init_db(str(tmp_path / "test.db"))
    first = clean_record(_asset())
    changed = clean_record(_asset(risk_score=80))
    save_assets(conn, [first])
    save_assets(conn, [changed])
    assert conn.execute("SELECT COUNT(*) FROM cloud_assets").fetchone()[0] == 1
    assert conn.execute("SELECT risk_score FROM cloud_assets").fetchone()[0] == 80
    conn.close()


def test_null_and_invalid_values_and_missing_metadata():
    cleaned = clean_record(_asset(risk_score=None, metadata=None))
    assert cleaned["risk_score"] is None
    assert cleaned["region"] is None
    assert json.loads(cleaned["raw_metadata"]) == {}
    assert clean_record(_asset(risk_score="bad"))["risk_score"] is None


def test_fetch_all_assets_follows_pagination_and_retries(monkeypatch):
    import pipeline

    class Response:
        def __init__(self, payload, status=200, headers=None):
            self.payload = payload
            self.status_code = status
            self.headers = headers or {}

        def json(self):
            return self.payload

        def raise_for_status(self):
            if self.status_code >= 400:
                raise pipeline.requests.HTTPError(str(self.status_code))

    calls = {}

    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, params, timeout):
            page = params["page"]
            calls[page] = calls.get(page, 0) + 1
            if page == 2 and calls[page] == 1:
                return Response({}, 429, {"Retry-After": "0"})
            return Response(PAGES[page])

    monkeypatch.setattr(pipeline.requests, "Session", Session)
    monkeypatch.setattr(pipeline.time, "sleep", lambda _: None)
    records = fetch_all_assets("http://example.test/assets")
    assert len(records) == 5
    assert calls[2] == 2


def test_risk_summary_joins_on_owner_id(tmp_path):
    conn = init_db(str(tmp_path / "test.db"))
    save_assets(conn, [clean_record(_asset())])
    assert get_tenant_risk_summary(conn) == [("tenant_a", "Security", 1, 42.0)]
    conn.close()
