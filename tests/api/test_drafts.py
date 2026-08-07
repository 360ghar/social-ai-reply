"""Tests for the reply draft endpoints' LLM-config error handling."""

from app.core.exceptions import LLMConfigError
from app.db.tables.discovery import create_opportunity
from app.db.tables.projects import create_project


def _seed_project_and_opportunity(mock_supabase, workspace_id: int) -> tuple[dict, dict]:
    project = create_project(
        mock_supabase,
        {
            "workspace_id": workspace_id,
            "name": "Draft Project",
            "slug": "draft-project",
            "description": "",
            "is_active": True,
        },
    )
    opportunity = create_opportunity(
        mock_supabase,
        {
            "project_id": project["id"],
            "platform": "twitter",
            "author": "someuser",
            "title": "Looking for a better social listening tool",
            "permalink": "https://x.com/someuser/status/123",
            "score": 80,
            "status": "drafting",
        },
    )
    return project, opportunity


def test_reply_draft_returns_503_when_llm_not_configured(authed_client, mock_supabase, monkeypatch):
    client, auth = authed_client
    _project, opportunity = _seed_project_and_opportunity(mock_supabase, auth["workspace"]["id"])

    def _unconfigured_llm_client(*args, **kwargs):
        raise LLMConfigError(
            "No LLM provider available - cannot make LLM calls. "
            "Configure GEMINI_API_KEY for LLM_PROVIDER=gemini in the backend .env.local "
            "or switch LLM_PROVIDER to a provider whose API key is set."
        )

    monkeypatch.setattr("app.services.product.copilot.reply.LLMClient", _unconfigured_llm_client)

    resp = client.post("/v1/drafts/replies", json={"opportunity_id": opportunity["id"]})
    assert resp.status_code == 503
    detail = resp.json()["detail"]
    assert "LLM" in detail
    assert "provider" in detail.lower()
