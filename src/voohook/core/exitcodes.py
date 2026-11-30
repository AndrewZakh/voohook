"""The exit-code contract shared by every voohook entry point.

0 — fine (warnings allowed);
1 — blocked: the hook would rewrite the file, the pin diverged, the branch
    is unknown, or dangling submodule commits would be pushed;
2 — usage or configuration problems (bad arguments, not a git repository,
    broken config).
"""

EXIT_OK = 0
EXIT_BLOCKED = 1
EXIT_CONFIG_ERROR = 2
