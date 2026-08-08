"""Tests for the workspace-aware GET /v1/scans/platform-availability endpoint."""

from types import SimpleNamespace

from app.db.tables.custom_scrapers import CUSTOM_SCRAPERS_TABLE
from app.db.tables.discovery import create_discovery_keyword, create_monitored_subreddit
from app.db.tables.projects import create_project
from app.db.tables.user_keys import USER_API_KEYS_TABLE


def _mock_settings(rapidapi_key=None):
    return SimpleNamespace(rapidapi_key=rapidapi_key)


def _seed_project(
    mock_supabase,
    workspace_id: int,
    *,
    with_subreddit: bool = False,
    subreddit_active: bool = True,
    with_keyword: bool = True,
    keyword_active: bool = True,
) -> dict:
    project = create_project(
        mock_supabase,
        {
            "workspace_id": workspace_id,
            "name": "Availability Project",
            "slug": "availability-project",
            "description": "",
            "is_active": True,
        },
    )
    if with_keyword:
        create_discovery_keyword(
            mock_supabase,
            {
                "project_id": project["id"],
                "keyword": "saas growth",
                "priority_score": 80,
                "is_active": keyword_active,
            },
        )
    if with_subreddit:
        create_monitored_subreddit(
            mock_supabase,
            {
                "project_id": project["id"],
                "name": "saas",
                "fit_score": 88,
                "subscribers": 120000,
                "description": "SaaS growth conversations",
                "is_active": subreddit_active,
            },
        )
    return project


def _get_availability(client):
    resp = client.get("/v1/scans/platform-availability")
    assert resp.status_code == 200
    return resp.json()


def test_platform_availability_requires_auth(client):
    resp = client.get("/v1/scans/platform-availability")
    assert resp.status_code == 401


def test_twitter_unavailable_without_any_config(authed_client, mock_supabase, monkeypatch):
    client, auth = authed_client
    # Give the workspace a project with a monitored subreddit so Reddit is
    # considered available — this test is about Twitter config, not Reddit.
    _seed_project(mock_supabase, auth["workspace"]["id"], with_subreddit=True)
    monkeypatch.setattr("app.core.config.get_settings", lambda: _mock_settings(None))

    data = _get_availability(client)
    assert data["platforms"]["twitter"]["available"] is False
    assert data["platforms"]["twitter"]["reason"]
    assert data["rapidapi_configured"] is False
    assert data["platforms"]["reddit"]["available"] is True


def test_reddit_unavailable_when_project_has_no_monitored_subreddits(authed_client, mock_supabase, monkeypatch):
    client, auth = authed_client
    _seed_project(mock_supabase, auth["workspace"]["id"], with_subreddit=False)
    monkeypatch.setattr("app.core.config.get_settings", lambda: _mock_settings(None))

    data = _get_availability(client)
    assert data["platforms"]["reddit"]["available"] is False
    assert data["platforms"]["reddit"]["reason"]


def test_reddit_available_with_active_monitored_subreddit(authed_client, mock_supabase, monkeypatch):
    client, auth = authed_client
    _seed_project(mock_supabase, auth["workspace"]["id"], with_subreddit=True)
    monkeypatch.setattr("app.core.config.get_settings", lambda: _mock_settings(None))

    data = _get_availability(client)
    assert data["platforms"]["reddit"]["available"] is True
    assert data["platforms"]["reddit"]["reason"] is None


def test_reddit_unavailable_when_monitored_subreddit_is_inactive(authed_client, mock_supabase, monkeypatch):
    client, auth = authed_client
    _seed_project(mock_supabase, auth["workspace"]["id"], with_subreddit=True, subreddit_active=False)
    monkeypatch.setattr("app.core.config.get_settings", lambda: _mock_settings(None))

    data = _get_availability(client)
    assert data["platforms"]["reddit"]["available"] is False
    assert data["platforms"]["reddit"]["reason"]


def test_reddit_unavailable_when_project_has_no_discovery_keywords(authed_client, mock_supabase, monkeypatch):
    client, auth = authed_client
    # Subreddits monitored, but no discovery keywords — create_scan() rejects
    # with 400, so the availability check must report Reddit as unavailable.
    _seed_project(mock_supabase, auth["workspace"]["id"], with_subreddit=True, with_keyword=False)
    monkeypatch.setattr("app.core.config.get_settings", lambda: _mock_settings(None))

    data = _get_availability(client)
    assert data["platforms"]["reddit"]["available"] is False
    assert "keyword" in data["platforms"]["reddit"]["reason"].lower()


def test_reddit_unavailable_when_all_discovery_keywords_inactive(authed_client, mock_supabase, monkeypatch):
    client, auth = authed_client
    _seed_project(mock_supabase, auth["workspace"]["id"], with_subreddit=True, keyword_active=False)
    monkeypatch.setattr("app.core.config.get_settings", lambda: _mock_settings(None))

    data = _get_availability(client)
    assert data["platforms"]["reddit"]["available"] is False
    assert "keyword" in data["platforms"]["reddit"]["reason"].lower()


def test_reddit_availability_respects_requested_project(authed_client, mock_supabase, monkeypatch):
    client, auth = authed_client
    monkeypatch.setattr("app.core.config.get_settings", lambda: _mock_settings(None))
    project_with = _seed_project(mock_supabase, auth["workspace"]["id"], with_subreddit=True)
    project_without = _seed_project(mock_supabase, auth["workspace"]["id"], with_subreddit=False)

    resp = client.get(f"/v1/scans/platform-availability?project_id={project_without['id']}")
    assert resp.status_code == 200
    assert resp.json()["platforms"]["reddit"]["available"] is False
    assert resp.json()["platforms"]["reddit"]["reason"]

    resp = client.get(f"/v1/scans/platform-availability?project_id={project_with['id']}")
    assert resp.status_code == 200
    assert resp.json()["platforms"]["reddit"]["available"] is True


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
