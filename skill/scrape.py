#!/usr/bin/env python3
"""
YouTube transcript scraper — extract metadata + transcript to structured Markdown.

Usage:
  python scrape.py <url> [<url> ...] --output-dir <dir>
  python scrape.py --from-file <path> --output-dir <dir>
  python scrape.py <playlist-url> --output-dir <dir>
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Iterable

try:
    import yt_dlp
except ImportError:
    print("[setup] yt-dlp not found, installing...", flush=True)
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "yt-dlp"])
    import yt_dlp  # type: ignore

SKILL_DIR = Path(__file__).resolve().parent
COOKIES_FILE = SKILL_DIR / "cookies.txt"
POTOKEN_URL_FILE = SKILL_DIR / ".potoken-url"

# Auto-install advanced anti-429 deps only if the user opted into PO-token or cookies.
# - bgutil-ytdlp-pot-provider: yt-dlp plugin that talks to the BgUtils Docker server.
# - curl_cffi: TLS-impersonation HTTP backend yt-dlp uses to avoid subtitle-endpoint 429s.
if POTOKEN_URL_FILE.exists() or COOKIES_FILE.exists():
    try:
        from importlib.metadata import version as _pkg_version, PackageNotFoundError
        for _pkg in ("bgutil-ytdlp-pot-provider", "curl-cffi"):
            try:
                _pkg_version(_pkg)
            except PackageNotFoundError:
                print(f"[setup] {_pkg} not found, installing...", flush=True)
                subprocess.check_call(
                    [sys.executable, "-m", "pip", "install", "--quiet", _pkg]
                )
    except Exception as e:
        print(f"[warn] anti-429 plugin setup failed: {e}", flush=True)


def _potoken_base_url() -> str | None:
    if not POTOKEN_URL_FILE.exists():
        return None
    try:
        base = POTOKEN_URL_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return base or None


def _build_extractor_args() -> dict:
    """Player clients ordered cheapest-to-strictest for PO-token attestation.
    'tv' currently does not require a PO-token; 'web_safari' and 'web' do.
    yt-dlp falls through on failure, so we get a free attempt without PO first."""
    args: dict = {"youtube": {"player_client": ["tv", "web_safari", "web"]}}
    base = _potoken_base_url()
    if base:
        args["youtubepot-bgutilhttp"] = {"base_url": [base]}
    return args

YT_URL_RE = re.compile(
    r"(?:https?://)?(?:www\.|m\.)?"
    r"(?:youtube\.com/(?:watch\?v=|shorts/|embed/|playlist\?list=)|youtu\.be/)"
    r"[\w\-]+(?:[&?][\w=\-\.%]+)*",
    re.IGNORECASE,
)
PLAYLIST_RE = re.compile(r"[?&]list=([\w\-]+)")
VIDEO_ID_RE = re.compile(r"(?:watch\?v=|youtu\.be/|shorts/|embed/)([\w\-]{11})")

_print_lock = threading.Lock()


def log(msg: str) -> None:
    with _print_lock:
        print(msg, flush=True)


def slugify(text: str, max_len: int = 60) -> str:
    text = re.sub(r"[^\w\s\-]", "", text, flags=re.UNICODE)
    text = re.sub(r"\s+", "-", text.strip())
    text = re.sub(r"-+", "-", text).strip("-").lower()
    return text[:max_len] or "untitled"


def hms(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def fmt_date(yyyymmdd: str | None) -> str:
    if not yyyymmdd or len(yyyymmdd) != 8:
        return ""
    return f"{yyyymmdd[:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}"


# ---------------- Input normalisation ----------------

def normalize_url(url: str) -> str:
    """Strip YouTube tracking parameters (si, feature, t, pp, ...) that can
    trigger subtitle-endpoint 429s. Keep only the canonical video / playlist
    identifiers (v, list, index)."""
    m = VIDEO_ID_RE.search(url)
    if m:
        return f"https://www.youtube.com/watch?v={m.group(1)}"
    pl = PLAYLIST_RE.search(url)
    if pl:
        return f"https://www.youtube.com/playlist?list={pl.group(1)}"
    return url


def extract_urls_from_text(text: str) -> list[str]:
    return [normalize_url(m.group(0)) for m in YT_URL_RE.finditer(text)]


def read_file_urls(path: Path) -> list[str]:
    suffix = path.suffix.lower()
    urls: list[str] = []
    if suffix in {".txt", ".md", ""}:
        urls = extract_urls_from_text(path.read_text(encoding="utf-8", errors="ignore"))
    elif suffix == ".csv":
        with path.open(encoding="utf-8", errors="ignore", newline="") as f:
            for row in csv.reader(f):
                for cell in row:
                    urls.extend(extract_urls_from_text(cell))
    elif suffix in {".xlsx", ".xls"}:
        try:
            import openpyxl  # type: ignore
        except ImportError:
            log("[warn] xlsx requires 'openpyxl'. Install: pip install openpyxl. "
                "Falling back to regex on raw bytes.")
            urls = extract_urls_from_text(path.read_text(encoding="utf-8", errors="ignore"))
        else:
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    for cell in row:
                        if isinstance(cell, str):
                            urls.extend(extract_urls_from_text(cell))
    else:
        urls = extract_urls_from_text(path.read_text(encoding="utf-8", errors="ignore"))
    return urls


def expand_playlists(urls: list[str]) -> list[str]:
    """Expand any playlist URLs into individual video URLs; leave video URLs as-is."""
    out: list[str] = []
    seen_ids: set[str] = set()
    for url in urls:
        if "list=" in url and "watch?v=" not in url:
            log(f"[playlist] expanding {url}")
            with yt_dlp.YoutubeDL({"quiet": True, "extract_flat": True, "skip_download": True}) as ydl:
                try:
                    info = ydl.extract_info(url, download=False)
                except Exception as e:
                    log(f"[playlist] failed to expand: {e}")
                    continue
                for entry in info.get("entries", []) or []:
                    vid = entry.get("id")
                    if vid and vid not in seen_ids:
                        seen_ids.add(vid)
                        out.append(f"https://www.youtube.com/watch?v={vid}")
        else:
            m = VIDEO_ID_RE.search(url)
            vid = m.group(1) if m else None
            if vid and vid in seen_ids:
                continue
            if vid:
                seen_ids.add(vid)
            out.append(url)
    return out


# ---------------- VTT parsing ----------------

_TS_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2})\.(\d{3})")


def _trim_overlap(prev: str, curr: str, min_len: int = 8) -> str:
    """Remove from curr's start any text that already ends prev (rolling-sub overlap)."""
    max_check = min(len(prev), len(curr))
    for n in range(max_check, min_len - 1, -1):
        if prev.endswith(curr[:n]):
            return curr[n:].lstrip()
    return curr


