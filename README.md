# yt-transcript-scraper

A Claude skill that extracts YouTube video metadata and transcripts into structured Markdown files — ready for ingestion into an LLM wiki / RAG system.

- **Free & fast** — uses `yt-dlp`, no API keys, no quotas
- **Bulk input** — single URLs, multiple URLs, YouTube playlists, or `.txt` / `.csv` / `.xlsx` files with URLs
- **Structured output** — YAML frontmatter + chapter-aware transcript with timestamped paragraphs
- **Resume-safe** — rerunning skips videos already scraped (dedupe on video ID)
- **Runs on three surfaces** — Claude Code (local CLI/IDE), Claude.ai webchat (Pro/Max+), and Claude Cowork (desktop agent)

## Install — pick your surface

### 1. Claude Code (local CLI / IDE)

Best for: bulk runs, persistent local output, no rate-limit risk.

#### Windows (PowerShell)

```powershell
git clone https://github.com/materharmsel/yt-transcript-scraper yt-transcript-scraper
cd yt-transcript-scraper
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

#### macOS / Linux / Git Bash

```bash
git clone https://github.com/materharmsel/yt-transcript-scraper yt-transcript-scraper
cd yt-transcript-scraper
./scripts/install.sh
```

The skill is now available in **any** Claude Code session on this machine.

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

### 2. Claude.ai webchat (Pro / Max / Team / Enterprise)

Best for: using the skill from any device (browser, mobile, desktop chat app) without installing anything locally.

1. Build the upload bundle (produces `dist/yt-transcript-skill.zip`):

   ```powershell
   .\scripts\build-zip.ps1     # Windows
   ```

   ```bash
   ./scripts/build-zip.sh      # macOS / Linux
   ```

2. In Claude.ai go to **Settings → Capabilities → Skills → Upload skill** and select the zip.
3. The skill is now available in any new chat — start a conversation and ask to scrape a URL. Output `.md` files appear as downloads in the chat.

> Note: webchat runs the script in Anthropic's shared code-execution sandbox. YouTube may rate-limit Anthropic's egress on heavy use — for bulk playlists prefer Claude Code or Cowork.

### 3. Claude Cowork (desktop agent — all paid plans)

Best for: a persistent local workflow where Claude organises transcripts into a folder you've connected.

1. Build the bundle as in step 2 above (`dist/yt-transcript-skill.zip`).
2. In the Cowork desktop app, open plugins/skills and upload the zip.
3. **Connect an output folder** in Cowork (e.g. `D:\wiki\yt`) so the skill has somewhere to write.
4. Ask Claude to scrape; files land in the connected folder on your disk.

> Cowork uses your machine's own network egress, so YouTube rate-limiting behaves the same as in Claude Code (low risk).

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
│   ├── install.ps1           # Windows installer for Claude Code (copy or -Symlink)
│   ├── install.sh            # Unix installer for Claude Code (--symlink / --uninstall)
│   ├── build-zip.ps1         # Windows: build upload bundle for webchat / Cowork
│   └── build-zip.sh          # Unix: build upload bundle for webchat / Cowork
├── examples/                 # sample input files (urls.txt etc.)
├── dist/                     # gitignored — output of build-zip.*
├── test-out/                 # gitignored scratch output
└── README.md                 # this file
```

## Requirements

- Python 3.9+
- `yt-dlp` (auto-installed via pip on first run of the script)
- Optional: `openpyxl` for `.xlsx` input (plain-regex fallback otherwise)

## Background retry queue (Windows Claude Code)

YouTube rate-limits subtitle downloads aggressively (HTTP 429). To handle this without manual retries, the skill ships an hourly Windows Task Scheduler worker.

### One-time setup

```powershell
.\setup_task.ps1
```

Registers `YtTranscriptQueueWorker` to run hourly while you are logged in. No admin required.

### How it works

When Claude Code hits a 429 during scraping, it appends the failed URL + your `--output-dir` to `%USERPROFILE%\.claude\yt-queue\queue.tsv`. Every hour the worker drains the queue one URL at a time:

- success / already-present → row removed, file lands in `--output-dir`
- no captions available → row moved to `failed.tsv` (won't retry)
- HTTP 429 again → row stays, batch aborts until next hour
- other error → attempt counter; after 5 failures → `failed.tsv`

### Diagnostics

```powershell
Get-Content "$env:USERPROFILE\.claude\yt-queue\worker.log" -Tail 20    # recent activity
Get-Content "$env:USERPROFILE\.claude\yt-queue\queue.tsv"               # what's pending
Get-Content "$env:USERPROFILE\.claude\yt-queue\failed.tsv"              # permanently failed
Get-ScheduledTaskInfo -TaskName YtTranscriptQueueWorker                 # next/last run
```

### Remove

```powershell
Unregister-ScheduledTask -TaskName YtTranscriptQueueWorker -Confirm:$false
```

## License

MIT — do what you want.
