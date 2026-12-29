#!/usr/bin/env bash
#
# JenSher installer — sets up the jcli CLI and (optionally) the Claude Code skill.
# Run once after cloning:  ./install.sh
#
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
SKILLS_DIR="$HOME/.claude/skills"
CLAUDE_MD="$HOME/.claude/CLAUDE.md"

echo "==> JenSher install (repo: $REPO_DIR)"

# 1. venv + package
if [ ! -d "$REPO_DIR/.venv" ]; then
  echo "==> Creating virtualenv"
  python3 -m venv "$REPO_DIR/.venv"
fi
echo "==> Installing package (with Anthropic + Bedrock extras)"
"$REPO_DIR/.venv/bin/pip" install -q -e "$REPO_DIR[all]"

# 2. jcli on PATH (real binary, no alias needed)
mkdir -p "$BIN_DIR"
ln -sf "$REPO_DIR/.venv/bin/jcli" "$BIN_DIR/jcli"
echo "==> Linked jcli -> $BIN_DIR/jcli"
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) echo "    NOTE: add $BIN_DIR to your PATH (e.g. in ~/.zshrc):"
     echo "          export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
esac

# 3. Claude Code skill (symlinked to the git-tracked copy so it stays in sync)
mkdir -p "$SKILLS_DIR"
ln -sf "$REPO_DIR/.claude/skills/jensher" "$SKILLS_DIR/jensher"
echo "==> Linked jensher skill -> $SKILLS_DIR/jensher"

# 4. Routing rule so Jenkins questions auto-trigger the skill (skip with JENSHER_NO_ROUTING=1)
if [ "${JENSHER_NO_ROUTING:-0}" = "1" ]; then
  echo "==> Skipping routing rule (JENSHER_NO_ROUTING=1)"
elif [ -f "$CLAUDE_MD" ] && grep -q "jensher.*skill" "$CLAUDE_MD" 2>/dev/null; then
  echo "==> Routing rule already present in $CLAUDE_MD"
else
  mkdir -p "$(dirname "$CLAUDE_MD")"
  {
    echo ""
    echo "## Skill routing"
    echo "- For any Jenkins build / build-failure question, use the \`jensher\` skill."
  } >> "$CLAUDE_MD"
  echo "==> Added routing rule to $CLAUDE_MD"
fi

echo ""
echo "==> Done. Next steps:"
echo "    1. Run 'jcli configure' to set Jenkins URL, username, API token and default job."
echo "       (The LLM settings are only used by the jcli agent — the skill uses Claude Code itself.)"
echo "       See config.example.json for job aliases, repo_map and custom patterns."
echo "    2. Restart Claude Code, then type /jensher to confirm the skill loaded."