def parse_vtt(vtt_text: str) -> list[tuple[float, str]]:
    """Return list of (start_seconds, text) cues with duplicates/noise stripped."""
    cues: list[tuple[float, str]] = []
    seen_lines: set[str] = set()
    current_start: float | None = None
    current_lines: list[str] = []

    def flush():
        nonlocal current_start, current_lines
        if current_start is not None and current_lines:
            # strip inline <00:00:00.000><c> tags per line
            clean = [re.sub(r"<[^>]+>", "", ln) for ln in current_lines]
            # remove consecutive duplicate/overlapping lines within the cue
            deduped = [clean[0]]
            for ln in clean[1:]:
                remainder = _trim_overlap(deduped[-1], ln)
                if remainder:
                    deduped.append(remainder)
                # empty remainder means ln was fully covered by deduped[-1]
            joined = " ".join(deduped)
            joined = re.sub(r"\s+", " ", joined).strip()
            if joined and joined not in seen_lines:
                seen_lines.add(joined)
                cues.append((current_start, joined))
        current_start, current_lines = None, []

    for raw in vtt_text.splitlines():
        line = raw.rstrip()
        if not line:
            flush()
            continue
        if line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE", "STYLE")):
            continue
        if "-->" in line:
            flush()
            m = _TS_RE.search(line)
            if m:
                h, mm, s, ms = map(int, m.groups())
                current_start = h * 3600 + mm * 60 + s + ms / 1000
            continue
        if current_start is None:
            continue
        current_lines.append(line)
    flush()

    # Pass 1: drop cues that are a strict prefix of the next cue.
    cleaned: list[tuple[float, str]] = []
    for i, (t, txt) in enumerate(cues):
        if i + 1 < len(cues) and cues[i + 1][1].startswith(txt):
            continue
        cleaned.append((t, txt))

    # Pass 2: trim suffix-prefix overlaps (YouTube rolling auto-subs repeat the
    # tail of the previous cue at the start of the next one).
    if cleaned:
        trimmed: list[tuple[float, str]] = [cleaned[0]]
        for t, txt in cleaned[1:]:
            txt = _trim_overlap(trimmed[-1][1], txt)
            if txt:
                trimmed.append((t, txt))
        cleaned = trimmed

    return cleaned


