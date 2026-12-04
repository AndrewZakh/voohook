#!/bin/sh
# Install voohook as git pre-commit and pre-push hooks.
#
# Usage: ./scripts/install.sh [--force] [--uninstall] [repo-path]
# (default: the repository containing the current directory)
#
# Idempotent: re-running over our own hooks replaces them without touching
# the backup; a foreign hook is backed up once (.bak) and the backup is
# never overwritten without --force. --uninstall restores the backup (or
# removes our hook when none exists) and leaves foreign hooks untouched.
#
# pre-commit bumps the version (branch-driven) and verifies the submodule
# pins; pre-push blocks pushes that reference submodule commits missing
# from the submodules' remotes.
#
# Requires the `voohook` command to be on PATH (pip install .).

set -eu

FORCE=0
UNINSTALL=0
REPO_DIR=
for arg in "$@"; do
    case $arg in
        --force) FORCE=1 ;;
        --uninstall) UNINSTALL=1 ;;
        *) REPO_DIR=$arg ;;
    esac
done
REPO_DIR=${REPO_DIR:-$(git rev-parse --show-toplevel)}
REPO_DIR=$(cd "$REPO_DIR" && pwd)

hook_path_of() {
    # --git-path may answer relative to the repository, not to the cwd
    hook_path=$(git -C "$REPO_DIR" rev-parse --git-path "hooks/$1")
    case $hook_path in
        /*) printf '%s\n' "$hook_path" ;;
        *) printf '%s\n' "$REPO_DIR/$hook_path" ;;
    esac
}

is_ours() {
    # every hook we install carries the marker line
    [ -f "$1" ] && grep -q "# installed by voohook" "$1"
}

uninstall_hook() {
    hook_path=$(hook_path_of "$1")
    if [ ! -f "$hook_path" ]; then
        echo "no $1 hook present"
        return 0
    fi
    if ! is_ours "$hook_path"; then
        echo "$1 hook is not ours — left untouched"
        return 0
    fi
    if [ -f "$hook_path.bak" ]; then
        mv "$hook_path.bak" "$hook_path"
        echo "restored the original $1 hook from the backup"
    else
        rm "$hook_path"
        echo "removed our $1 hook (no backup existed)"
    fi
}

FAILED=0

install_hook() {
    hook=$1
    body=$2
    hook_path=$(hook_path_of "$hook")
    if [ -f "$hook_path" ]; then
        if is_ours "$hook_path"; then
            : # updating our own hook — the backup stays exactly as it was
        elif [ -f "$hook_path.bak" ] && [ "$FORCE" -eq 0 ]; then
            echo "install.sh: $hook hook: a foreign hook is present and" \
                "$hook_path.bak already exists;" >&2
            echo "    refusing to overwrite the backup — resolve by hand" \
                "or pass --force" >&2
            FAILED=1
            return 0
        else
            cp "$hook_path" "$hook_path.bak"
            echo "existing $hook hook backed up to $hook_path.bak"
        fi
    fi
    printf '%s\n' "$body" > "$hook_path"
    chmod +x "$hook_path"
    echo "installed $hook hook: $hook_path"
}

if [ "$UNINSTALL" -eq 1 ]; then
    uninstall_hook pre-commit
    uninstall_hook pre-push
else
    # show the executable the hooks will call: IDEs and GUIs often run git
    # with a different PATH than the shell that installed the hooks
    if command -v voohook >/dev/null 2>&1; then
        echo "using voohook at: $(command -v voohook)"
    else
        echo "install.sh: warning: 'voohook' is not on PATH right now —" \
            "the hooks will report this until it is (pip install voohook)" >&2
    fi

    install_hook pre-commit '#!/bin/sh
# installed by voohook
if ! command -v voohook >/dev/null 2>&1; then
    echo "voohook: the '\''voohook'\'' command is not on PATH in this hook'\''s environment" >&2
    echo "    (IDEs and GUIs often run git with a different PATH than the install shell)" >&2
    echo "    fix: run git from a shell where voohook is installed, or pin the" >&2
    echo "    absolute path in this script: exec /path/to/voohook pre-commit \"\$@\"" >&2
    exit 2
fi
exec voohook pre-commit "$@"'

    install_hook pre-push '#!/bin/sh
# installed by voohook; git passes the remote name and URL as $1/$2,
# the pushed refs arrive on stdin
if ! command -v voohook >/dev/null 2>&1; then
    echo "voohook: the '\''voohook'\'' command is not on PATH in this hook'\''s environment" >&2
    echo "    (IDEs and GUIs often run git with a different PATH than the install shell)" >&2
    echo "    fix: run git from a shell where voohook is installed, or pin the" >&2
    echo "    absolute path in this script: exec /path/to/voohook pre-push \"\$@\"" >&2
    exit 2
fi
exec voohook pre-push "$@"'
fi

[ "$FAILED" -eq 0 ] || exit 1
