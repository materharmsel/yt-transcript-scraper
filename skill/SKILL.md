---
name: yt-transcript
description: Use when the user provides YouTube URLs (single videos, multiple videos, Shorts, playlists, or a file path to .txt/.csv/.xlsx with URLs) and wants to extract the video's metadata (title, channel, description, upload date, duration, tags) together with the full spoken transcript (with timestamps) into structured Markdown files suitable for ingestion into an LLM wiki, knowledge base, or RAG system. Also triggers on phrases like "scrape YouTube", "get transcript", "download transcript", "YouTube to markdown".
---

# YouTube Transcript Scraper

Extracts YouTube metadata + transcript into `.md` files for LLM wiki / RAG ingestion.

This skill runs on three Claude surfaces. The script (`scrape.py`) is identical across all three; only the **invocation path** and **output directory** differ.

## Step 1 — Detect which runtime you are in

Pick the first match:

- **Claude.ai webchat / API code-execution sandbox**: Linux container, no user home dir, working dir typically `/home/user` or similar, files exposed to user via `/mnt/user-data/outputs/`. The skill folder is mounted somewhere like `/mnt/skills/<skill-name>/` or `/mnt/user-data/skills/<skill-name>/` — search if the env var is not set.
- **Claude Cowork** (desktop agent VM): Linux VM on user's machine, can read/write **only inside folders the user has connected** in the Cowork UI. The skill files are mounted in the VM by Cowork.
- **Claude Code** (local CLI/IDE): full access to the user's host filesystem (Windows / macOS / Linux). Skill is installed at `~/.claude/skills/yt-transcript/`.

If unclear, look at: shell type (PowerShell on Windows = Code), presence of `~/.claude/skills/yt-transcript/scrape.py`, presence of `/mnt/user-data/`, or just ask the user.

## Step 2 — Locate `scrape.py`

Try these in order, use the first that exists:

1. **Same folder as this `SKILL.md`** (webchat & Cowork — the skill bundle is mounted as one folder). If the runtime exposes a skill-dir env var (e.g. `$CLAUDE_SKILL_DIR`, `$SKILL_DIR`), use it; otherwise locate via `ls /mnt/skills/yt-transcript/scrape.py` or equivalent.
2. **`~/.claude/skills/yt-transcript/scrape.py`** (Claude Code on the host machine). On Windows this expands to `$env:USERPROFILE\.claude\skills\yt-transcript\scrape.py`.

## Step 3 — Decide the output directory

| Runtime | Where to write |
|---|---|
| Claude Code | Ask the user for an absolute path on their machine (e.g. `d:/wiki/yt/` or `~/transcripts/`). Required — no default. |
| Claude Cowork | Ask the user for a path **inside a folder they have connected** in Cowork. If no folder is connected, tell them to connect one first via the Cowork UI. |
| Webchat | Use `/mnt/user-data/outputs/yt-transcript/`. Files appear as downloads in the chat. Do **not** ask the user for a local path — they cannot write to their own disk from webchat. |

## Step 4 — Invoke the script

Run a single command. **Never** prefix with `cd` / `Set-Location`.

**Claude Code on Windows (PowerShell):**
```powershell
python "$env:USERPROFILE\.claude\skills\yt-transcript\scrape.py" "<url>" --output-dir "<dir>"
```

**Claude Code on macOS / Linux (Bash):**
```bash
python3 "$HOME/.claude/skills/yt-transcript/scrape.py" "<url>" --output-dir "<dir>"
```

**Webchat / Cowork (Linux VM, skill-dir mounted):**
```bash
python3 "<skill-dir>/scrape.py" "<url>" --output-dir "<dir>"
```
where `<skill-dir>` is whatever you found in Step 2.

