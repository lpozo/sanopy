# Contributing

Thanks for helping improve Sanopy. This file covers the day-to-day workflow. Repo conventions and architecture rules for code changes are in [AGENTS.md](AGENTS.md).

## Development setup and checks

All commands run through `uv run`. The `PR Checks` workflow runs ruff (lint and format), the test suite with a 100% coverage gate, mypy, pyright, a radon complexity gate, and a self-scan of this branch. The separate `Sanopy Self-Scan` workflow scans with the latest published Sanopy from PyPI. The full dependency audit (`safety`, `pip-audit`) remains local/manual.

```bash
uv run pytest --cov=sanopy --cov-fail-under=100  # full suite + coverage gate
uv run pytest tests/test_config.py -q        # single file
uv run ruff check .
uv run ruff format --check .                 # fix with: uv run ruff format .
uv run mypy src tests                        # strict (tests relaxed via pyproject overrides)
uv run pyright src tests
uv run radon cc -n C src tests -s            # no function may rank C or above
uv run sanopy scan src tests                 # self-scan; must exit 0 with 0 findings
```

Linter dependencies are optional extras (`[project.optional-dependencies]`).
The base install only includes `click` and `rich`. For the self-scan and
full test suite, install with all extras:

```bash
uv sync --dev --extra all
```

After changing code, run the full set: tests → ruff → mypy → pyright → radon → self-scan. Verify, don't assume — the self-scan is the check most likely to catch a regression the others miss.

## Git Flow

This repo follows Git Flow. The rule that matters above all: **`main` only ever receives release branches, so it always equals the latest released code — all non-release work goes through `develop`.**

Feature branches branch off `develop` and PR into `develop`, never `main`:

```bash
# Feature work — branch off develop, PR into develop
git checkout -b feat/<name> develop
git push -u origin feat/<name>
gh pr create --base develop
```

Releases are the only exception. Cut a release branch off `develop`, bump the version there, and PR it into `main`:

```bash
# Release — branch off develop, bump version, PR into main
git checkout -b release/vX.Y.Z develop
# bump version in pyproject.toml, sync uv.lock, move CHANGELOG [Unreleased] entries under [X.Y.Z]
git push -u origin release/vX.Y.Z
gh pr create --base main
```

Because `publish.yml` fires on every PR merged into `main`, anything merged to `main` ships — keep non-release work off it. After each release, merge `main` back into `develop` so the version bump lands there too.

`gh pr create` and the GitHub web UI default to the repository's default branch, so pass `--base` explicitly to point a PR at the right base.
