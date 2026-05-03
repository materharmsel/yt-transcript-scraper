---
name: yt-transcript
description: Use when the user provides YouTube URLs (single videos, multiple videos, Shorts, playlists, or a file path to .txt/.csv/.xlsx with URLs) and wants to extract the video's metadata (title, channel, description, upload date, duration, tags) together with the full spoken transcript (with timestamps) into structured Markdown files suitable for ingestion into an LLM wiki, knowledge base, or RAG system. Also triggers on phrases like "scrape YouTube", "get transcript", "download transcript", "YouTube to markdown".
---

# YouTube Transcript Scraper

Extracts YouTube metadata + transcript into `.md` files for LLM wiki / RAG ingestion.

## How to use

1. **Collect URLs** from the user's message (`youtube.com/watch?v=`, `youtu.be/`, `youtube.com/shorts/`, `youtube.com/playlist?list=`). A file path (`.txt`, `.md`, `.csv`, `.xlsx`) or playlist URL is passed through as-is — the script handles it.

2. **Get `--output-dir`**. Required. Ask the user if not provided. Do not assume a default.

3. **Invoke** via Bash:

   ```bash
   python "$HOME/.claude/skills/yt-transcript/scrape.py" <url-or-urls> --output-dir "<dir>"
   # or, for a file of URLs:
   python "$HOME/.claude/skills/yt-transcript/scrape.py" --from-file "<path>" --output-dir "<dir>"
   ```

   Optional: `--workers <N>` (default 4, lower if rate-limited).

4. **Stream the output**. One line per video:
   - `[ok]`   wrote .md
   - `[skip]` already exists in output dir
   - `[warn]` no captions available
   - `[err]`  extraction failed

## Example

User: "scrape https://www.youtube.com/watch?v=abc123 to d:/wiki/yt/"
→ `python "$HOME/.claude/skills/yt-transcript/scrape.py" "https://www.youtube.com/watch?v=abc123" --output-dir "d:/wiki/yt/"`