For a file of URLs, replace `"<url>"` with `--from-file "<path>"`. Optional: `--workers <N>`.
- Default `--workers 4` works on Code and Cowork (user's own egress).
- In **webchat**, drop to `--workers 1` or `2` — the sandbox shares egress with other Anthropic traffic and YouTube can rate-limit.

## Step 5 — Stream the output

One line per video:
- `[ok]`   wrote .md
- `[skip]` already exists in output dir
- `[warn]` no captions available
- `[err]`  extraction failed

## Critical rules for invoking the script

These prevent common failure modes — follow them exactly.

- **Run the command as a single line.** Do NOT prefix it with `cd`, `Set-Location`, or any directory change. The shell tool already runs in the correct working directory, and `cd &&` chains can fail silently in sandboxed shells.
- **Network access is required.** The first run installs `yt-dlp` via `pip`, and every run hits YouTube. If the shell tool is sandboxed and the command exits non-zero with **empty output**, that is the sandbox blocking network or subprocess execution — retry the *same* command with `dangerouslyDisableSandbox: true` (Claude Code only). Do not change the command, do not assume Python is missing.
- **Never conclude "Python is not installed" from a silent exit 1.** Before drawing that conclusion you MUST run `python --version` (Windows) or `python3 --version` (Unix) as a standalone command and read the actual stdout/stderr. If those produce a real `CommandNotFoundException` / `command not found` message, then Python is missing. A bare `Exit code 1` with no message is almost always sandbox or path-quoting, not a missing interpreter.
- **Quote paths with spaces or backslashes.** Always wrap the script path and `--output-dir` value in double quotes.
- **If the script's own output reports a real error** (a Python traceback, an `[err]` line, an HTTP 429), surface that to the user verbatim. Don't paraphrase it into a guess.
- **Webchat YouTube rate-limiting**: if you hit repeated HTTP 429s in webchat, tell the user: this skill works more reliably in Claude Code or Claude Cowork because YouTube sees the user's own IP rather than Anthropic's shared egress.

## When YouTube returns HTTP 429 repeatedly

If `scrape.py` reports `HTTP Error 429: Too Many Requests` on multiple consecutive runs against different URLs, the user's session is **fingerprinted at the attestation layer**, not merely rate-limited per-hour. Waiting another hour will not help — the IP/session needs a Proof-of-Origin (PO) token to be accepted again.

Tell the user (concise, in their language):

> "YouTube blokt deze sessie op attestatie-niveau. Twee fixes (eenmalig):
> 1. **PO-token server starten** (vereist Docker Desktop draaiend):
>    ```powershell
>    & "<repo>\scripts\setup-potoken.ps1"
>    ```
> 2. **Cookies van een burner Google-account** (verhoogt limiet, optioneel):
>    Maak burner-account, log in via incognito, export cookies.txt, dan:
>    ```powershell
>    & "<repo>\scripts\import-cookies.ps1" -Path "<pad naar cookies.txt>"
>    ```"

The Windows queue worker (`worker.py`) already handles repeat 429s with:
- a per-URL 4h cooldown stamp in `~/.claude/yt-queue/queue.tsv` (column 4),
- global exponential backoff capped at 6h in `~/.claude/yt-queue/worker.state`,
- automatic reset after >6h offline (so first boot/wake retry is unblocked).

Manually re-running `worker.py` while backoff is active is a no-op — the log will show `backoff-skip: until <iso>`. Don't suggest brute-force retry loops.

## Step 6 — Queue 429-failed URLs (Windows Claude Code only)

When `scrape.py` reports `HTTP Error 429` for a URL during interactive scraping, queue it instead of asking the user to retry:

1. Ensure `~/.claude/yt-queue/queue.tsv` exists (create empty if not). On Windows this is `$env:USERPROFILE\.claude\yt-queue\queue.tsv`.
2. Append one tab-separated line per failed URL: `<url>\t<absolute_output_dir>\t0\t` (4 columns, last one empty = no cooldown yet).
3. Tell the user briefly:
   > *"N URLs in de retry-queue gezet — komen vanzelf in `<dir>` zodra de PO-token / cookies setup ze door YouTube heen laat (worker draait elk uur + bij logon)."*

Skip this on Cowork / webchat / macOS / Linux — the Task Scheduler component is Windows-only.

## Step 7 — Queue status check

When the user asks "hoe staat het ermee", "what's in the queue", or similar:

1. `Read` `~/.claude/yt-queue/queue.tsv` → count pending URLs, note any with a cooldown timestamp (column 4) in the future.
2. `Read` `~/.claude/yt-queue/failed.tsv` → last ~10 permanently-failed URLs with their reason.
3. `Read` `~/.claude/yt-queue/worker.state` → current `consecutive_429_runs` and `next_run_not_before`.
4. `Read` `~/.claude/yt-queue/worker.log` (tail) → last run timestamp + outcome.

Summarise briefly. No subprocess calls — file reads only.

## Example

User: "scrape https://www.youtube.com/watch?v=abc123 to d:/wiki/yt/"

In Claude Code on Windows:
```powershell
python "$env:USERPROFILE\.claude\skills\yt-transcript\scrape.py" "https://www.youtube.com/watch?v=abc123" --output-dir "d:/wiki/yt/"
```

In webchat (user did not specify a path — sandbox default applies):
```bash
python3 "/mnt/skills/yt-transcript/scrape.py" "https://www.youtube.com/watch?v=abc123" --output-dir "/mnt/user-data/outputs/yt-transcript/"
```
