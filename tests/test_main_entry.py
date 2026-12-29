"""Tests for the ``python -m sanopy`` entry point."""

import runpy

from sanopy.cli import cli as cli_module


def test_python_m_sanopy_invokes_cli_main(mocker) -> None:
    """Running the package as a module hands control to the CLI."""
    main = mocker.patch.object(cli_module, "main")

    runpy.run_module("sanopy.__main__", run_name="__main__")

    main.assert_called_once_with()
