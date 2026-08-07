import asyncio
import logging
import time

from app.services.product.platform_scanner import _run_scan_bounded


async def _hung_scan(seconds: float) -> list[dict]:
    await asyncio.sleep(seconds)
    return [{"ok": True}]


def test_run_scan_bounded_returns_at_deadline_when_background_hangs(caplog):
    total_timeout = 0.3
    start = time.monotonic()
    with caplog.at_level(logging.WARNING, logger="app.services.product.platform_scanner"):
        result, timed_out, error = _run_scan_bounded(
            _hung_scan(60),
            platforms=["twitter"],
            total_timeout_seconds=total_timeout,
        )
    elapsed = time.monotonic() - start

    # Returns at approximately the documented deadline, NOT after the hung
    # background coroutine (which sleeps 60s) finishes.
    assert elapsed < total_timeout + 1.0
    assert timed_out is True
    assert result is None
    assert error is None

    # The abandoned background thread is called out in the logs, including the
    # platforms being scanned, so repeated occurrences are visible for triage.
    assert any(
        "timed out after" in r.getMessage()
        and "twitter" in r.getMessage()
        and "abandoning background thread" in r.getMessage()
        for r in caplog.records
    )


def test_run_scan_bounded_returns_result_on_normal_completion():
    result, timed_out, error = _run_scan_bounded(
        _hung_scan(0.05),
        platforms=["twitter"],
        total_timeout_seconds=5.0,
    )
    assert timed_out is False
    assert error is None
    assert result == [{"ok": True}]


def test_run_scan_bounded_reports_exception():
    async def _boom() -> list[dict]:
        raise RuntimeError("boom")

    result, timed_out, error = _run_scan_bounded(
        _boom(),
        platforms=["twitter"],
        total_timeout_seconds=5.0,
    )
    assert timed_out is False
    assert result is None
    assert error == "boom"
