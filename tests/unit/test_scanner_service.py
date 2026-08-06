from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.services.product.reddit import RedditPost
from app.services.product.scanner import revalidate_opportunity, run_scan


def test_run_scan_preserves_original_insert_error_when_opportunity_write_fails(mock_supabase):
    reddit = MagicMock()
    reddit.subreddit_rules.return_value = []
    reddit.search_posts.return_value = [
        RedditPost(
            post_id="abc123",
            subreddit="saas",
            title="How do buyers evaluate verified listings?",
            author="buyer42",
            permalink="https://reddit.com/r/saas/comments/abc123/test",
            body="Trying to avoid fake listings and compare trustworthy options.",
            created_at=datetime.now(UTC),
            num_comments=6,
            score=18,
        )
    ]
    payload = SimpleNamespace(search_window_hours=72, min_score=0, max_posts_per_subreddit=10)
    scored_post = SimpleNamespace(eligible=True, total=95, reasons=["keyword match"], keyword_hits=["buyers"], rule_risk=[])

    with (
        patch("app.services.product.scanner.RedditDiscoveryService", return_value=reddit),
        patch("app.services.product.scanner.get_brand_profile_by_project", return_value={"brand_name": "Example"}),
        patch(
            "app.db.tables.discovery.list_discovery_keywords_for_project",
            return_value=[{"keyword": "buyers", "is_active": True, "priority_score": 90}],
        ),
        patch(
            "app.db.tables.discovery.list_monitored_subreddits_for_project",
            return_value=[{"name": "saas", "is_active": True, "fit_score": 88}],
        ),
        patch("app.services.product.scanner.get_project_search_keywords", return_value=["buyers"]),
        patch("app.services.product.scanner.score_post", return_value=scored_post),
        patch("app.db.tables.discovery.batch_get_opportunities_by_reddit_posts", return_value={}),
        patch("app.services.product.scanner.create_opportunity", side_effect=RuntimeError("insert failed")),
        pytest.raises(RuntimeError, match="insert failed"),
    ):
        run_scan(mock_supabase, {"id": 1}, payload)

    scan_runs = mock_supabase.table("scan_runs").select("*").execute().data

    assert len(scan_runs) == 1
    assert scan_runs[0]["status"] == "error"
    assert "insert failed" in scan_runs[0]["error_message"]


def test_run_scan_marks_discovery_backend_failures_as_fatal(mock_supabase):
    reddit = MagicMock()
    reddit.subreddit_rules.return_value = []
    reddit.search_posts.side_effect = RuntimeError("external search backend unavailable")
    payload = SimpleNamespace(search_window_hours=72, min_score=0, max_posts_per_subreddit=10)

    with (
        patch("app.services.product.scanner.RedditDiscoveryService", return_value=reddit),
        patch("app.services.product.scanner.get_brand_profile_by_project", return_value={"brand_name": "Example"}),
        patch(
            "app.db.tables.discovery.list_discovery_keywords_for_project",
            return_value=[{"keyword": "buyers", "is_active": True, "priority_score": 90}],
        ),
        patch(
            "app.db.tables.discovery.list_monitored_subreddits_for_project",
            return_value=[
                {"name": "saas", "is_active": True, "fit_score": 88},
                {"name": "startups", "is_active": True, "fit_score": 82},
            ],
        ),
        patch("app.services.product.scanner.get_project_search_keywords", return_value=["buyers"]),
    ):
        result = run_scan(mock_supabase, {"id": 1}, payload)

    scan_runs = mock_supabase.table("scan_runs").select("*").execute().data

    assert result["fatal_error"] is True
    assert "All subreddit discovery requests failed" in result["error_message"]
    assert len(scan_runs) == 1
    assert scan_runs[0]["status"] == "completed"
    assert scan_runs[0]["posts_scanned"] == 0
    assert reddit.search_posts.call_count == 2


