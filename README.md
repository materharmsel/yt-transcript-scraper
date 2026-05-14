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

## When you keep hitting HTTP 429

YouTube has aggressive anti-bot defenses. If you see `HTTP Error 429: Too Many Requests` on multiple consecutive scrapes (and waiting an hour doesn't help), your session is **fingerprinted at the attestation layer** — it needs a Proof-of-Origin (PO) token, not just patience.

Two one-time fixes get you back in:

### 1. PO-token provider (Docker)

The most effective fix. Runs the [BgUtils PO-token server](https://github.com/Brainicism/bgutil-ytdlp-pot-provider) in a local Docker container; `scrape.py` auto-detects it via `skill/.potoken-url`.

Prerequisites: Docker Desktop installed and running.

```powershell
.\scripts\setup-potoken.ps1
```

Idempotent — re-run to refresh. The container restarts on reboot (`--restart unless-stopped`). Remove with `docker rm -f yt-bgutil-potoken`.

### 2. Burner-account cookies (optional booster)

Adds an authenticated session, which raises YouTube's per-IP limits substantially. Use a **burner Google account** — never your personal one. Export `cookies.txt` from an incognito window where you're logged in, then:

```powershell
.\scripts\import-cookies.ps1 -Path "C:\path\to\cookies.txt"
```

`scrape.py` picks up `skill/cookies.txt` automatically. Remove with `Remove-Item skill\cookies.txt`.

## Background retry queue (Windows Claude Code)

The skill ships a queue worker (`worker.py`) that drains 429-blocked URLs on its own schedule, so you don't manually retry. Claude appends URLs to `~/.claude/yt-queue/queue.tsv` when it hits a 429 during interactive scraping.

### One-time setup

After installing the skill:

```powershell
& "$env:USERPROFILE\.claude\skills\yt-transcript\setup_task.ps1"
```

Registers `YtTranscriptQueueWorker` to run **hourly + at every logon**, in your user context (no admin / no stored password). `StartWhenAvailable` catches up hourly ticks missed while the laptop was off.

### How it handles 429

- **Per-URL cooldown**: a 429 stamps a 4h cooldown on that URL in `queue.tsv` column 4. Other URLs keep being processed during that window.
- **Global backoff**: consecutive runs that abort with 429 trigger exponential backoff (1h, 2h, 4h, capped at 6h) in `worker.state`. Workers within the window are no-ops and log `backoff-skip: until <iso>`.
- **Offline-gap reset**: after >6h since the last run (sleep / shutdown), backoff is dropped — the first wake-up run always gets to try.
- A single successful `ok`/`skip` resets the backoff counter.

### Diagnostics

```powershell
Get-Content "$env:USERPROFILE\.claude\yt-queue\worker.log" -Tail 20   # recent activity
Get-Content "$env:USERPROFILE\.claude\yt-queue\queue.tsv"             # what's pending
Get-Content "$env:USERPROFILE\.claude\yt-queue\worker.state"          # current backoff
Get-Content "$env:USERPROFILE\.claude\yt-queue\failed.tsv"            # permanently failed
Get-ScheduledTaskInfo -TaskName YtTranscriptQueueWorker               # next/last run
```

### Remove

```powershell
Unregister-ScheduledTask -TaskName YtTranscriptQueueWorker -Confirm:$false
```

## Project layout

```
yt-transcript-scraper/
├── skill/                    # source of truth — what gets installed
│   ├── SKILL.md              # Claude Code skill manifest + trigger logic
│   ├── scrape.py             # main script (auto-installs yt-dlp on first run)
│   ├── worker.py             # background queue drain (Windows Task Scheduler)
│   ├── setup_task.ps1        # registers the scheduled task
│   └── README.md             # skill-level doc
├── scripts/
│   ├── install.ps1           # Windows installer for Claude Code (copy or -Symlink)
│   ├── install.sh            # Unix installer for Claude Code (--symlink / --uninstall)
│   ├── setup-potoken.ps1     # Windows: start BgUtils PO-token Docker container
│   ├── import-cookies.ps1    # Windows: install burner-account cookies.txt
│   ├── build-zip.ps1         # Windows: build upload bundle for webchat / Cowork
│   └── build-zip.sh          # Unix: build upload bundle for webchat / Cowork
├── tests/                    # pytest suite for worker.py
├── examples/                 # sample input files (urls.txt etc.)
├── dist/                     # gitignored — output of build-zip.*
├── test-out/                 # gitignored scratch output
└── README.md                 # this file
```

## Requirements

- Python 3.9+
- `yt-dlp` (auto-installed via pip on first run of the script)
- Optional: `openpyxl` for `.xlsx` input (plain-regex fallback otherwise)

## License

MIT — do what you want.
