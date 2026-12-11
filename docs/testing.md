# Test suite

[Documentation index](README.md) · [Development](development.md) · [Agent guidance](../AGENTS.md)

ucli has one pytest suite, run with **pytest**, **pytest-cov**, **pytest-socket**, and **syrupy**. It uses synthetic data and local servers, never a real UniFi console. Passing it proves the behaviour it exercises and nothing more.

## Running tests

With Python 3.14 or newer and uv, from the repository root, install the locked environment:

```sh
uv sync --locked
```

Then run the whole suite:

```sh
uv run pytest
```

Run the smallest relevant part while you work: a directory of the [layout](#layout), such as the CLI's:

```sh
uv run pytest tests/cli/
```

One module:

```sh
uv run pytest tests/test_architecture.py
```

A single test:

```sh
uv run pytest tests/test_harness.py::test_loopback_connections_remain_available_for_transport_tests
```

Select tests by directory or name; there are no `unit` or `integration` markers.

## Layout

| Path | What it tests |
| ---- | ------------- |
| `tests/cli/` | The command-line front end, through Typer's test runner, against the fake API, a scripted terminal, and an in-memory keyring |
| `tests/application/` | The application layer: the configuration and credential files, the keyring, choosing a connection, adding a console, the site a command works on, resource files, and confirmed changes, against the fake API |
| `tests/resources/` | Each API resource's models and operations, against the fake API |
| `tests/scripts/` | The release and install checks in `scripts/` |
| `tests/support/` | Not tests: helpers the suites share, such as the import scanner, the snapshot format, and the fake API |
| `tests/test_client.py`, `tests/test_transport.py`, `tests/test_filters.py`, `tests/test_models.py` | The library's packages, one module each |
| `tests/test_tls.py` | TLS handshakes with a local server presenting a self-signed certificate the `openssl` command makes |
| `tests/test_specification.py` | Every model and filter declaration against `spec/openapi.json` and its known differences |
| `tests/test_conventions.py` | The conventions ruff cannot check: every model on a shared base, pydantic configured in one place |
| `tests/test_architecture.py` | Which of ucli's packages may import which, read from the source |
| `tests/test_imports.py` | Every module imports as the first import of a fresh process |
| `tests/test_harness.py` | The suite's own isolation guarantees |

Test modules never import each other; shared code lives in `tests/support/`. The live suite is in `integration/`, apart from these.

The CLI's tests pass their own `Runtime` in Typer's `obj` (`tests/cli/conftest.py`): the scripted terminal in [`tests/support/terminal.py`](../tests/support/terminal.py) answers prompts, confirmations, and the editor, and records what was asked, and the fake API stands in for the console.

The library's tests never open a connection: the fake API in [`tests/support/fake_api.py`](../tests/support/fake_api.py) answers through httpx's `MockTransport`, as a console would, with pages, filters, and the API's error bodies; the `client` fixture is a `Client` of it. What only a real server can show belongs to [the live suite](#the-live-suite).

## The live suite

`integration/` tests the library and the CLI against the test server: UniFi OS Server, run with rootless podman from [`integration/server/Containerfile`](../integration/server/Containerfile), with no volumes, and set up headlessly with a local owner and a new random password. Beside it, on an internal podman network of their own, with no route to the internet, run an emulated gateway and switch, which the server adopts through the API, before it turns on the zone-based firewall, as the UI's upgrade does: [unifi-emu](https://github.com/jamesbraid/unifi-emu), built from [`integration/devices/Containerfile`](../integration/devices/Containerfile) from the `switchcaps` branch of [a fork](https://github.com/WhiteEyeDoll/unifi-emu/tree/switchcaps), which adds a setting that lets the switch claim that it routes. The server would otherwise report to Ubiquiti and others; cut off, it only fails to look their names up. It never runs against a real console: `uv run pytest` leaves it out, the socket guard stays on, and the suite refuses a server anywhere but `127.0.0.1`. It needs rootless podman, about 2 GB of memory, a download of about 760 MB from Ubiquiti, and about 300 MB more for unifi-emu's source and the Go image that builds it.

Build the images once. This downloads Ubiquiti's installer and unifi-emu's source, each pinned by its SHA-256, keeping them in `~/.cache/ucli/test-server/`, and extracts the image inside the installer without running it:

```sh
uv run python -m integration.server build
```

Start the server and the devices, about 100 seconds. The server's address, certificate, API key, default site, and devices go to `~/.local/state/ucli/test-server/server.json`, readable by you alone:

```sh
uv run python -m integration.server up
```

Run the live suite:

```sh
uv run pytest integration
```

Check that the containers run and the server answers with its key:

```sh
uv run python -m integration.server status
```

Remove the containers, their network, and the state:

```sh
uv run python -m integration.server down
```

Every network, traffic matching list, ACL rule, and firewall zone a run creates, and every DNS policy's domain, is named `ucli-live-TAG-...`, with a tag new for each run, and is deleted when the run ends. The server bundles Network 10.6.109, older than the API version ucli targets. Networks of every management type can be created, changed, and deleted; the emulated gateway reports `GETTING_READY` for its first minutes, which they do not need. The server refuses the emulated switch as an ACL rule's enforcer, so the suite's rules leave the enforcing switches out, for every switch. What the suite finds that the specification does not say goes in `spec/known-differences.toml`.

## Isolation

The default options turn on strict configuration and markers, warnings as errors, and the socket guard: connections only to `127.0.0.1` and `::1`, plus Unix sockets. Never disable these to make a test pass.

- Write files only under `tmp_path`, and change the environment only through `monkeypatch`.
- An autouse fixture points `XDG_CONFIG_HOME` into the test's `tmp_path` and replaces the system keyring with one that fails, so no test reads or changes your profiles or keyring; a test that needs a keyring passes `tests/support/keyring.py`'s in-memory one.
- Autouse fixtures in [`tests/conftest.py`](../tests/conftest.py) clear every `UCLI_*` variable and the terminal variables Typer and Rich read, so neither your settings nor your terminal reaches a test.
- The socket guard does not reach child processes. Subprocess tests, such as the fresh-process import check, must stay local and read-only, and must never receive real credentials.

## Output snapshots

What a command shows its user is kept as golden files under `__snapshots__/`, one text file per assertion, holding the exit code, stdout, and stderr. A snapshot is not a freeze: it makes every visible change show up in review. After an intended change, rewrite them:

```sh
uv run pytest --snapshot-update
```

Then read the diff, and say in the commit message why the output changed. A run without it fails on a changed, missing, or unused snapshot, and `--snapshot-update` is refused when `CI` is set.

## Coverage and CI

`pyproject.toml` is the source of truth. Coverage counts statements and branches in `src/ucli` and `scripts`, including Python subprocesses, and must stay at or above **95%**; never lower the threshold or add exclusions to hide a gap. A high percentage does not mean the important failure cases are tested, so read the missing-lines report.

[CI](../.github/workflows/ci.yml) runs the release helper's stages as the [release check](development.md#release-check) describes.

`tests/scripts/test_check_release.py` covers the helper's stage selection, command order, failure handling, documentation links, and archive checks with synthetic archives and mocked commands, plus real tests that a timeout, an interruption, or a failure kills a command's child processes. It never runs the real pipeline or touches the network. The clean-install check is a separate command, not a pytest test, because it downloads packages; its pytest tests mock the environments.
