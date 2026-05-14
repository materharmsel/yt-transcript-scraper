"""Drain ~/.claude/yt-queue/queue.tsv one URL at a time via scrape.py.

Run with no args. Designed to be invoked hourly by Windows Task Scheduler.

Resilience strategy:
- Per-URL cooldown (4h) on HTTP 429, so the same URL is not retried in every
  hourly tick while YouTube has the session fingerprinted.
- Global exponential backoff (cap 6h) on consecutive runs that fail with 429.
- Offline-gap reset: after >6h since the last run (laptop sleep/off), the
  global backoff is dropped so the very first wake-up run gets to try.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Callable, Iterable, Optional


# 4-col TSV: url, output_dir, attempts, cooldown_until_iso ("" = no cooldown)
QueueRow = tuple[str, str, int, str]
FailedRow = tuple[str, str, str, str]  # url, output_dir, reason, iso_timestamp


# ---------------- Queue I/O ----------------

def read_queue(path: Path) -> list[QueueRow]:
    """Return rows from queue.tsv; empty list if file missing.

    Tolerates legacy 3-column rows (no cooldown field) for backward compat.
    """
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
        cooldown = parts[3] if len(parts) >= 4 else ""
        rows.append((url, output_dir, attempts, cooldown))
    return rows


def write_queue(path: Path, rows: Iterable[QueueRow]) -> None:
    """Atomically replace queue.tsv with the given rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    body = "".join(
        f"{url}\t{out}\t{attempts}\t{cooldown}\n"
        for url, out, attempts, cooldown in rows
    )
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, path)


# ---------------- Output classifier ----------------

_OK_RE = re.compile(r"^\[ok\]", re.MULTILINE)
_SKIP_RE = re.compile(r"^\[skip\]", re.MULTILINE)
_NOCAPS_RE = re.compile(r"^\[warn\]", re.MULTILINE)
_ERR_RE = re.compile(r"^\[err\][^\n]*", re.MULTILINE)
_429_RE = re.compile(r"HTTP\s*Error\s*429", re.IGNORECASE)

ScrapeStatus = tuple[str, str]  # (status, reason). status in {ok, skip, nocaps, rate_limited, error}


def classify_scrape_output(stdout: str) -> ScrapeStatus:
    """Map scrape.py stdout to a single status.

    Precedence: ok > skip > nocaps > rate_limited > error.
    """
    if _OK_RE.search(stdout):
        return "ok", ""
    if _SKIP_RE.search(stdout):
        return "skip", ""
    if _NOCAPS_RE.search(stdout):
        return "nocaps", ""
    err_match = _ERR_RE.search(stdout)
    if err_match:
        err_line = err_match.group(0)
    elif stdout.strip():
        err_line = stdout.strip().splitlines()[-1]
    else:
        err_line = ""
    if _429_RE.search(stdout):
        return "rate_limited", err_line
    return "error", err_line


# ---------------- Lock ----------------

LOCK_STALE_AFTER = dt.timedelta(minutes=30)


def acquire_lock(path: Path) -> bool:
    """Try to claim the lock. Returns True on success."""
    if path.exists():
        try:
            content = path.read_text(encoding="utf-8").strip()
            _, ts = content.split("\t", 1)
            held_at = dt.datetime.fromisoformat(ts)
            if dt.datetime.now(dt.timezone.utc) - held_at < LOCK_STALE_AFTER:
                return False
        except (ValueError, OSError):
            pass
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


# ---------------- Backoff state ----------------

OFFLINE_GAP_RESET = dt.timedelta(hours=6)
MAX_BACKOFF = dt.timedelta(hours=6)
URL_COOLDOWN = dt.timedelta(hours=4)


@dataclass
class WorkerState:
    consecutive_429_runs: int = 0
    next_run_not_before: str = ""
    last_run_iso: str = ""


def read_state(path: Path) -> WorkerState:
    if not path.exists():
        return WorkerState()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return WorkerState(
            consecutive_429_runs=int(data.get("consecutive_429_runs", 0)),
            next_run_not_before=str(data.get("next_run_not_before", "")),
            last_run_iso=str(data.get("last_run_iso", "")),
        )
    except (json.JSONDecodeError, ValueError, OSError):
        return WorkerState()


