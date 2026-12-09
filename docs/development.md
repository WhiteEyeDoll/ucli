# Development guide

[Documentation index](README.md) · [Test suite](testing.md)

How to set up a checkout and run the checks. Run every command from the repository root.

Read [CONTRIBUTING.md](../CONTRIBUTING.md) first: it covers what to read before writing code, the check to run, and what review looks for.

## Set up and run the tests

ucli needs Python 3.14 or newer and [uv](https://docs.astral.sh/uv/); the test suite also needs the `openssl` command, which makes the certificates of its TLS tests. Install the locked environment:

```sh
uv sync --locked
```

Then run the test suite:

```sh
uv run pytest
```

The suite never talks to a UniFi console. `pytest-socket` allows connections only to `127.0.0.1` and `::1`, even for a single test. The guard does not cover child processes, so subprocess tests must stay local and read-only. The [test-suite guide](testing.md) explains the layout and isolation rules.

## Checks

Each tool is a locked development dependency. The [release check](#release-check) runs the equivalent of each command below, building into `dist/release-check/`.

Lint every Python file:

```sh
uv run ruff check
```

Check the formatting:

```sh
uv run ruff format --check
```

Check the types:

```sh
uv run ty check
```

Look for duplicated code:

```sh
uv run pylint $(git ls-files --cached --others --exclude-standard '*.py')
```

Check the spelling:

```sh
git ls-files -z --cached --others --exclude-standard | xargs -0 uv run codespell
```

Run the test suite with coverage:

```sh
uv run pytest --cov --cov-report=term-missing --cov-report=xml
```

Build the wheel and the source archive:

```sh
uv build --no-sources
```

Install each of them in a fresh environment and run the installed CLI:

```sh
uv run python scripts/check_install.py dist/*.whl dist/*.tar.gz
```

Ruff and ty take no directories: they check every Python file Git does not ignore. pylint finds no files itself, so it is handed the same ones; it runs only its `duplicate-code` check, because ruff has none: four identical lines in two places fail, after ignoring imports, signatures, docstrings, and comments. codespell is handed every file Git does not ignore, dotfiles included, and skips only the generated lockfile; the helper refuses to run pylint or codespell with an empty file list, which would let them pass without checking anything. A deliberate misspelling in a test carries an inline `codespell:ignore WORD`.

`pyproject.toml` selects whole ruff rule families rather than ruff's default set or rules picked one by one, so rules a ruff upgrade adds to a family apply too and are dealt with when they report something. Each rule it leaves out is in its `ignore` list with the reason, or, when only tests or scripts need it left out, in a per-file exemption for that code; `src` has none. Functions are limited to a cyclomatic complexity of 10, 50 statements, five arguments, and three positional ones.

Coverage counts statements and branches in `src/ucli` and `scripts`, including Python subprocesses, and must stay at or above **95%**. Plain `uv run pytest` skips coverage and is faster.

## Release check

Run every automated release check from the checkout:

```sh
uv run --locked --group release python scripts/check_release.py
```

The default stage, `all`, runs every check below in order and stops at the first failure. It never publishes anything and never contacts a UniFi console. Installing dependencies and querying the vulnerability database need network access unless cached.

| Stage      | Checks |
| ---------- | ------ |
| `quality`  | No whitespace errors in any tracked or new file, committed or not; relative links in tracked Markdown documents reach tracked files or directories, and their anchors reach a heading; lint, formatting, types, duplicated code, and spelling |
| `tests`    | The test suite with coverage |
| `build`    | Builds the wheel and source archive into `dist/release-check/`, replacing what was there |
| `packages` | Checks the archives already in `dist/release-check/` without building them: their contents (the source archive may hold only files Git tracks, so stage or remove anything new first), an install of each in a fresh pip environment, and the test suite run from the unpacked source archive in its own locked environment |
| `audit`    | Audits the locked runtime dependencies with the `pip-audit` locked in the `release` group; the report goes to `.cache/release-check/dependency-audit.json` |

Run one stage with `--stage NAME`; only `all` and `audit` need `--group release`. `packages` on its own checks the archives an earlier `build` left, as CI does with the archives its build job made; `all` builds them first. The helper needs POSIX process groups: every command has a 10-minute limit, and on a timeout, an interruption, or a failure the helper kills the command's whole process group before exiting.

[CI](../.github/workflows/ci.yml) runs on pull requests and on pushes to the default branch; a newer push to the same pull request or branch cancels the older run. It runs `quality`, `audit`, and `actions-lock` first. When `quality` passes, `tests` (on Python 3.14 and 3.15), the [minimum-version tests](#dependency-versions), a build of the [container image](#container) that then runs `ucli --version` without a network, and the `build` job run in parallel. The `build` job runs `build`'s command and nothing of the project's: no environment sync and no tests. It uploads the archives as `python-distributions` and records their SHA-256 digests as a job output. The `python-packages` job then runs `packages` on those archives without building them again. Every job has read-only repository permissions and checks out without keeping Git credentials, every job that runs uv installs the version the workflow pins, and none publishes. Once a week a scheduled run repeats the two audits alone, since a new advisory can affect an unchanged lock file and a tag can move upstream.

The workflows name each action by its exact version tag, and [`actions.lock`](../.github/workflows/actions.lock), written by the [`gh actions-lock`](https://github.com/github/gh-actions-lock) extension, locks every action they use, transitive ones included, to a commit; the `actions-lock` job checks that each one has an entry and that its tag still names the locked commit. After adding an action or changing a `uses:` line by hand, run `gh actions-lock` and commit the lockfile with the change. A separate [CodeQL workflow](../.github/workflows/codeql.yml) analyses the Python code and the workflows themselves for security problems.

### Versions, release names, and tags

The version lives only in `pyproject.toml` (`uv version --bump minor` changes it). Each minor release also has a waterfowl name in [`src/ucli/cli/release.py`](../src/ucli/cli/release.py), shown by `ucli --version` (`ucli v0.1.3 (Mallard)`). Patch releases keep their minor release's name. A version without a name fails the test suite, so bumping the minor version means adding the next waterfowl in the same change; names are added only for a release being prepared, never ahead.

Pushing a tag `vVERSION` runs the [release workflow](../.github/workflows/release.yml). A read-only job first refuses a tag that is not on the default branch, differs from the project version, names a version without a release name, or names one whose [changelog](../CHANGELOG.md) entry is missing or still says "unreleased". The workflow then reruns every CI job on the tagged commit, without restoring a cache. Its last job downloads the archives, refuses any file that does not match the digests the `build` job recorded, since the jobs that checked the archives ran project code, and attests their build provenance. It then creates a **draft** GitHub release titled `ucli vVERSION (Name)` with the wheel, the source archive, a `SHA256SUMS` file of those digests, and generated notes. Only that last job may write to the repository or sign an attestation, and it checks out nothing and runs no project code. Nothing is published: a maintainer reviews the draft and publishes it after the signoff below.

A passing release check is **not** approval to publish. Before a release:

- Replace "unreleased" in the version's changelog heading, such as `## v0.1.3 (Mallard), unreleased`, with the release date; the release workflow refuses the tag until then.
- Commit the release and rerun the check from a clean checkout.
- Review the tracked files and the reachable Git history for credentials and personal or machine-specific data.
- Verify the release URLs and the installation instructions.
- Review dependency licences and redistribution obligations.
- Confirm the private vulnerability-reporting channel, and that every change in the release was reviewed by a person as the [security policy](../SECURITY.md#areas-that-need-human-review) requires.

### Dependency versions

`uv.lock` pins every version the checks use. The ranges in `pyproject.toml` are what installs from the archives resolve against, so they must be honest:

- Each runtime and test-tool minimum is the lowest version the test suite passes with. The CI job `lowest-dependencies` resolves every direct dependency to its minimum and runs the suite; when it fails, raise the minimum that broke it. Ruff, ty, pylint, codespell, and pip-audit run only at their locked versions, and their findings change between releases, so their minimums are those versions: a lock update that moves one, such as Dependabot's, is followed by raising its minimum by hand.
- Upper caps are kept only where ucli depends on behaviour a release may change, each with its reason beside it.
- Dependabot updates `uv.lock` only, weekly and grouped, and never raises a minimum or a cap; changing one is a deliberate edit. It also groups the workflows' action updates. Both wait a week after a release before proposing it. The uv version in the workflows is raised by hand.

Run the minimum-version tests locally in their own environment. They rewrite the lock file, so commit any change of your own to it first:

```sh
UV_PROJECT_ENVIRONMENT=.cache/lowest-direct uv run --resolution lowest-direct --upgrade pytest
```

Then restore the lock file:

```sh
git restore uv.lock
```

## Container

The [Containerfile](../Containerfile) runs ucli from the checkout with only its locked runtime dependencies. Build it with podman, which reads [`.containerignore`](../.containerignore) to keep everything but the package sources out of the build context:

```sh
podman build --file Containerfile --tag ucli .
```

Run it:

```sh
podman run --rm -it ucli --help
```

A container has no system keyring, so add `credentials: file` to the configuration it mounts, or give `UCLI_URL` and `UCLI_API_KEY` instead of a profile. No image is published; CI builds it to check that it still builds and starts without a network. The [development container](../.devcontainer/devcontainer.json) is a separate image with the tools for working on the checkout.
