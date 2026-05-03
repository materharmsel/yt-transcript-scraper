#!/usr/bin/env bash
# Build dist/yt-transcript-skill.zip for upload to Claude.ai webchat or Claude Cowork.
#
# Zips the *contents* of skill/ (not the folder itself) so SKILL.md sits at
# the zip root, which is what Anthropic's skill upload expects.
#
# Usage:  ./scripts/build-zip.sh

set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
skill_dir="$repo_root/skill"
dist_dir="$repo_root/dist"
zip_path="$dist_dir/yt-transcript-skill.zip"

[[ -d "$skill_dir" ]]               || { echo "skill/ not found at $skill_dir" >&2; exit 1; }
[[ -f "$skill_dir/SKILL.md" ]]      || { echo "skill/SKILL.md missing — refusing to build empty bundle" >&2; exit 1; }
command -v zip >/dev/null 2>&1      || { echo "zip not found — install with 'apt install zip' / 'brew install zip'" >&2; exit 1; }

mkdir -p "$dist_dir"
rm -f "$zip_path"

(cd "$skill_dir" && zip -r -q "$zip_path" .)

size_kb=$(( $(wc -c < "$zip_path") / 1024 ))
echo "Built $zip_path (${size_kb} KB)"
echo "Upload this file in Claude.ai (Settings -> Capabilities -> Skills) or Claude Cowork (plugins/skills)."