def write_state(path: Path, state: WorkerState) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(asdict(state), indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _parse_iso(s: str) -> Optional[dt.datetime]:
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(s)
    except ValueError:
        return None


def should_skip_for_backoff(
    state: WorkerState, now: dt.datetime
) -> tuple[bool, str]:
    """Return (skip, reason). Offline-gap reset takes precedence over backoff window."""
    last_run = _parse_iso(state.last_run_iso)
    if last_run is not None and now - last_run > OFFLINE_GAP_RESET:
        return False, f"offline-gap-reset: last run {state.last_run_iso}"
    not_before = _parse_iso(state.next_run_not_before)
    if not_before is not None and now < not_before:
        return True, f"backoff-skip: until {state.next_run_not_before}"
    return False, ""


def apply_backoff_after_run(
    state: WorkerState, had_429: bool, had_success: bool, now: dt.datetime
) -> WorkerState:
    """Update backoff counters based on this run's outcome."""
    if had_success:
        return WorkerState(
            consecutive_429_runs=0,
            next_run_not_before=now.isoformat(),
            last_run_iso=now.isoformat(),
        )
    if had_429:
        n = state.consecutive_429_runs + 1
        delay = min(dt.timedelta(hours=2 ** n), MAX_BACKOFF)
        return WorkerState(
            consecutive_429_runs=n,
            next_run_not_before=(now + delay).isoformat(),
            last_run_iso=now.isoformat(),
        )
    return WorkerState(
        consecutive_429_runs=state.consecutive_429_runs,
        next_run_not_before=state.next_run_not_before or now.isoformat(),
        last_run_iso=now.isoformat(),
    )


# ---------------- Per-row processing ----------------

MAX_ATTEMPTS = 5


def process_row(
    row: QueueRow,
    runner: Callable[[str, str], str],
    now: Optional[dt.datetime] = None,
) -> tuple[Optional[QueueRow], Optional[FailedRow]]:
    """Run scrape for one row, return (kept_row_or_None, failed_row_or_None).

    On rate_limited: returned kept_row carries a cooldown timestamp 4h ahead,
    which is how the caller distinguishes 429 from other retry-later cases.
    """
    if now is None:
        now = dt.datetime.now(dt.timezone.utc)
    url, out_dir, attempts, _ = row
    stdout = runner(url, out_dir)
    status, reason = classify_scrape_output(stdout)
    now_iso = now.isoformat()

    if status in ("ok", "skip"):
        return None, None
    if status == "nocaps":
        return None, (url, out_dir, "nocaps", now_iso)
    if status == "rate_limited":
        cooldown_iso = (now + URL_COOLDOWN).isoformat()
        return (url, out_dir, attempts, cooldown_iso), None
    new_attempts = attempts + 1
    if new_attempts >= MAX_ATTEMPTS:
        return None, (url, out_dir, f"max-attempts: {reason}", now_iso)
    return (url, out_dir, new_attempts, ""), None


# ---------------- File locations ----------------

SKILL_DIR = Path(__file__).resolve().parent
QUEUE_DIR = Path.home() / ".claude" / "yt-queue"
QUEUE_FILE = QUEUE_DIR / "queue.tsv"
FAILED_FILE = QUEUE_DIR / "failed.tsv"
LOG_FILE = QUEUE_DIR / "worker.log"
LOCK_FILE = QUEUE_DIR / "worker.lock"
STATE_FILE = QUEUE_DIR / "worker.state"
SCRAPE_PY = SKILL_DIR / "scrape.py"


def append_failed(path: Path, row: FailedRow) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    url, out_dir, reason, ts = row
    with path.open("a", encoding="utf-8") as f:
        f.write(f"{url}\t{out_dir}\t{reason}\t{ts}\n")


def log(msg: str) -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    line = f"{dt.datetime.now(dt.timezone.utc).isoformat()}\t{msg}\n"
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line)


def run_scrape(url: str, output_dir: str) -> str:
    proc = subprocess.run(
        [sys.executable, str(SCRAPE_PY), url, "--output-dir", output_dir, "--workers", "1"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return (proc.stdout or "") + (proc.stderr or "")


# ---------------- Main loop ----------------

def main() -> int:
    if not acquire_lock(LOCK_FILE):
        log("skipped: another worker holds the lock")
        return 0
    try:
        now = dt.datetime.now(dt.timezone.utc)
        state = read_state(STATE_FILE)
        skip, reason = should_skip_for_backoff(state, now)
        if skip:
            log(reason)
            write_state(
                STATE_FILE,
                WorkerState(
                    consecutive_429_runs=state.consecutive_429_runs,
                    next_run_not_before=state.next_run_not_before,
                    last_run_iso=now.isoformat(),
                ),
            )
            return 0
        if reason:
            log(reason)

        rows = read_queue(QUEUE_FILE)
        if not rows:
            log("no work")
            write_state(
                STATE_FILE,
                apply_backoff_after_run(state, had_429=False, had_success=False, now=now),
            )
            return 0

        log(f"start: {len(rows)} row(s) in queue")
        survivors: list[QueueRow] = []
        had_429 = False
        had_success = False
        i = 0
        while i < len(rows):
            row = rows[i]
            url, out_dir, attempts, cooldown = row
            cooldown_dt = _parse_iso(cooldown)
            if cooldown_dt is not None and now < cooldown_dt:
                survivors.append(row)
                log(f"cooldown-skip: {url} until {cooldown}")
                i += 1
                continue

            keep, failed = process_row(row, run_scrape, now=now)
            if failed:
                append_failed(FAILED_FILE, failed)
                log(f"failed: {url} -> {failed[2]}")
            if keep is not None and keep[3]:
                # rate_limited path: stamp cooldown, abort the remaining batch
                survivors.append(keep)
                survivors.extend(rows[i + 1:])
                log(
                    f"rate-limited on {url}; cooldown until {keep[3]}; "
                    f"{len(rows) - i - 1} row(s) deferred"
                )
                had_429 = True
                break
            if keep is not None:
                survivors.append(keep)
                log(f"retry-later: {url} (attempts={keep[2]})")
            else:
                # ok / skip / nocaps / max-attempts: success-ish for backoff purposes
                log(f"done: {url}")
                had_success = True
            i += 1

        write_queue(QUEUE_FILE, survivors)
        new_state = apply_backoff_after_run(state, had_429=had_429, had_success=had_success, now=now)
        write_state(STATE_FILE, new_state)
        outcome = "aborted" if had_429 else "complete"
        log(
            f"end: {outcome}, {len(survivors)} row(s) remain, "
            f"consecutive_429={new_state.consecutive_429_runs}"
        )
        return 0
    finally:
        release_lock(LOCK_FILE)


if __name__ == "__main__":
    sys.exit(main())
