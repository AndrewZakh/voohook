# Security Policy

## Supported Versions

voohook is in the migration phase (0.x): only the latest release receives
fixes, including security ones. Once 1.0.0 lands, this table will grow a row.

| Version | Supported          |
| ------- | ------------------ |
| latest  | :white_check_mark: |
| < latest| :x:                |

## Reporting a Vulnerability

**Please do not open a public issue for security problems.**

Report privately via GitHub's
[private vulnerability reporting](../../security/advisories/new)
(Security → Advisories → Report a vulnerability), or contact
[@AndrewZakh](https://github.com/AndrewZakh) directly.

You can expect an acknowledgment within a few days and a candid assessment
after that — this is a small project, not an SLA, but security reports jump
the queue.

## Scope notes

Things that are in scope for this project specifically:

- the hooks run locally with the developer's git credentials — anything that
  lets a crafted repo (config file, branch name, submodule path) execute code
  or exfiltrate data through voohook is a security issue here;
- the `--check` CI validators being bypassable in a way the docs claim is
  impossible;
- config parsing (YAML/regex) crashes or hangs on hostile input.

Out of scope: vulnerabilities in git itself, PyYAML, or the Python runtime —
report those upstream, though we will pin/patch dependencies promptly.