def test_run_scan_engine_path_persists_v2_fields(mock_supabase):
    reddit = MagicMock()
    reddit.subreddit_rules.return_value = ["No self-promotion or advertising"]
    reddit.search_posts.return_value = [
        RedditPost(
            post_id="xyz789",
            subreddit="saas",
            title="Looking for recommendations to find verified property listings",
            author="buyer42",
            permalink="https://reddit.com/r/saas/comments/xyz789/test",
            body="Can anyone recommend a tool for verified real estate listings? Trying to avoid fake listings.",
            created_at=datetime.now(UTC),
            num_comments=6,
            score=18,
        )
    ]
    payload = SimpleNamespace(search_window_hours=72, min_score=0, max_posts_per_subreddit=10)

    with (
        patch("app.services.product.scanner.RedditDiscoveryService", return_value=reddit),
        patch(
            "app.services.product.scanner.get_brand_profile_by_project",
            return_value={
                "brand_name": "ListingVerify",
                "summary": "Verified real estate listings platform",
                "product_summary": "Find and verify property listings",
                "business_domain": "real estate",
                "target_audience": "home buyers",
            },
        ),
        patch(
            "app.db.tables.discovery.list_discovery_keywords_for_project",
            return_value=[{"keyword": "verified listings", "is_active": True, "priority_score": 90}],
        ),
        patch(
            "app.db.tables.discovery.list_monitored_subreddits_for_project",
            return_value=[{"name": "saas", "is_active": True, "fit_score": 88, "rules_summary": "Be nice"}],
        ),
        patch("app.services.product.scanner.get_project_search_keywords", return_value=["verified listings"]),
        patch("app.db.tables.discovery.batch_get_opportunities_by_reddit_posts", return_value={}),
        patch("app.services.product.scanner.refine_stages_with_llm", return_value={}),
    ):
        result = run_scan(mock_supabase, {"id": 1}, payload)

    assert result["status"] == "completed"
    opportunities = mock_supabase.table("opportunities").select("*").execute().data
    assert len(opportunities) == 1
    opp = opportunities[0]
    # Fields the unified engine must persist — legacy scoring covers most
    assert opp["intent"]
    assert opp["buying_stage"]
    assert isinstance(opp["scoring_breakdown"], dict)
    assert opp.get("semantic_similarity") is not None
    assert isinstance(opp["risk_flags"], list)
    # Explicit rule penalties from the legacy engine survived the port
    assert any("promotional" in r or "rules" in r for r in opp["rule_risk"])


# ── Draft-time re-validation ──────────────────────────────────────────


def _fake_relevance_result(*, relevance_score: int, should_keep: bool = True):
    return SimpleNamespace(should_keep=should_keep, relevance_score=relevance_score)


def _revalidate_opportunity(mock_supabase, mock_engine, project, opportunity):
    """Call revalidate_opportunity with all DB/engine dependencies stubbed."""
    with (
        patch(
            "app.services.product.scanner.get_brand_profile_by_project",
            return_value={"brand_name": "ListingVerify", "business_domain": "real estate"},
        ),
        patch("app.services.product.scanner.get_project_search_keywords", return_value=["verified listings"]),
        patch(
            "app.db.tables.discovery.list_monitored_subreddits_for_project",
            return_value=[{"name": "saas", "fit_score": 88}],
        ),
        patch("app.services.product.scanner._safe_feedback_records", return_value=None),
        patch("app.services.product.scanner.RelevanceEngine", return_value=mock_engine),
    ):
        return revalidate_opportunity(mock_supabase, project, opportunity)


def test_revalidate_keeps_opportunity_accepted_by_loose_pipeline(mock_supabase):
    """Regression: an opportunity accepted by a loose creation pipeline (e.g.
    master_pipeline ~15, or ~10 via keyword_rescue) must not be rejected at
    draft time when it still re-scores near its stored score. Revalidation
    anchors on the stored creation score (minus _REVALIDATION_TOLERANCE) rather
    than enforcing a single hard acceptance bar."""
    project = {"id": 1, "workspace_id": 1}
    opportunity = {
        "id": 11,
        "project_id": 1,
        "platform": "reddit",
        "subreddit_name": "saas",
        "reddit_post_id": "abc",
        "title": "Looking for recommendation on verified property listings",
        "author": "buyer42",
        "permalink": "https://reddit.com/r/saas/comments/abc/t",
        "body": "Can anyone recommend a tool for verified real estate listings? Trying to avoid fake listings.",
        "body_excerpt": "Can anyone recommend a tool for verified real estate listings?",
        "comments_count": 6,
        "score": 20,
    }
    mock_engine = MagicMock()
    mock_engine.score.return_value = _fake_relevance_result(relevance_score=22)

    valid, score, ignore_reason = _revalidate_opportunity(mock_supabase, mock_engine, project, opportunity)

    assert valid is True
    assert score == 22
    assert ignore_reason is None


def test_revalidate_borderline_drop_keeps_opportunity_visible(mock_supabase):
    """A modest re-score drop below the stored-score reference must return
    invalid WITHOUT an ignore_reason, so the draft endpoint raises the 422
    but does NOT flip the opportunity to 'ignored'."""
    project = {"id": 1, "workspace_id": 1}
    opportunity = {
        "id": 12,
        "project_id": 1,
        "platform": "reddit",
        "subreddit_name": "saas",
        "reddit_post_id": "abc",
        "title": "Verified property listings?",
        "author": "buyer42",
        "permalink": "https://reddit.com/r/saas/comments/abc/t",
        "body": "Trying to avoid fake listings.",
        "body_excerpt": "Trying to avoid fake listings.",
        "comments_count": 6,
        "score": 55,
    }
    mock_engine = MagicMock()
    # Reference for stored 55 = max(10, 55-10) = 45 → 42 is a borderline miss.
    mock_engine.score.return_value = _fake_relevance_result(relevance_score=42)

    valid, score, ignore_reason = _revalidate_opportunity(mock_supabase, mock_engine, project, opportunity)

    assert valid is False
    assert score == 42
    assert ignore_reason is None


