from pathlib import Path
import worker


def test_read_queue_parses_tsv_rows(tmp_path: Path):
    queue = tmp_path / "queue.tsv"
    queue.write_text(
        "https://youtu.be/abc\td:/out\t0\n"
        "https://youtu.be/def\td:/out\t2\n",
        encoding="utf-8",
    )
    rows = worker.read_queue(queue)
    assert rows == [
        ("https://youtu.be/abc", "d:/out", 0),
        ("https://youtu.be/def", "d:/out", 2),
    ]


def test_read_queue_returns_empty_when_missing(tmp_path: Path):
    assert worker.read_queue(tmp_path / "missing.tsv") == []


def test_read_queue_skips_blank_lines(tmp_path: Path):
    queue = tmp_path / "queue.tsv"
    queue.write_text(
        "https://youtu.be/abc\td:/out\t0\n\n  \nhttps://youtu.be/def\td:/out\t1\n",
        encoding="utf-8",
    )
    assert len(worker.read_queue(queue)) == 2


def test_write_queue_roundtrip(tmp_path: Path):
    queue = tmp_path / "queue.tsv"
    rows = [
        ("https://youtu.be/abc", "d:/out", 0),
        ("https://youtu.be/def", "d:/out", 3),
    ]
    worker.write_queue(queue, rows)
    assert worker.read_queue(queue) == rows


def test_write_queue_is_atomic(tmp_path: Path):
    queue = tmp_path / "queue.tsv"
    worker.write_queue(queue, [("u", "d", 0)])
    assert not (tmp_path / "queue.tsv.tmp").exists()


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
        "[err]  (1/1) https://youtu.be/abc: ERROR: Unable to download video subtitles for 'en': HTTP Error 429: Too Many Requests\n"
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


import datetime as dt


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


def test_process_row_ok_removes_row():
    def runner(url, out_dir):
        return "[ok]   (1/1) abc -> 2026-05-13_x.md\n[done] ok=1 skip=0 nocaps=0 error=0\n"
    keep, failed = worker.process_row(("https://youtu.be/abc", "d:/out", 0), runner)
    assert keep is None
    assert failed is None


def test_process_row_nocaps_moves_to_failed():
    def runner(url, out_dir):
        return "[warn] (1/1) abc (T): no captions available\n[done] ok=0 skip=0 nocaps=1 error=0\n"
    keep, failed = worker.process_row(("https://youtu.be/abc", "d:/out", 0), runner)
    assert keep is None
    assert failed is not None
    assert failed[2] == "nocaps"


def test_process_row_429_keeps_row_unchanged():
    def runner(url, out_dir):
        return "[err]  (1/1) https://youtu.be/abc: HTTP Error 429: Too Many Requests\n"
    keep, failed = worker.process_row(("https://youtu.be/abc", "d:/out", 0), runner)
    assert keep == ("https://youtu.be/abc", "d:/out", 0)
    assert failed is None


def test_process_row_other_error_increments_attempts():
    def runner(url, out_dir):
        return "[err]  (1/1) https://youtu.be/abc: HTTP Error 403: Forbidden\n"
    keep, failed = worker.process_row(("https://youtu.be/abc", "d:/out", 2), runner)
    assert keep == ("https://youtu.be/abc", "d:/out", 3)
    assert failed is None


def test_process_row_max_attempts_moves_to_failed():
    def runner(url, out_dir):
        return "[err]  (1/1) https://youtu.be/abc: HTTP Error 403: Forbidden\n"
    keep, failed = worker.process_row(("https://youtu.be/abc", "d:/out", 4), runner)
    assert keep is None
    assert failed is not None
    assert failed[2].startswith("max-attempts:")
