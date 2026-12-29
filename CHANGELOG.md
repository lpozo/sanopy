# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.0] - 2026-12-29

### Added

- Added `.github/workflows/sanopy-scan.yml`, which installs the latest published Sanopy from PyPI and scans `src` and `tests` on pull requests and manual dispatch, excluding the dependency-audit linters `safety` and `pip-audit`.
- Added `CONTRIBUTING.md` with the development setup, check commands, CI mapping, Git Flow, and release process. The Git Flow and command sections moved out of `AGENTS.md`.
- The `PR Checks` workflow now enforces 100% line coverage, and runs mypy, pyright, a radon complexity gate (fails on any rank C or worse), and a self-scan of the branch.
- `sanopy init` prints `Target environment: <interpreter>` before it installs linters, so the install destination is visible.
- Enabled ruff's security (`S`) rules.

### Changed

- Linters are registered explicitly in `LINTER_MAP` (`src/sanopy/linters/__init__.py`) instead of being discovered by scanning the package. A broken linter module now raises its import error rather than disappearing from every scan. Run order is unchanged.
- `ScanReporter` moved from `sanopy.cli.scan_handler` to `sanopy.cli.report`.

### Removed

- Removed the unused `ProjectScanner`, `ProjectSummary`, `SymbolInfo`, and `SourceAnalyzer.extract_symbols` from `sanopy.linters.context`. Nothing in the scan path called them.

## [0.3.1] - 2026-11-25

### Added

- Added `docs/architecture.md`, a compact module/data-flow map for contributors and coding agents.

### Changed

- Semantic context extraction now parses each file once per linter parse and reuses a precomputed line-to-block index, instead of walking the AST once per finding. `get_linter_context` accepts an optional `cache` argument, and every context-using linter passes its per-parse `ContentCache`. In a local microbenchmark, 600 Ruff findings dropped from ~2.25s to ~0.007s.

## [0.3.0] - 2026-11-25

### Fixed

- `Config.save()` now writes the config file atomically: the TOML content is written to a temporary file in the destination directory and renamed over the target. A crash mid-write no longer leaves a truncated or half-written `.sanopy.toml` behind.
- `Config.save()` no longer silently tightens the permissions of the file it writes. `tempfile.mkstemp` creates files with mode `0600`; the atomic write now preserves the existing target's mode, or applies the process umask for a newly created config, matching what a plain write would have produced.
- When scanning multiple targets, the merged JSON document now sets `run.active_linters` to the union of every target's active linters (in order, deduplicated) instead of taking the first target's list, and `run.finding_count` is the sum across targets.
- `Config.load()` no longer masks OS-level read failures (permission denied, disk errors, a path pointing at a directory) as a generic `ValueError("Invalid configuration ...")`. These now propagate as their native `OSError`, so callers can distinguish "your file is unreadable" from "your file is invalid TOML". `sanopy scan` reports an unreadable config as an error (exit 2) and `sanopy init` flags it with the overwrite warning.
- Bundled native config files (pylint/bandit/ruff) are now materialized into a fresh, unique temporary directory per call instead of a single shared, never-cleaned-up path under `$TMPDIR/sanopy/configs/`. Concurrent scans no longer race on the same file, and the temporary directories are removed once a scan run completes so they no longer accumulate in `$TMPDIR`.
- Each linter now removes only the temporary config directories it created, instead of a scan-wide cleanup. Previously one target's cleanup could delete a config file a concurrently running target's linter was still reading.

### Changed

