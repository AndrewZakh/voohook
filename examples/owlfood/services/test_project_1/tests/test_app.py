"""Tests never enter the Docker image — the trigger carves them out
(`bump: ignore`), so a tests-only diff bumps nothing."""


def test_greeting(capsys):
    from services.test_project_1.app import *  # noqa: F401,F403
