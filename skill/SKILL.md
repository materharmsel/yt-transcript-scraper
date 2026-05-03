---
name: yt-transcript
description: Use when the user provides YouTube URLs (single videos, multiple videos, Shorts, playlists, or a file path to .txt/.csv/.xlsx with URLs) and wants to extract the video's metadata (title, channel, description, upload date, duration, tags) together with the full spoken transcript (with timestamps) into structured Markdown files suitable for ingestion into an LLM wiki, knowledge base, or RAG system. Also triggers on phrases like "scrape YouTube", "get transcript", "download transcript", "YouTube to markdown".
---

# YouTube Transcript Scraper

Extracts YouTube metadata + transcript into `.md` files for LLM wiki / RAG ingestion.

## How to use

1. **Collect URLs** from the user's message (`youtube.com/watch?v=`, `youtu.be/`, `youtube.com/shorts/`, `youtube.com/playlist?list=`). A file path (`.txt`, `.md`, `.csv`, `.xlsx`) or playlist URL is passed through as-is — the script handles it.

2. **Get `--output-dir`**. Required. Ask the user if not provided. Do not assume a default.

3. **Invoke the script.** The script lives at `~/.claude/skills/yt-transcript/scrape.py`. Use the invocation that matches the user's shell:

   **Windows (PowerShell tool):**
   ```powershell
   python "$env:USERPROFILE\.claude\skills\yt-transcript\scrape.py" "<url>" --output-dir "<dir>"
   ```

   **macOS / Linux (Bash tool):**
   ```bash
   python3 "$HOME/.claude/skills/yt-transcript/scrape.py" "<url>" --output-dir "<dir>"
   ```

   For a file of URLs, replace `"<url>"` with `--from-file "<path>"`. Optional: `--workers <N>` (default 4, lower to 1–2 if rate-limited).

4. **Stream the output**. One line per video:
   - `[ok]`   wrote .md
   - `[skip]` already exists in output dir
   - `[warn]` no captions available
   - `[err]`  extraction failed

## Critical rules for invoking the script

These prevent common failure modes — follow them exactly.

- **Run the command as a single line.** Do NOT prefix it with `cd`, `Set-Location`, or any directory change. The shell tool already runs in the correct working directory, and `cd &&` chains can fail silently in sandboxed shells.
- **Network access is required.** The first run installs `yt-dlp` via `pip`, and every run hits YouTube. If the shell tool is sandboxed and the command exits non-zero with **empty output**, that is the sandbox blocking network or subprocess execution — retry the *same* command with `dangerouslyDisableSandbox: true`. Do not change the command, do not assume Python is missing.
- **Never conclude "Python is not installed" from a silent exit 1.** Before drawing that conclusion you MUST run `python --version` (Windows) or `python3 --version` (Unix) as a standalone command and read the actual stdout/stderr. If those produce a real `CommandNotFoundException` / `command not found` message, then Python is missing. A bare `Exit code 1` with no message is almost always sandbox or path-quoting, not a missing interpreter.
- **Quote paths with spaces or backslashes.** Always wrap the script path and `--output-dir` value in double quotes, as shown above.
- **If the script's own output reports a real error** (a Python traceback, an `[err]` line, an HTTP 429), surface that to the user verbatim. Don't paraphrase it into a guess.

## Example

User: "scrape https://www.youtube.com/watch?v=abc123 to d:/wiki/yt/"

Windows:
```powershell
python "$env:USERPROFILE\.claude\skills\yt-transcript\scrape.py" "https://www.youtube.com/watch?v=abc123" --output-dir "d:/wiki/yt/"
```

Unix:
```bash
python3 "$HOME/.claude/skills/yt-transcript/scrape.py" "https://www.youtube.com/watch?v=abc123" --output-dir "d:/wiki/yt/"
```