- `sanopy.linters.SymbolInfo.kind` is now typed as `Literal["class", "function"]` instead of a bare `str`, so static analyzers can catch invalid symbol kinds.
- Each linter now reads the source file once per file and reuses that content for every finding in it, instead of re-reading and AST-parsing the file once per finding. `get_linter_context`, `SourceAnalyzer.find_context_bounds`, and `SnippetProvider.extract` accept an optional `content` argument; the per-finding read (and its fallback path) is skipped when callers supply it. An explicit `content=None` means "already known unreadable", so failed reads are cached and not retried.
- `sanopy.linters` no longer injects individual linter classes into the package namespace via `globals()`. The package now exports only `LINTER_MAP`, `BaseLinter`, `Engine`, and `LinterResult`, so static analysis (mypy/pyright/IDE) can resolve these names. Individual linter classes remain importable from their own modules (e.g. `from sanopy.linters.ruff import RuffLinter`).
- Linter findings now carry the linter's native `raw_severity` (Bandit severity, MyPy error/warning/note, Pyright severity, Semgrep severity normalized to lowercase, Safety severity, Pylint category), and `normalized_severity` maps that into one of `error`/`warning`/`info`. Pylint's native `type` field is preferred over the message-id prefix fallback. Previously `raw_severity` was always null and every security/type-linter finding was bucketed as `error`, so a Bandit LOW finding was indistinguishable from a HIGH one. `schema_version` stays `1.0.0` — only the values of existing fields changed, not the structure.
- A multi-target scan now shares a semaphore that caps the number of linter subprocesses running at once (default 10), so 3 targets × 10 linters no longer spawns 30 simultaneous subprocesses. Total linter work is unchanged; the cap only bounds peak concurrency to avoid resource exhaustion.

## [0.2.2] - 2026-09-01

### Changed

- Linter instantiation now goes through a new `from_config` classmethod on `BaseLinter`, replacing the name-based special-casing of Safety and pip-audit in the scan handler. Adding a config-dependent linter no longer requires touching the handler.

### Fixed

- pip-audit's vulnerability suppression set is now built once per scan instead of once per finding, speeding up scans of projects with many dependencies.
- Safety and pip-audit now forward `config` to `BaseLinter`, so config-dependent logic no longer sees `None` for these two linters.
- A linter task that raises now logs the linter name, exception type, and a full traceback to stderr (via the `logging` module) instead of a bare message, making failures debuggable in a multi-linter scan.
- A linter that exits non-zero but reports no findings is now flagged as a likely failure on stderr, instead of silently producing a spuriously clean scan. Linters that exit non-zero because they *found* issues are unaffected.
- A linter subprocess that hangs is now killed after a configurable timeout (default 120s) and reported as a `LinterTimeoutError` instead of blocking the scan indefinitely.
- `pyproject.toml` is now parsed (via `tomllib`) when deciding whether it contains a `[tool.<linter>]` section, instead of a plain-text substring match that could be fooled by comments or string literals.
- Test-code detection (`is_test_path`) now matches exact path components instead of searching for a `tests/` substring in the absolute path, so a project merely living under a directory named `tests` is no longer misclassified as test code.
- `LinterResult.from_dict` validates mandatory field types, raising `TypeError` on mis-typed input instead of silently reconstructing a broken result (missing fields still raise `KeyError`).

## [0.2.1] - 2026-08-26

### Fixed

- CI: configure git identity before creating release tag.
- CI: add `workflow_dispatch` trigger for manual publish.

## [0.2.0] - 2026-08-26

### Added

- Linter dependencies are now optional extras (`pip install 'sanopy[ruff]'`, `'sanopy[all]'`, etc.) — core install is lightweight, linters are installed on-demand via `sanopy init`.
- `sanopy init` installs any selected linter that is not yet available, into the environment Sanopy runs from. The interactive flow prompts first; the non-interactive flow installs directly. Exits `2` if an installation fails, and reports the installer's own output so failures are diagnosable.
- `sanopy init --no-install` writes the configuration without touching the environment, for pipelines that manage dependencies themselves.
- `sanopy scan` exits with code 2 and an extras-based install hint when a required linter is not installed.
- `sanopy scan` exits with code 2 when the `--only`/`--skip` filters select no linters at all, naming any unrecognised linter names. Previously a typo like `--only rufff` ran nothing, printed "No issues found" and exited 0.
- `sanopy scan` without a `.sanopy.toml` config exits with code 2 and tells the user to run `sanopy init` first.
- `Config.defaults()` is now public, replacing the private `_defaults_with_materialized_sections()`.
- README sections documenting the exit-code contract, how Sanopy locates linters, `--only`/`--skip` precedence, and troubleshooting for each error message.
- `sanopy scan --help` now states the exit codes and that diagnostics go to stderr.

