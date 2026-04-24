---
name: yt-transcript
description: Use when the user provides YouTube URLs (single videos, multiple videos, Shorts, playlists, or a file path to .txt/.csv/.xlsx with URLs) and wants to extract the video's metadata (title, channel, description, upload date, duration, tags) together with the full spoken transcript (with timestamps) into structured Markdown files suitable for ingestion into an LLM wiki, knowledge base, or RAG system. Also triggers on phrases like "scrape YouTube", "get transcript", "download transcript", "YouTube to markdown".
---

# YouTube Transcript Scraper

Extracts YouTube metadata + transcript into well-structured `.md` files (YAML frontmatter, description, timestamped transcript paragraphs, chapter-aware sections). Designed for LLM wiki / RAG ingestion.

## How to use this skill

When the user's request involves one or more YouTube URLs and they want transcripts / structured output:

1. **Collect URLs**: Parse YouTube URLs from the user's message using patterns like `youtube.com/watch?v=`, `youtu.be/`, `youtube.com/shorts/`, `youtube.com/playlist?list=`. The user may also give you a file path (`.txt`, `.csv`, `.xlsx`) or a playlist URL — pass these through untouched; the script handles all of them.

2. **Get the output directory**: The script requires `--output-dir`. If the user hasn't specified one, ask them where the `.md` files should go. Do not assume a default.

3. **Invoke the script** via Bash:

   ```bash
   python "$HOME/.claude/skills/yt-transcript/scrape.py" <url1> <url2> ... --output-dir "<dir>"
   ```

   Or with a file of URLs:

   ```bash
   python "$HOME/.claude/skills/yt-transcript/scrape.py" --from-file "<path>" --output-dir "<dir>"
   ```

   On Windows bash (Git Bash / MSYS), `$HOME` resolves to `/c/Users/<name>`. The full Windows path is `C:\Users\Maarten\.claude\skills\yt-transcript\scrape.py`.

4. **Stream the output** to the user. The script prints one line per video with status prefix:
   - `[ok]`  successfully wrote .md
   - `[skip]` already scraped (filename exists in output dir)
   - `[warn]` no captions available for that video
   - `[err]` extraction failed

5. **First run**: the script auto-installs `yt-dlp` via pip if missing. No setup needed.

## Arguments

- Positional: one or more YouTube URLs (video, Shorts, or playlist). URLs can be embedded in free-form text — only the URL substrings are used.
- `--from-file <path>`: read URLs from a `.txt`, `.md`, `.csv`, or `.xlsx` file. All YouTube URLs found in the file are extracted and deduped.
- `--output-dir <dir>`: **required**. Directory to write `.md` files (created if missing).
- `--workers <N>`: parallel workers, default 4. Lower if you hit rate limits.

## Output format

Filename: `YYYY-MM-DD_channel-slug_title-slug__<videoID>.md`

Each file has YAML frontmatter (title, video_id, url, channel, channel_id, upload_date, duration, tags, categories, language, scraped_at), then `# Title`, `## Description`, and `## Transcript` with `### [HH:MM:SS] Chapter` sub-sections containing paragraphed text. Videos without captions are skipped with a warning — no file is produced.

## Resume / dedupe

Rerunning on the same URLs skips any video whose `*__<videoID>.md` already exists in `--output-dir`. Safe to interrupt and restart on large batches.

## Examples

- User: "scrape https://www.youtube.com/watch?v=abc123 to d:/wiki/yt/"
  → `python ~/.claude/skills/yt-transcript/scrape.py "https://www.youtube.com/watch?v=abc123" --output-dir "d:/wiki/yt/"`

- User: "hier staat een lijst: ./urls.txt, output in ./out"
  → `python ~/.claude/skills/yt-transcript/scrape.py --from-file "./urls.txt" --output-dir "./out"`

- User: "hele playlist https://www.youtube.com/playlist?list=PLxxx naar ~/transcripts"
  → `python ~/.claude/skills/yt-transcript/scrape.py "https://www.youtube.com/playlist?list=PLxxx" --output-dir "~/transcripts"`
