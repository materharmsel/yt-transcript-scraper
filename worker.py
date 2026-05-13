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


def write_queue(path: Path, rows: Iterable[QueueRow]) -> None:
    """Atomically replace queue.tsv with the given rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    body = "".join(f"{url}\t{out}\t{attempts}\n" for url, out, attempts in rows)
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, path)
