#!/bin/sh
# Development hooks for this repository itself, pinned to this checkout's
# virtualenv: voohook runs from the working tree (pip install -e .), so hook
# edits are live immediately, and the hooks keep working in shells where
# .venv is not activated.
#
#     python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
#     ./scripts/install-dev-hooks.sh

set -eu

REPO_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
VENV=$REPO_DIR/.venv

if [ ! -x "$VENV/bin/voohook" ]; then
    echo "no $VENV/bin/voohook — run: python3 -m venv .venv && .venv/bin/pip install -e ." >&2
    exit 1
fi

install_hook() {
    hook=$1
    body=$2
    # --git-path may answer relative to the repository, not to the cwd
    hook_path=$(git -C "$REPO_DIR" rev-parse --git-path "hooks/$hook")
    case $hook_path in
        /*) ;;
        *) hook_path="$REPO_DIR/$hook_path" ;;
    esac
    if [ -f "$hook_path" ]; then
        cp "$hook_path" "$hook_path.bak"
        echo "existing $hook hook backed up to $hook_path.bak"
    fi
    printf '%s\n' "$body" > "$hook_path"
    chmod +x "$hook_path"
    echo "installed $hook hook: $hook_path"
}

install_hook pre-commit "#!/bin/sh
# installed by voohook (dev): pinned to this checkout's virtualenv
exec \"$VENV/bin/voohook\" pre-commit \"\$@\""

install_hook pre-push "#!/bin/sh
# installed by voohook (dev): pinned to this checkout's virtualenv; git
# passes the remote name and URL as \$1/\$2, the pushed refs arrive on stdin
exec \"$VENV/bin/voohook\" pre-push \"\$@\""
