"""The `voohook version` subcommand (port of auto-version-hook's CLI).

Everything except argument parsing is inherited from the hook module; the
flags mirror the parent project one-to-one so ported tests and muscle memory
keep working.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Optional

from ..core import git as gittools
from ..core.exitcodes import EXIT_BLOCKED, EXIT_CONFIG_ERROR, EXIT_OK
from ..core.output import prefixed
from .config import AppConfig, ConfigError, load_config
from .flow import mermaid_graph
from .hook import HookError, run_hook
from .versions import VersionError
from .yamlfile import VersionFileError

log = logging.getLogger("voohook")


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", help="path to the YAML config (default: searched in the repo root)")
    parser.add_argument("--repo", default=".", help="path inside the target git repository (default: cwd)")
    parser.add_argument("--branch", help="branch name override (default: the current branch)")
    parser.add_argument("--graph", action="store_true", help="validate the config and print the branch_flow graph as Mermaid")
    parser.add_argument("--version-file", help="override version.file")
    parser.add_argument("--version-key", help="override version.key (yq-style path, e.g. app.build.version)")
    parser.add_argument("--parse-regex", help="override version.parse_regex (named groups, e.g. major/minor/patch)")
    parser.add_argument("--remote", help="override git.remote")
    parser.add_argument("--no-fetch", action="store_true", help="work offline: no ls-remote/fetch, use remote-tracking refs")
    parser.add_argument("--no-stage", action="store_true", help="do not `git add` the version file after changing it")
    parser.add_argument("--on-error", choices=["fail", "warn"], help="override hooks.on_error")
    parser.add_argument("--dry-run", action="store_true", help="only print what would happen")
    parser.add_argument(
        "--check",
        action="store_true",
        help="validator mode for CI: verify the version without changing anything; "
        "exit 1 if the hook would update the file or the branch is unknown "
        "(hooks.on_error=warn is ignored)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print the result as JSON to stdout (human logs stay on stderr); "
        "pairs with --check/--dry-run, exit codes unchanged",
    )


def run(args: argparse.Namespace) -> int:
    if args.graph:
        try:
            cfg = load_config(args.config, repo_root=Path(args.repo).resolve())
        except ConfigError as exc:
            print(prefixed("voohook", str(exc)), file=sys.stderr)
            return EXIT_CONFIG_ERROR
        print(mermaid_graph(cfg.branch_flow))
        return EXIT_OK

    try:
        root = gittools.repo_root(Path(args.repo))
        cfg = load_config(args.config, repo_root=root)
    except (ConfigError, gittools.GitError) as exc:
        if args.json:
            print(json.dumps({"action": "error", "message": str(exc)}, ensure_ascii=False))
            return EXIT_CONFIG_ERROR
        print(prefixed("voohook", str(exc)), file=sys.stderr)
        return EXIT_CONFIG_ERROR
    _apply_overrides(cfg, args)

    try:
        result = run_hook(cfg, repo=root, branch=args.branch, dry_run=args.dry_run or args.check)
    except (HookError, gittools.GitError, VersionError, VersionFileError) as exc:
        if args.json:
            print(json.dumps({"action": "error", "message": str(exc)}, ensure_ascii=False))
            return EXIT_BLOCKED
        if cfg.hooks.on_error == "warn" and not args.check:
            log.warning("voohook: %s (on_error=warn, continuing)", exc)
            return EXIT_OK
        print(prefixed("voohook", str(exc)), file=sys.stderr)
        return EXIT_BLOCKED

    if args.json:
        print(json.dumps(_json_payload(result), ensure_ascii=False, indent=2))
        if args.check:
            return EXIT_BLOCKED if (result.skipped or result.would_change) else EXIT_OK
        return EXIT_OK

    if args.check:
        return _check_result(result, cfg)
    return EXIT_OK


def check_flow(root: Path, config: Optional[str] = None) -> int:
    """The version check without argparse: for the combined `voohook --check`."""
    try:
        cfg = load_config(config, repo_root=root)
    except ConfigError as exc:
        print(prefixed("voohook", str(exc)), file=sys.stderr)
        return EXIT_CONFIG_ERROR
    try:
        result = run_hook(cfg, repo=root, dry_run=True)
    except (HookError, gittools.GitError, VersionError, VersionFileError) as exc:
        print(prefixed("voohook", str(exc)), file=sys.stderr)
        return EXIT_BLOCKED
    return _check_result(result, cfg)


def _check_result(result, cfg: AppConfig) -> int:
    if result.skipped:
        print(
            "voohook: version check failed: branch could not be determined "
            "(detached HEAD or merge in progress); pass --branch",
            file=sys.stderr,
        )
        return EXIT_BLOCKED
    if result.would_change:
        # a domain with no version to write still names the value its
        # MIRRORS must get — that is `local` (the value they sync to), not
        # the target's `base` (issue #108, case 3)
        domain_lines = [
            f"voohook: version check failed: domain {domain.name} must be "
            f"{domain.version if domain.version is not None else domain.local} "
            "(run the pre-commit hook and commit again)"
            for domain in result.domains
            if domain.files
        ]
        if result.version is not None:
            print(
                f"voohook: version check failed: {cfg.version.file} must be "
                f"{result.version} (run the pre-commit hook and commit again)",
                file=sys.stderr,
            )
        elif not domain_lines:
            print(
                f"voohook: version check failed: version_files mirror(s) must be "
                f"{result.reference} (run the pre-commit hook and commit again)",
                file=sys.stderr,
            )
        for line in domain_lines:
            print(line, file=sys.stderr)
        return EXIT_BLOCKED
    log.info("voohook: version check passed")
    return EXIT_OK


def _json_payload(result) -> dict:
    """The stable machine-readable contract for --json (see README)."""
    if result.skipped:
        action = "skipped"
    elif result.changed:
        action = "update"
    elif result.would_change:
        action = "would-update"
    else:
        action = "none"
    return {
        "action": action,
        "branch": result.branch,
        "branch_class": result.branch_class,
        "policy": result.policy,
        "target_branch": result.target_branch,
        "base_version": str(result.base) if result.base is not None else None,
        "version": str(result.version) if result.version is not None else None,
        "mirrors": list(result.mirrors),
        "domains": [
            {
                "name": domain.name,
                "current": str(domain.local) if domain.local is not None else None,
                "next": str(domain.version) if domain.version is not None else None,
                "base_version": str(domain.base) if domain.base is not None else None,
                "bump": domain.bump,
                "selected_by": domain.selected_by,
                "files": list(domain.files),
                "would_change": bool(domain.files),
                # D9: presence-as-signal — only neutral domains carry the flag
                **({"product_neutral": True} if domain.product_neutral else {}),
            }
            for domain in result.domains
        ],
        "changed": bool(result.changed),
        "would_change": bool(result.would_change),
        "dry_run": bool(result.dry_run),
    }


def _apply_overrides(cfg: AppConfig, args: argparse.Namespace) -> None:
    if args.version_file:
        cfg.version.file = args.version_file
    if args.version_key:
        cfg.version.key = args.version_key
    if args.parse_regex:
        cfg.version.parse_regex = args.parse_regex
    if args.remote:
        cfg.git.remote = args.remote
    if args.no_fetch:
        cfg.git.fetch = False
    if args.no_stage:
        cfg.hooks.auto_stage = False
    if args.on_error:
        cfg.hooks.on_error = args.on_error
