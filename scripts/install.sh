#!/usr/bin/env bash
# install.sh — install the yt-transcript skill into ~/.claude/skills/yt-transcript/
# Usage:
#   ./scripts/install.sh             # copy
#   ./scripts/install.sh --symlink   # developer mode (live edits)
#   ./scripts/install.sh --uninstall
set -euo pipefail

SKILL_NAME="yt-transcript"
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SOURCE="$PROJECT_ROOT/skill"
TARGET="$HOME/.claude/skills/$SKILL_NAME"

MODE="copy"
for arg in "$@"; do
    case "$arg" in
        --symlink) MODE="symlink" ;;
        --uninstall) MODE="uninstall" ;;
        -h|--help)
            sed -n '2,6p' "$0"; exit 0 ;;
        *) echo "Unknown arg: $arg"; exit 2 ;;
    esac
done

if [ "$MODE" = "uninstall" ]; then
    if [ -e "$TARGET" ] || [ -L "$TARGET" ]; then
        echo "Removing $TARGET"
        rm -rf "$TARGET"
        echo "Uninstalled."
    else
        echo "Nothing to uninstall at $TARGET"
    fi
    exit 0
fi

if [ ! -d "$SOURCE" ]; then
    echo "Source folder not found: $SOURCE" >&2
    exit 1
fi

mkdir -p "$(dirname "$TARGET")"

if [ -e "$TARGET" ] || [ -L "$TARGET" ]; then
    echo "Removing existing install at $TARGET"
    rm -rf "$TARGET"
fi

if [ "$MODE" = "symlink" ]; then
    echo "Symlinking $TARGET -> $SOURCE"
    ln -s "$SOURCE" "$TARGET"
else
    echo "Copying $SOURCE -> $TARGET"
    cp -R "$SOURCE" "$TARGET"
fi

echo ""
echo "Installed yt-transcript skill at: $TARGET"
echo "Use it in any Claude Code session by asking to scrape YouTube URLs."
