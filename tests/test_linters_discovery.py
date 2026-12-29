"""Tests for the explicit linter registry in sanopy.linters."""

import importlib
import pkgutil

import sanopy.linters as linters_pkg
from sanopy.linters import LINTER_MAP, BaseLinter

KNOWN_LINTER_NAMES = {
    "bandit",
    "mypy",
    "pip-audit",
    "pylint",
    "pyright",
    "radon",
    "ruff",
    "safety",
    "semgrep",
    "vulture",
}

# Modules in the package that are infrastructure, not linter adapters.
NON_LINTER_MODULES = {
    "base",
    "engine",
    "result",
    "context",
    "config_discovery",
}


def test_registry_contains_exactly_the_shipped_linters() -> None:
    """The public map contains exactly the shipped linters."""
    assert set(LINTER_MAP) == KNOWN_LINTER_NAMES
    assert all(issubclass(cls, BaseLinter) for cls in LINTER_MAP.values())


def test_registry_order_is_alphabetical() -> None:
    """Resolved run order is stable and alphabetical by linter name."""
    assert list(LINTER_MAP) == sorted(LINTER_MAP)


def test_every_linter_module_is_registered() -> None:
    """A linter module that is not in LINTER_MAP fails the suite.

    Registration is explicit, so forgetting an entry would otherwise
    silently drop the linter from every scan.
    """
    registered = set(LINTER_MAP.values())
    for info in pkgutil.iter_modules(linters_pkg.__path__):
        if info.ispkg or info.name in NON_LINTER_MODULES:
            continue
        module = importlib.import_module(f"sanopy.linters.{info.name}")
        for attr in vars(module).values():
            if (
                isinstance(attr, type)
                and issubclass(attr, BaseLinter)
                and attr is not BaseLinter
                and attr.__module__ == module.__name__
            ):
                assert attr in registered, (
                    f"{attr.__name__} in sanopy.linters.{info.name} "
                    "is not registered in LINTER_MAP"
                )


def test_package_exports_only_public_names() -> None:
    """__all__ is the documented public API; linter classes stay out."""
    assert linters_pkg.__all__ == [
        "BaseLinter",
        "Engine",
        "LinterResult",
        "LINTER_MAP",
    ]
    for name in (
        "RuffLinter",
        "PylintLinter",
        "BanditLinter",
        "MyPyLinter",
        "PyrightLinter",
        "SemgrepLinter",
        "VultureLinter",
        "RadonLinter",
        "SafetyLinter",
        "PipAuditLinter",
    ):
        assert name not in linters_pkg.__all__
