#!/bin/bash
# Installs the skill and its reviewer for the current user. Run it again to update.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
target="$HOME/.claude"
[ "$(uname)" = Darwin ] || { echo "fresh-eyes needs macOS: it relies on the macOS sandbox."; exit 1; }
command -v python3 >/dev/null || { echo "python3 is required."; exit 1; }
command -v git >/dev/null || { echo "git is required."; exit 1; }
mkdir -p "$target/skills/fresh-eyes/scripts" "$target/agents"
cp "$here/skills/fresh-eyes/SKILL.md" "$target/skills/fresh-eyes/SKILL.md"
cp "$here/skills/fresh-eyes/scripts/"*.py "$target/skills/fresh-eyes/scripts/"
cp "$here/agents/fresh-eyes-reviewer.md" "$target/agents/fresh-eyes-reviewer.md"
echo "Installed. Type /fresh-eyes in Claude Code."
