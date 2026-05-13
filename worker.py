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


def write_queue(path: Path, rows: Iterable[QueueRow]) -> None:
    """Atomically replace queue.tsv with the given rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    body = "".join(f"{url}\t{out}\t{attempts}\n" for url, out, attempts in rows)
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, path)