### Changed

- `sanopy scan` no longer auto-creates `.sanopy.toml` or redirects to the init wizard — the user must run `sanopy init` explicitly.
- Linter availability is now determined by how the linter is actually invoked: the console script on `PATH`, else the console script beside Sanopy's own interpreter, else `python -m <module>` in that interpreter. A linter installed in a non-activated virtualenv, or via `pipx`/`uv tool`, is no longer misreported as missing — including console-script-only linters such as Semgrep.
- Linters are invoked directly rather than through `uv run`, so the version that runs is the one Sanopy resolved.
- All diagnostics (missing config, missing linters, linter crashes, scan failures) now go to **stderr**. Previously they were written to stdout, which corrupted the JSON document in the default machine output mode.
- Config and linter checks run once per invocation instead of once per target, so a multi-target scan no longer repeats the same error message.
- A failing scan now reports the underlying error instead of exiting `2` silently.

### Fixed

- `sanopy init` no longer silently discards an invalid `.sanopy.toml`; it warns before overwriting it.
- Blank or separator-only `--only`/`--skip` values (`--only "  "`, `--only ,`) are treated as absent rather than parsed into an empty linter name, which had silently selected no linters.
- `DEFAULT_IGNORED_CVES` no longer carries suppressions specific to Sanopy's own environment. Because `init` seeds these defaults into every user's `.sanopy.toml`, they had been hiding those CVEs from unrelated projects.

## [0.1.0] - 2026-08-25

### Added

- Initial project structure with async linter orchestration.
- Support for Ruff, Pylint, Bandit, MyPy, Pyright, Semgrep, Vulture, Radon, and Safety.
- Support for pip-audit, a dependency vulnerability scanner for Python environments.
- Configurable pip-audit suppressions via the `[pip-audit] ignore_vulns` setting in `.sanopy.toml`.
- Bundled linter defaults (pylint, bandit, ruff) moved to `[linters.<name>]` sections in `.sanopy.toml`; suppression and linter defaults materialize at init/reset.
- Interactive onboarding wizard (`sanopy init`) for default linter selection.
- Standardized `LinterResult` model for unified issue representation.
- Semantic context extraction (function/class boundaries) for richer scan output.
- `--human-readable` (`-r`) flag for `sanopy scan` to generate a Markdown report.
- GitHub Actions CI/CD with PyPI Trusted Publishing support.
- Zero-config operation: bundled best-practice configurations for Ruff, Pylint, and Bandit are applied automatically when no local config is found.
- Context-aware configuration: production and test code receive separate rule sets automatically based on the target path.
- Linter command execution abstracted to support both `uv` and system Python environments.
- CLI modularized into dedicated command handlers (`scan_handler`, `init_handler`).
- Configuration management backed by TOML, with `sanopy init` for interactive setup.
- Improved CLI help text for all commands and options.
- Google-style docstrings across the entire codebase.
- `Attributes:` sections in all dataclass docstrings.
- Configuration discovery validates `[tool.<linter>]` sections in `pyproject.toml` to correctly detect local configs.
- Ruff test glob set to `tests/**/*.py` for broader rule matching in test files.
- Multi-target `scan` runs now emit a single valid JSON document, merging per-target results.
- Comprehensive parametrized test suite covering linter output parsing for all supported linters.

### Changed

- Configurable Safety CVE suppressions via the `[safety] ignore_cves` setting in `.sanopy.toml`, replacing the hardcoded suppression in the Safety linter.
- Upgraded transitive dependencies (`cryptography`, `joserfc`, `nltk`) to clear Safety CVE findings.
- Added CI, version, tooling, and license badges to the README.

### Fixed

- Config status messages now use rich output on stderr, keeping machine JSON output on stdout clean.
- Hardened linter result parsing against null or malformed JSON lists.
- Pyright `reportUnsupportedDunderAll` warning for the dynamic `__all__` export in the linters package.
- Removed the leftover `sanopy.toml` file left behind by the app rename.
- Corrected the `-r`/`--human-readable` help text to match the actual report filename (`linting-report-<target>.md`).
- Translated leftover non-English CLI docstrings and comments to English.
