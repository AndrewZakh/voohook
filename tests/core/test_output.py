"""voohook.core.exitcodes + output — the contract every entry point shares."""

import logging

from voohook.core.exitcodes import EXIT_BLOCKED, EXIT_CONFIG_ERROR, EXIT_OK
from voohook.core.output import configure_logging, prefixed


def test_exit_code_values_are_the_documented_contract() -> None:
    assert (EXIT_OK, EXIT_BLOCKED, EXIT_CONFIG_ERROR) == (0, 1, 2)


def test_logging_levels() -> None:
    configure_logging(quiet=False, verbose=0)
    assert logging.getLogger().level == logging.INFO
    configure_logging(quiet=False, verbose=1)
    assert logging.getLogger().level == logging.DEBUG
    configure_logging(quiet=True, verbose=1)  # -q wins over -v
    assert logging.getLogger().level == logging.WARNING


def test_prefixed() -> None:
    assert prefixed("voohook", "pin check passed") == "voohook: pin check passed"
