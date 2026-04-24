# yt-transcript — Claude Code skill

Extracts YouTube video metadata + transcript into structured Markdown files, ready for ingestion into an LLM wiki / RAG system. Free, no API keys, works in bulk.

## What it produces

One `.md` file per video with:
- YAML frontmatter (title, video_id, url, channel, channel_id, upload_date, duration, language, tags, categories, scraped_at)
- `# Title`
- `## Description` (original YouTube description, unchanged)
- `## Transcript` with `### [HH:MM:SS] Chapter Name` sub-sections and paragraphed text

Filename pattern: `YYYY-MM-DD_channel-slug_title-slug__<videoID>.md`

## Usage via Claude Code

Just ask:
- "scrape this YouTube video to ./out/: <url>"
- "get transcripts for all videos in urls.txt, save to d:/wiki/"
- "scrape this playlist to ~/transcripts: <playlist-url>"

The skill auto-triggers. Or invoke explicitly via the skill name.

## Direct CLI usage

```bash
# Single or multiple videos
python ~/.claude/skills/yt-transcript/scrape.py <url1> <url2> --output-dir ./out

# From a file (.txt, .csv, .xlsx — extracts all YouTube URLs found)
python ~/.claude/skills/yt-transcript/scrape.py --from-file urls.txt --output-dir ./out

# Playlist (auto-expanded)
python ~/.claude/skills/yt-transcript/scrape.py "https://www.youtube.com/playlist?list=PLxxx" --output-dir ./out

# Tune parallelism (default 4)
python ~/.claude/skills/yt-transcript/scrape.py <url> --output-dir ./out --workers 2
```

## Behaviour

- **Resume**: reruns skip videos whose `*__<videoID>.md` already exists in the output dir.
- **No captions**: videos without captions are logged as `[warn]` and skipped — no empty file.
- **Parallel**: 4 workers by default. Lower with `--workers` on flaky networks or if YouTube rate-limits.
- **Language**: uses the video's original caption language; falls back to English.

## Dependencies

Only `yt-dlp`. Auto-installed on first run via `pip install yt-dlp`.
For `.xlsx` input: `pip install openpyxl` (optional; plain-text regex fallback otherwise).

## Status codes in output

- `[ok]` — wrote file
- `[skip]` — already scraped
- `[warn]` — no captions
- `[err]` — extraction error (network, private video, deleted, etc.)
