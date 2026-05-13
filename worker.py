"""Drain ~/.claude/yt-queue/queue.tsv one URL at a time via scrape.py.

Run with no args. Designed to be invoked hourly by Windows Task Scheduler.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

QueueRow = tuple[str, str, int]  # (url, output_dir, attempts)


def read_queue(path: Path) -> list[QueueRow]:
    """Return rows from queue.tsv; empty list if file missing."""
    if not path.exists():
        return []
    rows: list[QueueRow] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        url = parts[0]
        output_dir = parts[1]
        attempts = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 0
        rows.append((url, output_dir, attempts))
    return rows


import re

_OK_RE = re.compile(r"^\[ok\]", re.MULTILINE)
_SKIP_RE = re.compile(r"^\[skip\]", re.MULTILINE)
_NOCAPS_RE = re.compile(r"^\[warn\]", re.MULTILINE)
_ERR_RE = re.compile(r"^\[err\][^\n]*", re.MULTILINE)
_429_RE = re.compile(r"HTTP\s*Error\s*429", re.IGNORECASE)

ScrapeStatus = tuple[str, str]  # (status, reason). status in {ok, skip, nocaps, rate_limited, error}


def classify_scrape_output(stdout: str) -> ScrapeStatus:
    """Map scrape.py stdout to a single status.

    Precedence: ok > skip > nocaps > rate_limited > error. The scrape.py
    invocation always targets a single URL, so at most one of ok/skip/nocaps
    will appear; if none, an [err] line carries the reason.
    """
    if _OK_RE.search(stdout):
        return "ok", ""
    if _SKIP_RE.search(stdout):
        return "skip", ""
    if _NOCAPS_RE.search(stdout):
        return "nocaps", ""
    err_match = _ERR_RE.search(stdout)
    err_line = err_match.group(0) if err_match else stdout.strip().splitlines()[-1] if stdout.strip() else ""
    if _429_RE.search(stdout):
        return "rate_limited", err_line
    return "error", err_line


import datetime as dt

LOCK_STALE_AFTER = dt.timedelta(minutes=30)


def acquire_lock(path: Path) -> bool:
    """Try to claim the lock. Returns True on success, False if another fresh worker holds it."""
    if path.exists():
        try:
            content = path.read_text(encoding="utf-8").strip()
            _, ts = content.split("\t", 1)
            held_at = dt.datetime.fromisoformat(ts)
            if dt.datetime.now(dt.timezone.utc) - held_at < LOCK_STALE_AFTER:
                return False
        except (ValueError, OSError):
            pass  # Corrupted lock: treat as stale.
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"{os.getpid()}\t{dt.datetime.now(dt.timezone.utc).isoformat()}",
        encoding="utf-8",
    )
    return True


def release_lock(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


from typing import Callable, Optional

MAX_ATTEMPTS = 5

FailedRow = tuple[str, str, str, str]  # (url, output_dir, reason, iso_timestamp)


def process_row(
    row: QueueRow,
    runner: Callable[[str, str], str],
) -> tuple[Optional[QueueRow], Optional[FailedRow]]:
    """Run scrape for one row, return (kept_row_or_None, failed_row_or_None).

    Caller decides whether to halt the loop based on whether the returned
    kept_row equals the input row (indicates rate_limited).
    """
    url, out_dir, attempts = row
    stdout = runner(url, out_dir)
    status, reason = classify_scrape_output(stdout)
    now = dt.datetime.now(dt.timezone.utc).isoformat()

    if status in ("ok", "skip"):
        return None, None
    if status == "nocaps":
        return None, (url, out_dir, "nocaps", now)
    if status == "rate_limited":
        return row, None  # unchanged, signals caller to abort batch
    # error
    new_attempts = attempts + 1
    if new_attempts >= MAX_ATTEMPTS:
        return None, (url, out_dir, f"max-attempts: {reason}", now)
    return (url, out_dir, new_attempts), None


def write_queue(path: Path, rows: Iterable[QueueRow]) -> None:
    """Atomically replace queue.tsv with the given rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    body = "".join(f"{url}\t{out}\t{attempts}\n" for url, out, attempts in rows)
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, path)
