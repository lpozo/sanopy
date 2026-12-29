"""Linter registry and public exports for the linters package.

Every linter is registered explicitly in ``LINTER_MAP``. A linter module
that is not listed here is never run, and the test suite fails if a
linter module exists without an entry (see ``tests/test_linters_discovery``).
"""

from sanopy.linters.bandit import BanditLinter
from sanopy.linters.base import BaseLinter
from sanopy.linters.engine import Engine
from sanopy.linters.mypy import MyPyLinter
from sanopy.linters.pip_audit import PipAuditLinter
from sanopy.linters.pylint import PylintLinter
from sanopy.linters.pyright import PyrightLinter
from sanopy.linters.radon import RadonLinter
from sanopy.linters.result import LinterResult
from sanopy.linters.ruff import RuffLinter
from sanopy.linters.safety import SafetyLinter
from sanopy.linters.semgrep import SemgrepLinter
from sanopy.linters.vulture import VultureLinter

_LINTER_CLASSES: tuple[type[BaseLinter], ...] = (
    BanditLinter,
    MyPyLinter,
    PipAuditLinter,
    PylintLinter,
    PyrightLinter,
    RadonLinter,
    RuffLinter,
    SafetyLinter,
    SemgrepLinter,
    VultureLinter,
)

# Keyed by lowercase linter name. Order is the resolved run order.
LINTER_MAP: dict[str, type[BaseLinter]] = {
    cls.name.lower(): cls for cls in _LINTER_CLASSES
}

__all__ = ["BaseLinter", "Engine", "LinterResult", "LINTER_MAP"]