def group_paragraphs(
    cues: list[tuple[float, str]],
    chapters: list[dict] | None,
    gap_threshold: float = 3.0,
    max_duration: float = 90.0,
) -> list[tuple[float, str, str | None]]:
    """Return list of (start, text, chapter_title)."""
    if not cues:
        return []

    chapter_bounds: list[tuple[float, str]] = []
    if chapters:
        for ch in chapters:
            start = ch.get("start_time")
            title = ch.get("title") or ""
            if start is not None:
                chapter_bounds.append((float(start), title))
        chapter_bounds.sort()

    def chapter_at(t: float) -> str | None:
        if not chapter_bounds:
            return None
        current = None
        for start, title in chapter_bounds:
            if start <= t:
                current = title
            else:
                break
        return current

    paragraphs: list[tuple[float, str, str | None]] = []
    buf: list[str] = []
    para_start = cues[0][0]
    prev_end = cues[0][0]
    current_chapter = chapter_at(para_start)

    def flush_para(chapter: str | None):
        nonlocal buf, para_start
        if buf:
            text = " ".join(buf).strip()
            text = re.sub(r"\s+", " ", text)
            paragraphs.append((para_start, text, chapter))
            buf = []

    for t, txt in cues:
        ch_here = chapter_at(t)
        gap = t - prev_end
        new_chapter = ch_here != current_chapter
        too_long = (t - para_start) >= max_duration
        if buf and (gap > gap_threshold or new_chapter or too_long):
            flush_para(current_chapter)
            para_start = t
            current_chapter = ch_here
        if not buf:
            para_start = t
            current_chapter = ch_here
        buf.append(txt)
        prev_end = t
    flush_para(current_chapter)
    return paragraphs


# ---------------- yt-dlp extraction ----------------

