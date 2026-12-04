#!/usr/bin/env bash
# Run one hook script from .claude/hooks with the repository's Python.
#
# Claude Code runs hook commands in bash (Git Bash on Windows) and passes the hook input as
# JSON on stdin, which flows through to the script. The script's exit code is the hook's
# exit code: 0 lets the call proceed, 2 blocks a PreToolUse call and sends stderr to Claude.
#
# Usage, from .claude/settings.json:
#   bash "$CLAUDE_PROJECT_DIR/.claude/hooks/run.sh" guard_contract.py
set -u

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
script="$here/${1:?usage: run.sh <hook script>}"

# The repo venv (make install), or the one UV_PROJECT_ENVIRONMENT names, as uv itself does:
# bin/python on Linux and macOS, Scripts/python.exe on Windows.
venv="$root/.venv"
if [ -n "${UV_PROJECT_ENVIRONMENT:-}" ]; then
  venv="$UV_PROJECT_ENVIRONMENT"
  if command -v cygpath >/dev/null 2>&1; then venv="$(cygpath -u "$venv")"; fi
  case "$venv" in /*) ;; *) venv="$root/$venv" ;; esac
fi
case "$(uname -s)" in
  MINGW* | MSYS* | CYGWIN*) venv_python="$venv/Scripts/python.exe" ;;
  *) venv_python="$venv/bin/python" ;;
esac
if [ -x "$venv_python" ]; then
  exec "$venv_python" "$script"
fi

# A copy of the repository without its own .venv: the venv that started us (uv run and an
# activated venv both set VIRTUAL_ENV) has ruff and pytest; a bare python3 usually does not.
if [ -n "${VIRTUAL_ENV:-}" ]; then
  active="$VIRTUAL_ENV"
  if command -v cygpath >/dev/null 2>&1; then active="$(cygpath -u "$active")"; fi
  for candidate in "$active/Scripts/python.exe" "$active/bin/python"; do
    if [ -x "$candidate" ]; then exec "$candidate" "$script"; fi
  done
fi

# No venv yet: the guard hooks use only the standard library, so any Python 3 will do.
for python in python3 python; do
  if command -v "$python" >/dev/null 2>&1; then
    exec "$python" "$script"
  fi
done

# Fail closed: a guard that cannot run must not let the call through silently.
echo "hook $1 could not start: no Python found. Run make install." >&2
exit 2
