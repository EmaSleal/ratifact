# Publishing ratifact (GitHub + PyPI)

Maintainer release procedure for `ratifact` (public repository at <https://github.com/EmaSleal/ratifact>, package on
PyPI at <https://pypi.org/project/ratifact/>, installed with `uv tool install ratifact` / `uvx ratifact`).

PyPI publishing uses Trusted Publishing (OIDC) configured for `.github/workflows/publish.yml` and the GitHub `pypi`
environment, so no PyPI token is stored in the repository.

> **Important:** once a version number is uploaded to PyPI, it can never be reused — even if a release is deleted on
> PyPI, any fix requires bumping to a new version number.

## 1. Land changes on `main`

- Merge feature and fix pull requests into `main` only after the `tests` workflow (`.github/workflows/tests.yml`:
  `ubuntu-latest` and `macos-latest`, Python 3.10–3.13, no global git identity) is green.

## 2. Prepare the release PR

1. Bump `version` in `pyproject.toml` and `__version__` in `ratifact/__init__.py` to `X.Y.Z` (a test verifies they
   match).
2. Add the release section in `docs/upgrade-v1.md` (linked as the Changelog on PyPI).
3. Verify locally before opening the PR:
   - `uv run --with pytest --with "mcp>=1.2,<2" pytest -q` passes (includes `tests/test_datos_personales.py`, which
     checks that no personal home paths or e-mail addresses appear in versioned files, and
     `tests/test_docs_coherencia.py`).
   - `uv build && uvx twine check dist/*` passes (remove `dist/` afterwards so it is not committed).
   - Confirm `projects.json` is not tracked in git history (`git log --all --full-history -- projects.json` prints
     nothing).
4. Open the release PR to `main`, wait for CI to turn green, and merge it.

## 3. Tag and publish `vX.Y.Z`

Pull the merged `main` commit locally, then create and push the annotated tag:

```
git switch main
git pull origin main
git tag -a vX.Y.Z -m "ratifact X.Y.Z"
git push origin vX.Y.Z
```

Pushing `vX.Y.Z` triggers `.github/workflows/publish.yml`, which verifies that the tag matches `version` in
`pyproject.toml`, runs `uv build` and `uvx twine check dist/*`, and uploads the sdist and wheel to PyPI via Trusted
Publishing.

## 4. Verify the published package

Once the `publish` workflow completes, verify PyPI directly in an isolated environment:

```
uvx --isolated --refresh ratifact@X.Y.Z --version
```

It should print `ratifact X.Y.Z`. To update a local installation from PyPI afterwards:

```
uv tool upgrade ratifact
ratifact install --apply
```

Then restart every client and run `ratifact doctor`.

## After every change (local installations)

A running server keeps the code it started with, so updating a local installation follows the same sequence:

1. merge into `main`;
2. reinstall: `uv tool install --reinstall <path to the clone>` (or `uv tool upgrade ratifact` from PyPI);
3. close clients, run `ratifact install --apply` if `/run-task` or client config changed, and restart every client
   (Claude Desktop, Claude Code, Codex, Pi);
4. check with `ratifact doctor`: same build as `get_context`'s first line, no "source newer than the installation",
   and no `ratifact serve` process marked as started before the installation.
