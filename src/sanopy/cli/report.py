"""Human and machine-readable reporting for scan results."""

import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from rich.table import Table

from sanopy.cli.ui import console
from sanopy.linters.result import LinterResult

_RAW_TO_SEVERITY_BUCKET = {
    "error": "error",
    "fatal": "error",
    "critical": "error",
    "high": "error",
    "warning": "warning",
    "medium": "warning",
    "info": "info",
    "note": "info",
    "low": "info",
    "hint": "info",
    "convention": "info",
    "refactor": "info",
}

_ERROR_DEFAULT_LINTERS = {
    "bandit",
    "pip-audit",
    "safety",
    "semgrep",
    "mypy",
    "pyright",
}


class ScanReporter:
    """Encapsulate scan reporting for console and file outputs."""

    def __init__(
        self,
        results: list[LinterResult],
        target: Path,
        output: Path | None,
        active_linters: list[str],
    ) -> None:
        """Initialize reporter with scan results and output paths.

        Args:
            results: Sorted linter results.
            target: The scanned file or directory.
            output: Optional path to the JSON results file.
            active_linters: Linters executed for this scan target.
        """
        self.results = results
        self.target = target
        self.output = output
        self.active_linters = active_linters

    def _serialize_results(self) -> str:
        """Return deterministic JSON serialization for scan results."""
        return json.dumps(self._build_payload(), indent=2)

    def _build_payload(self) -> dict[str, object]:
        """Build the versioned machine-readable schema envelope."""
        return {
            "schema_version": "1.0.0",
            "run": {
                "target": str(self.target),
                "generated_at": datetime.now(UTC).isoformat(),
                "active_linters": self.active_linters,
                "finding_count": len(self.results),
            },
            "findings": [self._to_finding(result) for result in self.results],
        }

    def _to_finding(self, result: LinterResult) -> dict[str, object]:
        """Map a linter result to the stable machine finding shape."""
        result_data = result.to_dict()
        return {
            "id": self._build_finding_id(result),
            "message": result_data["message"],
            "linter": {
                "name": result_data["linter_name"],
                "rule_id": result_data["error_code"],
                "raw_severity": result_data.get("raw_severity"),
                "normalized_severity": self._normalize_severity(result),
            },
            "location": {
                "path": result_data["file_path"],
                "start": {
                    "line": result_data["line_start"],
                    "column": result_data["col_start"],
                },
                "end": {
                    "line": result_data["line_end"],
                    "column": result_data["col_end"],
                },
            },
            "context": {
                "snippet": result_data["snippet_context"],
                "snippet_start_line": result_data["snippet_start_line"],
                "semantic": result_data["semantic_context"],
            },
        }

    def _build_finding_id(self, result: LinterResult) -> str:
        """Create a deterministic finding ID for cross-run tracking."""
        digest_input = "|".join(
            [
                str(result.file_path),
                str(result.line_start),
                str(result.line_end),
                str(result.col_start),
                str(result.col_end),
                result.linter_name,
                result.error_code,
                result.message,
            ]
        )
        return hashlib.sha256(digest_input.encode("utf-8")).hexdigest()[:16]

    def _normalize_severity(self, result: LinterResult) -> str:
        """Normalize a linter severity into error/warning/info buckets.

        A recognized ``raw_severity`` wins. Otherwise the bucket is
        inferred from the linter name (security/type linters default to
        error) and finally from the error-code prefix.
        """
        raw = str(result.raw_severity).lower() if result.raw_severity else ""
        bucket = _RAW_TO_SEVERITY_BUCKET.get(raw)
        if bucket is not None:
            return bucket

        linter = result.linter_name.lower()
        code = result.error_code.upper()

        if linter in _ERROR_DEFAULT_LINTERS or code.startswith(
            ("E", "F", "B")
        ):
            return "error"
        if code.startswith(("W", "C", "R")):
            return "warning"
        return "info"

    def write_json_report(self, *, announce: bool = True) -> None:
        """Write scan results as deterministic JSON output."""
        if not self.output:
            return
        self.output.write_text(self._serialize_results(), encoding="utf-8")
        if announce:
            console.print(
                f"\n[bold green]Results saved to {self.output}[/bold green]"
            )

    def serialize_stdout(self) -> str:
        """Return the JSON document emitted for machine stdout output."""
        return self._serialize_results()

    def get_human_readable_path(self) -> Path:
        """Return the markdown report path for the current scan target."""
        target_name = (
            self.target.stem if self.target.is_file() else self.target.name
        )
        report_name = f"linting-report-{target_name}.md"
        base = self.output.parent if self.output else Path()
        return base / report_name

    def write_human_readable_report(self, *, announce: bool = True) -> None:
        """Write a markdown report for human-readable sharing."""
        report_markdown = self._build_markdown_report()
        path = self.get_human_readable_path()
        path.write_text(report_markdown, encoding="utf-8")
        if announce:
            console.print(
                "[bold green]Human-readable report saved to "
                f"{path}[/bold green]"
            )

    def _build_markdown_report(self) -> str:
        """Build a markdown linting report from the current scan results."""
        counts: Counter[str] = Counter(r.linter_name for r in self.results)
        lines: list[str] = [
            "# Linting Report",
            "",
            f"- Target: `{self.target}`",
            f"- Total issues: **{len(self.results)}**",
            "",
            "## Summary",
            "",
            "| Linter | Issues |",
            "| --- | ---: |",
        ]

        if counts:
            for linter, count in sorted(counts.items()):
                lines.append(f"| {linter} | {count} |")
        else:
            lines.append("| None | 0 |")

        lines.extend(["", "## Findings", ""])

        if not self.results:
            lines.append("No issues found.")
            lines.append("")
            return "\n".join(lines)

        for idx, result in enumerate(self.results, start=1):
            location = f"{result.file_path}:{result.line_start}"
            if result.col_start is not None:
                location += f":{result.col_start}"

            lines.extend(
                [
                    f"### {idx}. {result.linter_name} [{result.error_code}]",
                    "",
                    f"- Location: `{location}`",
                    f"- Message: {result.message}",
                ]
            )

            if result.snippet_context:
                lines.extend(["", "```python", result.snippet_context, "```"])

            lines.append("")

        return "\n".join(lines)

    def print_fix_hint(self) -> None:
        """Print the next-step hint after a scan."""
        console.print(
            "[dim]Use the JSON output to review findings or feed other "
            "automation.[/dim]"
        )

    def write_summary_report(self) -> None:
        """Print a findings summary table."""
        counts: Counter[str] = Counter(r.linter_name for r in self.results)

        table = Table(
            title=f"[bold red]Findings Summary for {self.target}[/bold red]"
        )
        table.add_column("Linter", style="cyan", no_wrap=True)
        table.add_column("Issues Found", justify="right", style="magenta")

        for linter, count in sorted(counts.items()):
            table.add_row(linter, str(count))

        console.print(table)