def fetch_info_and_subs(url: str, tmpdir: Path) -> tuple[dict, str | None]:
    """Return (info_dict, vtt_text_or_None)."""
    outtmpl = str(tmpdir / "%(id)s.%(ext)s")
    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitlesformat": "vtt",
        "subtitleslangs": ["orig", "en", "en-orig"],
        "outtmpl": outtmpl,
        "extractor_retries": 3,
        "extractor_args": _build_extractor_args(),
        "sleep_interval_requests": 1,
        "retries": 5,
        "fragment_retries": 5,
        # We only want metadata + subtitles. Don't abort if YouTube refuses to
        # serve playable video formats (SABR streaming, DRM-flagged tv client).
        "ignore_no_formats_error": True,
        "allow_unplayable_formats": True,
    }
    if COOKIES_FILE.exists():
        opts["cookiefile"] = str(COOKIES_FILE)
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)

    vid = info.get("id")
    vtt_text: str | None = None
    if vid:
        # Prefer manual subs over auto
        manual = info.get("subtitles") or {}
        auto = info.get("automatic_captions") or {}
        lang_pref = [info.get("language")] if info.get("language") else []
        lang_pref += ["en", "en-US", "en-GB"]
        for src in (manual, auto):
            for lang in lang_pref:
                if lang and lang in src:
                    for f in tmpdir.iterdir():
                        if f.name.startswith(vid) and f.suffix == ".vtt" and lang in f.name:
                            vtt_text = f.read_text(encoding="utf-8", errors="ignore")
                            break
                    if vtt_text:
                        break
            if vtt_text:
                break
        # Fallback: any .vtt file for this video
        if not vtt_text:
            for f in tmpdir.iterdir():
                if f.name.startswith(vid) and f.suffix == ".vtt":
                    vtt_text = f.read_text(encoding="utf-8", errors="ignore")
                    break
    return info, vtt_text


# ---------------- Markdown rendering ----------------

def yaml_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def render_markdown(info: dict, paragraphs: list[tuple[float, str, str | None]]) -> str:
    title = info.get("title") or "Untitled"
    vid = info.get("id") or ""
    url = info.get("webpage_url") or f"https://www.youtube.com/watch?v={vid}"
    channel = info.get("channel") or info.get("uploader") or ""
    channel_id = info.get("channel_id") or info.get("uploader_id") or ""
    upload_date = fmt_date(info.get("upload_date"))
    duration = int(info.get("duration") or 0)
    language = info.get("language") or ""
    tags = info.get("tags") or []
    categories = info.get("categories") or []
    description = info.get("description") or ""

    def yaml_list(items):
        return "[" + ", ".join(f'"{yaml_escape(str(i))}"' for i in items) + "]"

    fm_lines = [
        "---",
        f'title: "{yaml_escape(title)}"',
        f"video_id: {vid}",
        f"url: {url}",
        f'channel: "{yaml_escape(channel)}"',
        f"channel_id: {channel_id}",
        f"upload_date: {upload_date}",
        f"duration_seconds: {duration}",
        f"duration_hms: {hms(duration)}",
        f'language: "{yaml_escape(language)}"',
        f"tags: {yaml_list(tags)}",
        f"categories: {yaml_list(categories)}",
        f"scraped_at: {dt.datetime.now(dt.timezone.utc).isoformat()}",
        "source: youtube",
        "---",
        "",
        f"# {title}",
        "",
    ]

    channel_link = (
        f"[{channel}](https://www.youtube.com/channel/{channel_id})"
        if channel_id else channel
    )
    fm_lines.append(
        f"**Channel:** {channel_link} · **Uploaded:** {upload_date} · "
        f"**Duration:** {hms(duration)} · **URL:** {url}"
    )
    fm_lines.append("")

    fm_lines.append("## Description")
    fm_lines.append("")
    fm_lines.append(description.strip() or "_(no description)_")
    fm_lines.append("")

    fm_lines.append("## Transcript")
    fm_lines.append("")

    last_chapter = object()  # sentinel
    for start, text, chapter in paragraphs:
        ts = hms(start)
        if chapter != last_chapter and chapter:
            fm_lines.append(f"### [{ts}] {chapter}")
            fm_lines.append("")
            last_chapter = chapter
            fm_lines.append(text)
        else:
            fm_lines.append(f"**[{ts}]** {text}")
        fm_lines.append("")

    return "\n".join(fm_lines).rstrip() + "\n"


def build_filename(info: dict) -> str:
    date = fmt_date(info.get("upload_date")) or "0000-00-00"
    channel = slugify(info.get("channel") or info.get("uploader") or "unknown", 40)
    title = slugify(info.get("title") or "untitled", 60)
    vid = info.get("id") or "noid"
    return f"{date}_{channel}_{title}__{vid}.md"


