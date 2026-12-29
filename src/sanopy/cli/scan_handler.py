"""Handler for the 'scan' command."""

import asyncio
from pathlib import Path
from typing import Literal

from click.exceptions import Exit as ClickExit
from rich.markup import escape
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
)

from sanopy.cli.report import ScanReporter
from sanopy.cli.selection import (
    format_install_hint,
    parse_linter_names,
    resolve_active_linters,
)
from sanopy.cli.ui import console, err_console
from sanopy.config import Config
from sanopy.linters import LINTER_MAP, BaseLinter, Engine
from sanopy.linters.result import LinterResult


def preflight(only: str | None, skip: str | None) -> tuple[Config, list[str]]:
    """Validate the environment once before any target is scanned.

    Both checks are per-run rather than per-target, so a multi-target
    scan reports a problem once instead of once per target. Diagnostics
    go to stderr to keep machine-mode stdout a valid JSON document.

    Args:
        only: Optional comma-separated linter names to run exclusively.
        skip: Optional comma-separated linter names to exclude.

    Returns:
        The loaded config and the ordered list of active linter names.

    Raises:
        ClickExit: With code 2 when the config is missing or unreadable,
            when the filters select no linters at all, or when an active
            linter is not installed.
    """
    if not Config.exists():
        err_console.print(
            "[yellow]No .sanopy.toml found.[/yellow] "
            "Run [bold]sanopy init[/bold] to set up sanopy first."
        )
        raise ClickExit(2)

    try:
        config = Config.load()
    except (FileNotFoundError, ValueError, OSError) as exc:
        err_console.print(f"[red]{escape(str(exc))}[/red]")
        raise ClickExit(2) from exc

    active_linters = resolve_active_linters(config, only, skip)
    if not active_linters:
        _report_no_linters_selected(config, only, skip)

    missing = [
        name for name in active_linters if not LINTER_MAP[name].is_available()
    ]
    if missing:
        hint = format_install_hint(
            [LINTER_MAP[name].package_name for name in missing]
        )
        err_console.print(
            f"[red]Missing linters:[/red] {', '.join(missing)}\n"
            f"[dim]Install with: {escape(hint)}[/dim]"
        )
        raise ClickExit(2)

    return config, active_linters


def _report_no_linters_selected(
    config: Config, only: str | None, skip: str | None
) -> None:
    """Fail when the filters leave nothing to run.

    Running zero linters otherwise reports "No issues found" and exits 0,
    so a typo like ``--only rufff`` looks exactly like a clean scan.

    Raises:
        ClickExit: Always, with code 2.
    """
    requested = parse_linter_names(
        only, config.only_linters
    ) + parse_linter_names(skip, config.skip_linters)
    unknown = sorted({n for n in requested if n not in LINTER_MAP})

    lines = ["[red]No linters selected.[/red]"]
    if unknown:
        lines.append(
            f"[dim]Unknown linter name(s): {', '.join(unknown)}[/dim]"
        )
    lines.append(f"[dim]Available: {', '.join(sorted(LINTER_MAP))}[/dim]")
    err_console.print("\n".join(lines))
    raise ClickExit(2)


async def handle_scan(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    target: Path,
    config: Config,
    active_linters: list[str],
    output: Path | None,
    output_mode: Literal["machine", "human"] = "machine",
    human_readable: bool = False,
    semaphore: asyncio.Semaphore | None = None,
) -> tuple[int, str | None]:
    """Run all active linters on a target path and write results to JSON.

    Linters are executed in parallel. Progress is rendered in the terminal.
    When no issues are found, a success message is printed and no file is
    written.

    Args:
        target: The file or directory to scan.
        config: The configuration resolved by ``preflight``.
        active_linters: The linter names resolved by ``preflight``.
        output: Optional path to a JSON file where results will be saved.
        output_mode: Controls whether terminal output is machine-only JSON
            or human-focused progress and summaries.
        human_readable: When ``True``, also writes a markdown report to
            ``linting-report-<target>.md``.
        semaphore: Optional shared semaphore limiting concurrent linter
            subprocesses across multiple targets.

    Returns:
        A tuple of the number of findings for the target and the serialized
        JSON document for machine stdout output, or ``None`` when the output
        is written to a file instead.
    """
    if output_mode == "human":
        console.print(f"[bold blue]Scanning {target}...[/bold blue]")

    # Use the linter mapping to instantiate the active linters
    engine = Engine(
        linters=[_build_linter(name, config) for name in active_linters]
    )
    results = await _run_linters(
        engine, target, active_linters, output_mode, semaphore
    )

    # Logical Sort: by file then line
    results.sort(key=lambda r: (str(r.file_path), r.line_start))

    reporter = ScanReporter(results, target, output, active_linters)
    stdout_json = _render_scan_output(
        reporter=reporter,
        output_mode=output_mode,
        human_readable=human_readable,
    )

    return len(results), stdout_json


async def _run_linters(
    engine: Engine,
    target: Path,
    active_linters: list[str],
    output_mode: Literal["machine", "human"],
    semaphore: asyncio.Semaphore | None = None,
) -> list[LinterResult]:
    """Run linters with optional human-mode progress rendering."""
    if output_mode != "human":
        return await engine.run_all(target, semaphore=semaphore)

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        task_id = progress.add_task(
            "[cyan]Running linters...", total=len(active_linters)
        )

        def progress_cb() -> None:
            progress.update(task_id, advance=1)

        return await engine.run_all(
            target, progress_callback=progress_cb, semaphore=semaphore
        )


def _render_scan_output(
    *,
    reporter: "ScanReporter",
    output_mode: Literal["machine", "human"],
    human_readable: bool,
) -> str | None:
    """Render scan output according to machine/human mode settings.

    Returns:
        The serialized JSON document when machine output goes to stdout,
        otherwise ``None`` (output was written to a file or not emitted).
    """
    if output_mode == "human" and not reporter.results:
        console.print("[bold green]No issues found! 🎉[/bold green]")

    announce = output_mode == "human"

    if announce and reporter.results:
        reporter.write_summary_report()
    if reporter.output:
        reporter.write_json_report(announce=announce)
    if human_readable:
        reporter.write_human_readable_report(announce=announce)
    if announce:
        reporter.print_fix_hint()
        return None
    return reporter.serialize_stdout()


def _build_linter(name: str, config: Config) -> BaseLinter:
    """Instantiate a linter from the active configuration.

    Args:
        name: Lowercase linter name from the active linter list.
        config: The loaded configuration.

    Returns:
        A configured linter instance.
    """
    return LINTER_MAP[name].from_config(config)
