"""scripts/install.sh: both hooks, from any cwd, with a backup.

The installer is idempotent: it recognizes its own hooks (the marker line),
never overwrites the original backup without --force, and --uninstall
restores what was there before. The scenarios come verbatim from the
external review (P0: re-install must not clobber the user's hook).

POSIX only: the script is a shell installer (executed via its shebang).
On Windows the install story is pip + the pre-commit framework — the
platform-neutral surface (infra/7 triage)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="install.sh is the POSIX installer"
)

SCRIPTS = Path(__file__).resolve().parent.parent.parent / "scripts"
USER_HOOK = "#!/bin/sh\necho old hook\n"
OTHER_BACKUP = "#!/bin/sh\necho the real original\n"


def run_install(repo, *flags, check=True):
    return subprocess.run(
        [str(SCRIPTS / "install.sh"), *flags, str(repo.work)],
        cwd=repo.work,
        check=check,
        capture_output=True,
        text=True,
    )


def hook_path(repo, name):
    return repo.work / ".git" / "hooks" / name


def test_install_sh_installs_both_hooks_from_foreign_cwd(repo, tmp_path):
    subprocess.run(
        [str(SCRIPTS / "install.sh"), str(repo.work)],
        cwd=tmp_path,  # not the repository: hook paths must not depend on the cwd
        check=True,
        capture_output=True,
        text=True,
    )
    hooks = repo.work / ".git" / "hooks"
    expected = {
        "pre-commit": 'exec voohook pre-commit "$@"',
        "pre-push": 'exec voohook pre-push "$@"',
    }
    for hook, marker in expected.items():
        path = hooks / hook
        assert marker in path.read_text(encoding="utf-8")
        assert os.access(path, os.X_OK)


def test_install_sh_backs_up_existing_hooks(repo, tmp_path):
    existing = hook_path(repo, "pre-commit")
    existing.write_text(USER_HOOK, encoding="utf-8")
    subprocess.run(
        [str(SCRIPTS / "install.sh"), str(repo.work)],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    assert hook_path(repo, "pre-commit.bak").read_text(encoding="utf-8") == USER_HOOK


def test_reinstall_does_not_clobber_the_original_backup(repo):
    # the review's P0 scenario: a user hook, install, RE-install — the
    # backup must still be the user's original, not our own first install
    hook_path(repo, "pre-commit").write_text(USER_HOOK, encoding="utf-8")
    run_install(repo)
    run_install(repo)  # the hook is ours now; the backup must not move
    assert hook_path(repo, "pre-commit.bak").read_text(encoding="utf-8") == USER_HOOK
    assert "# installed by voohook" in hook_path(repo, "pre-commit").read_text(
        encoding="utf-8"
    )


def test_foreign_hook_with_existing_backup_refuses_then_forces(repo):
    hook_path(repo, "pre-commit").write_text(USER_HOOK, encoding="utf-8")
    hook_path(repo, "pre-commit.bak").write_text(OTHER_BACKUP, encoding="utf-8")

    refused = run_install(repo, check=False)
    assert refused.returncode == 1
    # nothing moved: the foreign hook stays, the backup stays
    assert hook_path(repo, "pre-commit").read_text(encoding="utf-8") == USER_HOOK
    assert hook_path(repo, "pre-commit.bak").read_text(encoding="utf-8") == OTHER_BACKUP

    forced = run_install(repo, "--force")
    assert forced.returncode == 0
    assert "# installed by voohook" in hook_path(repo, "pre-commit").read_text(
        encoding="utf-8"
    )
    # --force is the explicit decision: the backup now holds the foreign hook
    assert hook_path(repo, "pre-commit.bak").read_text(encoding="utf-8") == USER_HOOK


def test_uninstall_restores_the_backup(repo):
    hook_path(repo, "pre-commit").write_text(USER_HOOK, encoding="utf-8")
    run_install(repo)
    run_install(repo, "--uninstall")
    assert hook_path(repo, "pre-commit").read_text(encoding="utf-8") == USER_HOOK
    assert not hook_path(repo, "pre-commit.bak").exists()
    assert not hook_path(repo, "pre-push").exists()


def test_uninstall_removes_our_hook_without_a_backup(repo):
    run_install(repo)
    run_install(repo, "--uninstall")
    assert not hook_path(repo, "pre-commit").exists()
    assert not hook_path(repo, "pre-push").exists()


def test_uninstall_leaves_foreign_hooks_untouched(repo):
    hook_path(repo, "pre-commit").write_text(USER_HOOK, encoding="utf-8")
    run_install(repo, "--uninstall")
    assert hook_path(repo, "pre-commit").read_text(encoding="utf-8") == USER_HOOK


def test_hooks_diagnose_missing_voohook(repo):
    # the IDE reality: git runs the hook with a PATH that lacks voohook —
    # a readable diagnosis (exit 2), not a bare "command not found"
    run_install(repo)
    proc = subprocess.run(
        [str(hook_path(repo, "pre-commit"))],
        env={"PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 2
    assert "not on PATH" in proc.stderr
    assert "absolute path" in proc.stderr  # the fix is spelled out


def test_install_prints_the_resolved_executable(repo, tmp_path):
    # hermetic (issue #111): the installer prints the line when
    # `command -v voohook` resolves — so give it a voohook to resolve, in a
    # PATH built here. Inheriting the caller's PATH made the test depend on
    # the launching shell (green in a maintainer's venv, red in a bare `sh`).
    shim_dir = tmp_path / "shim-bin"
    shim_dir.mkdir()
    shim = shim_dir / "voohook"
    shim.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    shim.chmod(0o755)
    proc = subprocess.run(
        [str(SCRIPTS / "install.sh"), str(repo.work)],
        env={"PATH": f"{shim_dir}{os.pathsep}/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert f"using voohook at: {shim}" in proc.stdout
