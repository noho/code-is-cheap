#!/usr/bin/env bash
set -euo pipefail

if [[ "${HOME:-}" != /* ]]; then
  echo "ERROR: HOME must be set to an absolute path: ${HOME:-<unset>}" >&2
  exit 1
fi

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
agy_target="$HOME/.gemini/config/skills"
targets=(
  "$HOME/.codex/skills"
  "$HOME/.claude/skills"
  "$agy_target"
)
obsolete_skills=(
  "init-agents"
)

"$repo_root/scripts/validate-skills.sh"

if [[ ! -d "$agy_target" ]]; then
  if [[ -e "$agy_target" || -L "$agy_target" ]]; then
    echo "ERROR: Antigravity skills target exists but is not a directory: $agy_target" >&2
    exit 1
  fi
  agy_bin="$(type -P agy 2>/dev/null || true)"
  if [[ -d "$HOME/.gemini/config" || -d "$HOME/.gemini/antigravity-cli" ]] || [[ -n "$agy_bin" && -f "$agy_bin" && -x "$agy_bin" ]]; then
    mkdir -p -- "$agy_target"
  fi
fi

for target in "${targets[@]}"; do
  if [[ ! -d "$target" ]]; then
    echo "Skipping missing target: $target"
    continue
  fi

  echo "Syncing skills to $target"
  for skill_name in "${obsolete_skills[@]}"; do
    obsolete_path="$target/$skill_name"
    if [[ -d "$obsolete_path" ]]; then
      echo "Removing obsolete skill: $obsolete_path"
      rm -rf -- "$obsolete_path"
    fi
  done

  for skill_dir in "$repo_root"/skills/*; do
    [[ -d "$skill_dir" ]] || continue
    skill_name="$(basename "$skill_dir")"
    mkdir -p -- "$target/$skill_name"
    rsync -a --delete --exclude '.DS_Store' "$skill_dir/" "$target/$skill_name/"
  done
done
