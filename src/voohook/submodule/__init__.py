"""Submodule pin enforcement (port of submodule-hook).

Read-only: verifies env.yml pins against the index and the remote,
blocks on divergence, never rewrites anything.
"""
