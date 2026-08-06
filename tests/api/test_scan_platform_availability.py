"""Tests for the workspace-aware GET /v1/scans/platform-availability endpoint."""

from types import SimpleNamespace

from app.db.tables.custom_scrapers import CUSTOM_SCRAPERS_TABLE
from app.db.tables.user_keys import USER_API_KEYS_TABLE


def _mock_settings(rapidapi_key=None):
    return SimpleNamespace(rapidapi_key=rapidapi_key)


def _get_availability(client):
    resp = client.get("/v1/scans/platform-availability")
    assert resp.status_code == 200
    return resp.json()


def test_platform_availability_requires_auth(client):
    resp = client.get("/v1/scans/platform-availability")
    assert resp.status_code == 401


def test_twitter_unavailable_without_any_config(authed_client, monkeypatch):
    client, _ = authed_client
    monkeypatch.setattr("app.core.config.get_settings", lambda: _mock_settings(None))

    data = _get_availability(client)
    assert data["platforms"]["twitter"]["available"] is False
    assert data["platforms"]["twitter"]["reason"]
    assert data["rapidapi_configured"] is False
    assert data["platforms"]["reddit"]["available"] is True


def test_twitter_available_with_global_rapidapi_key(authed_client, monkeypatch):
    client, _ = authed_client
    monkeypatch.setattr("app.core.config.get_settings", lambda: _mock_settings("global-rapidapi-key"))

    data = _get_availability(client)
    assert data["platforms"]["twitter"]["available"] is True
    assert data["rapidapi_configured"] is True


def test_twitter_available_with_workspace_byok_key(authed_client, mock_supabase, monkeypatch):
    client, auth = authed_client
    monkeypatch.setattr("app.core.config.get_settings", lambda: _mock_settings(None))
    mock_supabase.table(USER_API_KEYS_TABLE).insert(
        {
            "workspace_id": auth["workspace"]["id"],
            "key_type": "rapidapi",
            "encrypted_key": "gAAAAA-encrypted",
        }
    ).execute()

    data = _get_availability(client)
    assert data["platforms"]["twitter"]["available"] is True
    assert data["rapidapi_configured"] is False


def test_twitter_available_with_workspace_custom_scraper(authed_client, mock_supabase, monkeypatch):
    client, auth = authed_client
    monkeypatch.setattr("app.core.config.get_settings", lambda: _mock_settings(None))
    mock_supabase.table(CUSTOM_SCRAPERS_TABLE).insert(
        {
            "workspace_id": auth["workspace"]["id"],
            "platform": "twitter",
            "name": "Custom Twitter Scraper",
            "api_host": "twitter154.p.rapidapi.com",
            "search_endpoint": "/tweets/search",
            "is_active": True,
        }
    ).execute()

    data = _get_availability(client)
    assert data["platforms"]["twitter"]["available"] is True


def test_twitter_ignores_inactive_custom_scraper(authed_client, mock_supabase, monkeypatch):
    client, auth = authed_client
    monkeypatch.setattr("app.core.config.get_settings", lambda: _mock_settings(None))
    mock_supabase.table(CUSTOM_SCRAPERS_TABLE).insert(
        {
            "workspace_id": auth["workspace"]["id"],
            "platform": "twitter",
            "name": "Disabled Scraper",
            "api_host": "twitter154.p.rapidapi.com",
            "search_endpoint": "/tweets/search",
            "is_active": False,
        }
    ).execute()

    data = _get_availability(client)
    assert data["platforms"]["twitter"]["available"] is False
