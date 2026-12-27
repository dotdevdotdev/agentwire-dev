# Releasing agentwire-dev

This project publishes the CLI and web app to PyPI as `agentwire-dev`. Packaging uses Hatchling via `pyproject.toml`.

Every release does both a PyPI publish and a GitHub release, with the notes from [CHANGELOG.md](CHANGELOG.md).

## Steps

### 1. Bump version

Edit `agentwire/__init__.py` and update `__version__`. Add the version to `CHANGELOG.md`.

### 2. Commit and push

```bash
git add agentwire/__init__.py CHANGELOG.md
git commit -m "chore: bump version to {VERSION}"
git push
```

### 3. Build artifacts

```bash
uv build
```

Produces `dist/agentwire_dev-{VERSION}-py3-none-any.whl` and `dist/agentwire_dev-{VERSION}.tar.gz`.

Optional sanity check — confirm the page, roles and skill are bundled:

```bash
unzip -l dist/agentwire_dev-{VERSION}-py3-none-any.whl | grep -E "static/|roles/|skills/"
```

### 4. Publish to PyPI

The `PYPI_TOKEN` lives in `~/.agentwire/.env`. Don't `source` the file — it can
contain unquoted `&` in other values (e.g. a URL with query params), which makes
the shell hit a parse error before `uv publish` ever runs. Grep the token out
directly:

```bash
uv publish --token "$(grep '^PYPI_TOKEN=' ~/.agentwire/.env | cut -d= -f2-)" dist/agentwire_dev-{VERSION}*
```

### 5. Create GitHub release

`gh release create` creates the git tag too.

```bash
gh release create v{VERSION} --title "v{VERSION}" --notes "{the CHANGELOG.md section}

Built by [dotdev.dev](https://dotdev.dev)"
```

## Notes

- Package name: `agentwire-dev` (import package is `agentwire`).
- Python: >=3.10 as declared in `pyproject.toml`.
- Build backend: Hatchling; no `setup.py` required.
- TestPyPI is available via `--publish-url https://test.pypi.org/legacy/` if you want to validate before a real publish.