# ---------------- Processing ----------------

def already_scraped(output_dir: Path, video_id: str) -> Path | None:
    for p in output_dir.glob(f"*__{video_id}.md"):
        return p
    return None


def process_one(url: str, output_dir: Path) -> tuple[str, str]:
    """Return (status, message). status: 'ok' | 'skip' | 'nocaps' | 'error'."""
    m = VIDEO_ID_RE.search(url)
    if m:
        existing = already_scraped(output_dir, m.group(1))
        if existing:
            return "skip", f"{m.group(1)} already exists: {existing.name}"

    try:
        with tempfile.TemporaryDirectory() as td:
            tmpdir = Path(td)
            info, vtt = fetch_info_and_subs(url, tmpdir)
    except Exception as e:
        return "error", f"{url}: {e}"

    vid = info.get("id") or ""
    existing = already_scraped(output_dir, vid)
    if existing:
        return "skip", f"{vid} already exists: {existing.name}"

    if not vtt:
        return "nocaps", f"{vid} ({info.get('title', '')[:60]}): no captions available"

    cues = parse_vtt(vtt)
    if not cues:
        return "nocaps", f"{vid}: captions present but empty after parsing"

    paragraphs = group_paragraphs(cues, info.get("chapters"))
    md = render_markdown(info, paragraphs)
    out_path = output_dir / build_filename(info)
    out_path.write_text(md, encoding="utf-8")
    return "ok", f"{vid} -> {out_path.name}"


def process_all(urls: list[str], output_dir: Path, workers: int) -> dict[str, int]:
    output_dir.mkdir(parents=True, exist_ok=True)
    stats = {"ok": 0, "skip": 0, "nocaps": 0, "error": 0}
    total = len(urls)
    log(f"[run] {total} video(s), output: {output_dir}, workers: {workers}")

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(process_one, url, output_dir): url for url in urls}
        for i, fut in enumerate(as_completed(futures), 1):
            status, msg = fut.result()
            stats[status] += 1
            prefix = {"ok": "[ok]  ", "skip": "[skip]", "nocaps": "[warn]", "error": "[err] "}[status]
            log(f"{prefix} ({i}/{total}) {msg}")
    return stats


# ---------------- CLI ----------------

def main() -> int:
    p = argparse.ArgumentParser(description="Scrape YouTube metadata + transcript to Markdown.")
    p.add_argument("urls", nargs="*", help="YouTube video or playlist URLs")
    p.add_argument("--from-file", type=Path, help="Path to .txt/.csv/.xlsx containing URLs")
    p.add_argument("--output-dir", type=Path, required=True, help="Where to write .md files")
    p.add_argument("--workers", type=int, default=4, help="Parallel workers (default 4)")
    args = p.parse_args()

    urls: list[str] = []
    for u in args.urls:
        found = extract_urls_from_text(u)
        if found:
            urls.extend(found)
        elif u.strip():
            urls.append(u.strip())
    if args.from_file:
        if not args.from_file.exists():
            log(f"[error] file not found: {args.from_file}")
            return 2
        urls.extend(read_file_urls(args.from_file))

    if not urls:
        log("[error] no URLs provided. Pass URLs as args or --from-file <path>.")
        return 2

    # Dedupe preserving order
    seen: set[str] = set()
    deduped: list[str] = []
    for u in urls:
        key = u.strip()
        if key and key not in seen:
            seen.add(key)
            deduped.append(key)

    expanded = expand_playlists(deduped)
    if not expanded:
        log("[error] no videos found after expansion.")
        return 2

    stats = process_all(expanded, args.output_dir, max(1, args.workers))
    log(f"[done] ok={stats['ok']} skip={stats['skip']} nocaps={stats['nocaps']} error={stats['error']}")
    return 0 if stats["error"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