def test_revalidate_drastic_drop_flags_auto_ignore(mock_supabase):
    """A catastrophic re-score drop (post edited/deleted) must set an
    ignore_reason so the draft endpoint can auto-ignore it."""
    project = {"id": 1, "workspace_id": 1}
    opportunity = {
        "id": 13,
        "project_id": 1,
        "platform": "reddit",
        "subreddit_name": "saas",
        "reddit_post_id": "abc",
        "title": "Verified property listings?",
        "author": "buyer42",
        "permalink": "https://reddit.com/r/saas/comments/abc/t",
        "body": "Trying to avoid fake listings.",
        "body_excerpt": "Trying to avoid fake listings.",
        "comments_count": 6,
        "score": 60,
    }
    mock_engine = MagicMock()
    mock_engine.score.return_value = _fake_relevance_result(relevance_score=4)

    valid, score, ignore_reason = _revalidate_opportunity(mock_supabase, mock_engine, project, opportunity)

    assert valid is False
    assert score == 4
    assert ignore_reason is not None


def test_revalidate_engine_hard_reject_stays_visible(mock_supabase):
    """A score above the floor but flagged by an engine hard reject (e.g. no
    topical signal) must stay visible — no auto-ignore."""
    project = {"id": 1, "workspace_id": 1}
    opportunity = {
        "id": 14,
        "project_id": 1,
        "platform": "reddit",
        "subreddit_name": "saas",
        "reddit_post_id": "abc",
        "title": "Verified property listings?",
        "author": "buyer42",
        "permalink": "https://reddit.com/r/saas/comments/abc/t",
        "body": "Trying to avoid fake listings.",
        "body_excerpt": "Trying to avoid fake listings.",
        "comments_count": 6,
        "score": 50,
    }
    mock_engine = MagicMock()
    mock_engine.score.return_value = _fake_relevance_result(relevance_score=48, should_keep=False)

    valid, score, ignore_reason = _revalidate_opportunity(mock_supabase, mock_engine, project, opportunity)

    assert valid is False
    assert score == 48
    assert ignore_reason is None


def test_revalidate_uses_full_body_and_scan_keyword_set(mock_supabase):
    """Re-validation must score the full stored body and the same expanded
    keyword set the scan used, so the fresh score tracks the creation-time
    score instead of drifting on a truncated excerpt / narrower keyword list."""
    project = {"id": 1, "workspace_id": 1}
    full_body = "Can anyone recommend a tool for verified real estate listings? Trying to avoid fake listings."
    opportunity = {
        "id": 15,
        "project_id": 1,
        "platform": "reddit",
        "subreddit_name": "saas",
        "reddit_post_id": "abc",
        "title": "Looking for a tool",
        "author": "buyer42",
        "permalink": "https://reddit.com/r/saas/comments/abc/t",
        "body": full_body,
        "body_excerpt": full_body[:40],
        "comments_count": 6,
        "score": 30,
    }
    mock_engine = MagicMock()
    mock_engine.score.return_value = _fake_relevance_result(relevance_score=30)

    with (
        patch(
            "app.services.product.scanner.get_brand_profile_by_project",
            return_value={"brand_name": "ListingVerify", "business_domain": "real estate"},
        ),
        patch("app.services.product.scanner.get_project_search_keywords", return_value=["verified listings"]),
        patch(
            "app.db.tables.discovery.list_monitored_subreddits_for_project",
            return_value=[{"name": "saas", "fit_score": 88}],
        ),
        patch("app.services.product.scanner._safe_feedback_records", return_value=None),
        patch("app.services.product.scanner.RelevanceEngine", return_value=mock_engine),
        patch("app.services.product.scanner.RedditPost") as mock_post_class,
    ):
        valid, score, ignore_reason = revalidate_opportunity(mock_supabase, project, opportunity)

    assert valid is True
    assert score == 30
    assert ignore_reason is None
    # Full stored body, not the truncated excerpt, feeds the re-score.
    assert mock_post_class.call_args.kwargs["body"] == full_body
    # Keyword dicts passed to the engine come from get_project_search_keywords.
    assert mock_engine.score.call_args[0][2] == [{"keyword": "verified listings", "type": "core"}]
