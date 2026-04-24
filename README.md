# yt-transcript-scraper

A Claude Code skill that extracts YouTube video metadata and transcripts into structured Markdown files — ready for ingestion into an LLM wiki / RAG system.

- **Free & fast** — uses `yt-dlp`, no API keys, no quotas
- **Bulk input** — single URLs, multiple URLs, YouTube playlists, or `.txt` / `.csv` / `.xlsx` files with URLs
- **Structured output** — YAML frontmatter + chapter-aware transcript with timestamped paragraphs
- **Resume-safe** — rerunning skips videos already scraped (dedupe on video ID)

## Quick install

### Windows (PowerShell)

```powershell
git clone <your-repo-url> yt-transcript-scraper
cd yt-transcript-scraper
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

### macOS / Linux / Git Bash

```bash
git clone <your-repo-url> yt-transcript-scraper
cd yt-transcript-scraper
./scripts/install.sh
```

That's it. The skill is now available in **any** Claude Code session on this machine.

**Developer mode** (live edits in the repo reflect immediately in the installed skill):

```powershell
.\scripts\install.ps1 -Symlink          # Windows: needs Developer Mode or admin
```

```bash
./scripts/install.sh --symlink           # Unix
```

**Uninstall**:

```powershell
.\scripts\install.ps1 -Uninstall
```

```bash
./scripts/install.sh --uninstall
```

## Usage

In any Claude Code session, just ask naturally:

- *"Scrape this YouTube video to `./transcripts/`: https://youtu.be/xxx"*
- *"Get transcripts for all URLs in `urls.txt`, save to `d:/wiki/yt/`"*
- *"Scrape this playlist to `~/transcripts`: https://www.youtube.com/playlist?list=PLxxx"*

The skill auto-triggers on phrases like *scrape YouTube*, *get transcript*, *download transcript*, etc.

### Direct CLI usage

The script also works standalone:

```bash
python ~/.claude/skills/yt-transcript/scrape.py <url1> <url2> --output-dir ./out
python ~/.claude/skills/yt-transcript/scrape.py --from-file urls.txt --output-dir ./out
python ~/.claude/skills/yt-transcript/scrape.py "<playlist-url>" --output-dir ./out --workers 4
```

## Output format

One `.md` file per video with this structure:

```markdown
---
title: "Video title"
video_id: abc123
url: https://www.youtube.com/watch?v=abc123
channel: "Channel Name"
channel_id: UCxxx
upload_date: 2024-01-15
duration_seconds: 612
duration_hms: 00:10:12
language: "en"
tags: ["tag1", "tag2"]
categories: ["Education"]
scraped_at: 2026-04-24T13:00:00+00:00
source: youtube
---

# Video title

**Channel:** [Channel Name](...) · **Uploaded:** 2024-01-15 · **Duration:** 00:10:12 · **URL:** ...

## Description

(original YouTube description)

## Transcript

### [00:00:00] Intro

Paragraph of transcript text...

### [00:02:15] Next chapter

...
```

Filename pattern: `YYYY-MM-DD_channel-slug_title-slug__<videoID>.md`

## Project layout

```
yt-transcript-scraper/
├── skill/                    # source of truth — what gets installed
│   ├── SKILL.md              # Claude Code skill manifest + trigger logic
│   ├── scrape.py             # main script (auto-installs yt-dlp on first run)
│   └── README.md             # skill-level doc
├── scripts/
│   ├── install.ps1           # Windows installer (copy or -Symlink)
│   └── install.sh            # Unix installer (--symlink / --uninstall)
├── examples/                 # sample input files (urls.txt etc.)
├── test-out/                 # gitignored scratch output
└── README.md                 # this file
```

## Requirements

- Python 3.9+
- `yt-dlp` (auto-installed via pip on first run of the script)
- Optional: `openpyxl` for `.xlsx` input (plain-regex fallback otherwise)

## License

MIT — do what you want.
