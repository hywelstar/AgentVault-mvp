#!/usr/bin/env sh
set -eu

VAULT="${1:-.tmp/agentvault-quickstart}"
CODEX_SESSIONS="${2:-}"

PROJECT_ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$PROJECT_ROOT"

find_python() {
    for candidate in python3 python; do
        if command -v "$candidate" >/dev/null 2>&1; then
            if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
                printf '%s\n' "$candidate"
                return 0
            fi
        fi
    done
    printf '%s\n' "Python 3.11+ was not found. Install python3 and python3-venv first." >&2
    return 1
}

PYTHON="$(find_python)"

printf '%s\n' "AgentVault quickstart"
printf '%s\n' "Project: $PROJECT_ROOT"
printf '%s\n' "Vault:   $VAULT"

if [ ! -x ".venv/bin/python" ]; then
    printf '%s\n' "Creating .venv ..."
    "$PYTHON" -m venv .venv
fi

printf '%s\n' "Installing AgentVault in editable mode ..."
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e .

printf '%s\n' "Running doctor ..."
.venv/bin/agentvault --vault "$VAULT" doctor

printf '%s\n' "Importing sanitized fixture ..."
.venv/bin/agentvault --vault "$VAULT" import-codex tests/fixtures

printf '%s\n' "Listing sessions ..."
.venv/bin/agentvault --vault "$VAULT" sessions

printf '%s\n' "Searching fixture memory ..."
.venv/bin/agentvault --vault "$VAULT" search sensor

printf '%s\n' "Building context pack ..."
mkdir -p .tmp
.venv/bin/agentvault --vault "$VAULT" context --query sensor --output .tmp/agentvault-context.md

if [ -n "$CODEX_SESSIONS" ]; then
    printf '%s\n' "Importing provided Codex sessions ..."
    .venv/bin/agentvault --vault "$VAULT" import-codex "$CODEX_SESSIONS"
fi

printf '\n%s\n' "Quickstart completed."
printf '%s\n' "Try: .venv/bin/agentvault --vault $VAULT search sensor"
printf '%s\n' "Context pack: .tmp/agentvault-context.md"
