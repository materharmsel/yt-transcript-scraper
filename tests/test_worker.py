"""Tests for worker.py queue + backoff + cooldown logic."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import worker


# ---------------- Queue I/O ----------------

def test_read_queue_returns_empty_when_missing(tmp_path: Path):
    assert worker.read_queue(tmp_path / "missing.tsv") == []


def test_read_queue_parses_4col_tsv(tmp_path: Path):
    queue = tmp_path / "queue.tsv"
    queue.write_text(
        "https://youtu.be/abc\td:/out\t0\t\n"
        "https://youtu.be/def\td:/out\t2\t2026-05-14T12:00:00+00:00\n",
        encoding="utf-8",
    )
    rows = worker.read_queue(queue)
    assert rows == [
        ("https://youtu.be/abc", "d:/out", 0, ""),
        ("https://youtu.be/def", "d:/out", 2, "2026-05-14T12:00:00+00:00"),
    ]


def test_read_queue_backward_compat_3col(tmp_path: Path):
    """Legacy queue.tsv files (3 cols) must still parse, with cooldown=''."""
    queue = tmp_path / "queue.tsv"
    queue.write_text(
        "https://youtu.be/abc\td:/out\t0\n"
        "https://youtu.be/def\td:/out\t2\n",
        encoding="utf-8",
    )
    rows = worker.read_queue(queue)
    assert rows == [
        ("https://youtu.be/abc", "d:/out", 0, ""),
        ("https://youtu.be/def", "d:/out", 2, ""),
    ]


def test_read_queue_skips_blank_lines(tmp_path: Path):
    queue = tmp_path / "queue.tsv"
    queue.write_text(
        "https://youtu.be/abc\td:/out\t0\t\n\n  \nhttps://youtu.be/def\td:/out\t1\t\n",
        encoding="utf-8",
    )
    assert len(worker.read_queue(queue)) == 2


def test_write_queue_roundtrip(tmp_path: Path):
    queue = tmp_path / "queue.tsv"
    rows = [
        ("https://youtu.be/abc", "d:/out", 0, ""),
        ("https://youtu.be/def", "d:/out", 3, "2026-05-14T12:00:00+00:00"),
    ]
    worker.write_queue(queue, rows)
    assert worker.read_queue(queue) == rows
    assert not (tmp_path / "queue.tsv.tmp").exists()


# ---------------- Classifier ----------------

def test_classify_ok():
    assert worker.classify_scrape_output(
        "[run] 1 video(s), output: d:/out, workers: 1\n"
        "[ok]   (1/1) abc123 -> 2026-05-13_chan_title__abc123.md\n"
        "[done] ok=1 skip=0 nocaps=0 error=0\n"
    ) == ("ok", "")


def test_classify_skip():
    assert worker.classify_scrape_output(
        "[skip] (1/1) abc123 already exists: ...\n"
        "[done] ok=0 skip=1 nocaps=0 error=0\n"
    ) == ("skip", "")


def test_classify_nocaps():
    assert worker.classify_scrape_output(
        "[warn] (1/1) abc (Title): no captions available\n"
        "[done] ok=0 skip=0 nocaps=1 error=0\n"
    ) == ("nocaps", "")


def test_classify_429():
    out = (
        "ERROR: Unable to download video subtitles for 'en': HTTP Error 429: Too Many Requests\n"
        "[err]  (1/1) https://youtu.be/abc: HTTP Error 429: Too Many Requests\n"
        "[done] ok=0 skip=0 nocaps=0 error=1\n"
    )
    status, reason = worker.classify_scrape_output(out)
    assert status == "rate_limited"
    assert "429" in reason


def test_classify_other_error():
    out = (
        "[err]  (1/1) https://youtu.be/abc: HTTP Error 403: Forbidden\n"
        "[done] ok=0 skip=0 nocaps=0 error=1\n"
    )
    status, reason = worker.classify_scrape_output(out)
    assert status == "error"
    assert "403" in reason


# ---------------- Lock ----------------

def test_acquire_lock_when_absent(tmp_path: Path):
    lock = tmp_path / "worker.lock"
    assert worker.acquire_lock(lock) is True
    assert lock.exists()


def test_acquire_lock_fails_when_fresh(tmp_path: Path):
    lock = tmp_path / "worker.lock"
    fresh = dt.datetime.now(dt.timezone.utc).isoformat()
    lock.write_text(f"99999\t{fresh}", encoding="utf-8")
    assert worker.acquire_lock(lock) is False


def test_acquire_lock_steals_stale(tmp_path: Path):
    lock = tmp_path / "worker.lock"
    stale = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2)).isoformat()
    lock.write_text(f"99999\t{stale}", encoding="utf-8")
    assert worker.acquire_lock(lock) is True


def test_release_lock_removes_file(tmp_path: Path):
    lock = tmp_path / "worker.lock"
    worker.acquire_lock(lock)
    worker.release_lock(lock)
    assert not lock.exists()


# ---------------- process_row ----------------

def test_process_row_ok_removes_row():
    def runner(url, out_dir):
        return "[ok]   (1/1) abc -> 2026-05-13_x.md\n[done] ok=1 skip=0 nocaps=0 error=0\n"
    keep, failed = worker.process_row(("https://youtu.be/abc", "d:/out", 0, ""), runner)
    assert keep is None
    assert failed is None


def test_process_row_nocaps_moves_to_failed():
    def runner(url, out_dir):
        return "[warn] (1/1) abc (T): no captions available\n[done] ok=0 skip=0 nocaps=1 error=0\n"
    keep, failed = worker.process_row(("https://youtu.be/abc", "d:/out", 0, ""), runner)
    assert keep is None
    assert failed is not None
    assert failed[2] == "nocaps"


def test_process_row_429_stamps_cooldown():
    now = dt.datetime(2026, 5, 14, 10, 0, tzinfo=dt.timezone.utc)
    def runner(url, out_dir):
        return "[err]  (1/1) https://youtu.be/abc: HTTP Error 429: Too Many Requests\n"
    keep, failed = worker.process_row(
        ("https://youtu.be/abc", "d:/out", 0, ""), runner, now=now
    )
    assert failed is None
    assert keep is not None
    url, out, attempts, cooldown = keep
    assert url == "https://youtu.be/abc"
    assert attempts == 0
    expected = (now + worker.URL_COOLDOWN).isoformat()
    assert cooldown == expected


def test_process_row_other_error_increments_attempts_clears_cooldown():
    def runner(url, out_dir):
        return "[err]  (1/1) https://youtu.be/abc: HTTP Error 403: Forbidden\n"
    keep, failed = worker.process_row(
        ("https://youtu.be/abc", "d:/out", 2, "2026-05-14T08:00:00+00:00"), runner
    )
    assert failed is None
    assert keep == ("https://youtu.be/abc", "d:/out", 3, "")


def test_process_row_max_attempts_moves_to_failed():
    def runner(url, out_dir):
        return "[err]  (1/1) https://youtu.be/abc: HTTP Error 403: Forbidden\n"
    keep, failed = worker.process_row(("https://youtu.be/abc", "d:/out", 4, ""), runner)
    assert keep is None
    assert failed is not None
    assert failed[2].startswith("max-attempts:")


# ---------------- Backoff state ----------------

def test_read_state_missing_returns_default(tmp_path: Path):
    state = worker.read_state(tmp_path / "missing.state")
    assert state == worker.WorkerState()


def test_read_state_corrupt_returns_default(tmp_path: Path):
    p = tmp_path / "worker.state"
    p.write_text("not json", encoding="utf-8")
    assert worker.read_state(p) == worker.WorkerState()


def test_state_roundtrip(tmp_path: Path):
    p = tmp_path / "worker.state"
    s = worker.WorkerState(
        consecutive_429_runs=3,
        next_run_not_before="2026-05-14T18:00:00+00:00",
        last_run_iso="2026-05-14T14:00:00+00:00",
    )
    worker.write_state(p, s)
    assert worker.read_state(p) == s


def test_should_skip_backoff_in_window():
    now = dt.datetime(2026, 5, 14, 10, 0, tzinfo=dt.timezone.utc)
    state = worker.WorkerState(
        consecutive_429_runs=1,
        next_run_not_before=(now + dt.timedelta(hours=1)).isoformat(),
        last_run_iso=now.isoformat(),
    )
    skip, reason = worker.should_skip_for_backoff(state, now)
    assert skip is True
    assert "backoff-skip" in reason


def test_should_skip_backoff_outside_window():
    now = dt.datetime(2026, 5, 14, 10, 0, tzinfo=dt.timezone.utc)
    state = worker.WorkerState(
        consecutive_429_runs=1,
        next_run_not_before=(now - dt.timedelta(minutes=5)).isoformat(),
        last_run_iso=(now - dt.timedelta(minutes=30)).isoformat(),
    )
    skip, _ = worker.should_skip_for_backoff(state, now)
    assert skip is False


def test_offline_gap_reset_overrides_backoff():
    """If last_run was >6h ago, backoff is ignored even if next_run_not_before is in the future."""
    now = dt.datetime(2026, 5, 14, 10, 0, tzinfo=dt.timezone.utc)
    state = worker.WorkerState(
        consecutive_429_runs=3,
        next_run_not_before=(now + dt.timedelta(hours=2)).isoformat(),
        last_run_iso=(now - dt.timedelta(hours=8)).isoformat(),
    )
    skip, reason = worker.should_skip_for_backoff(state, now)
    assert skip is False
    assert "offline-gap-reset" in reason


def test_should_skip_empty_state():
    now = dt.datetime(2026, 5, 14, 10, 0, tzinfo=dt.timezone.utc)
    skip, _ = worker.should_skip_for_backoff(worker.WorkerState(), now)
    assert skip is False


def test_apply_backoff_increments_on_429():
    now = dt.datetime(2026, 5, 14, 10, 0, tzinfo=dt.timezone.utc)
    s = worker.WorkerState(consecutive_429_runs=1)
    new = worker.apply_backoff_after_run(s, had_429=True, had_success=False, now=now)
    assert new.consecutive_429_runs == 2
    # 2 ** 2 = 4h, well under 6h cap
    expected = (now + dt.timedelta(hours=4)).isoformat()
    assert new.next_run_not_before == expected


def test_apply_backoff_caps_at_max():
    now = dt.datetime(2026, 5, 14, 10, 0, tzinfo=dt.timezone.utc)
    s = worker.WorkerState(consecutive_429_runs=10)
    new = worker.apply_backoff_after_run(s, had_429=True, had_success=False, now=now)
    expected = (now + worker.MAX_BACKOFF).isoformat()
    assert new.next_run_not_before == expected


def test_apply_backoff_resets_on_success():
    now = dt.datetime(2026, 5, 14, 10, 0, tzinfo=dt.timezone.utc)
    s = worker.WorkerState(
        consecutive_429_runs=4,
        next_run_not_before=(now + dt.timedelta(hours=6)).isoformat(),
    )
    new = worker.apply_backoff_after_run(s, had_429=False, had_success=True, now=now)
    assert new.consecutive_429_runs == 0
    assert new.next_run_not_before == now.isoformat()


def test_apply_backoff_neutral_keeps_counter():
    """No 429, no success (empty queue, all cooldown-skips): state unchanged save last_run_iso."""
    now = dt.datetime(2026, 5, 14, 10, 0, tzinfo=dt.timezone.utc)
    s = worker.WorkerState(
        consecutive_429_runs=2,
        next_run_not_before="2026-05-14T12:00:00+00:00",
    )
    new = worker.apply_backoff_after_run(s, had_429=False, had_success=False, now=now)
    assert new.consecutive_429_runs == 2
    assert new.next_run_not_before == "2026-05-14T12:00:00+00:00"
    assert new.last_run_iso == now.isoformat()
