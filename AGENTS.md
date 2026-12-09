# Agent guidance

Instructions for coding agents working in this repository.

ucli is a client library and command-line tool for the UniFi Network API. It changes the configuration of real networks: a wrong request can cut people off their network.

Everything in [CONTRIBUTING.md](CONTRIBUTING.md) applies to you too. This file adds what an agent must do differently: what to read, what never to run, when to stop and ask, and how to report.

## Read first

Read this file and every document below in full before you start, not only the parts that seem to match the task: a rule you skipped still applies. The same holds for the user's instructions and any plan you are given.

- [Coding conventions](docs/conventions.md), before writing any code. They override local precedent: code that breaks them is refactor debt, not an example.
- [Design overview](docs/design/README.md) and the design document for the area you change.
- [Test suite](docs/testing.md), before writing tests.

The code is the current behaviour and the design documents are the current design. When they disagree, report the discrepancy instead of silently choosing one.

## Boundaries

These hold for every change. Weakening one needs the user's decision, never a simplification or a way to make a test pass.

1. The client library (every package but a front end) imports no front end, and no Typer, Click, or Rich. A front end, such as the CLI, reaches the API only through the library. `tests/test_architecture.py` checks this.
2. The UniFi Network API has no official SDK; ucli's own models are the typed layer, and they are deliberately stricter than Ubiquiti's OpenAPI specification. Never generate models from the specification or treat it as the authority on types; it is a reference for structure, and the API's real behaviour is checked against a server.
3. API keys never reach errors, logs, output, or test fixtures.

## Never, unless the user asks for it explicitly

- Send a request to a real UniFi console or UniFi OS Server, other than a disposable local test server you started for that purpose.
- Commit, push, create branches, tag, or publish.
- Lower the coverage threshold, add coverage exclusions, or turn off the socket guard or warnings-as-errors.
- Put real API keys, console addresses, site or device IDs, or machine-specific paths into source, tests, documents, or examples.

## Stop and ask

- Before changing a boundary above, dependencies, CI, or the release workflow, or anything users or scripts depend on: output formats, exit statuses, file formats, options, environment variables, and the library API. Name the area, so the human review that every change gets before merging covers it.
- When code and documentation disagree and the intended behaviour is unclear.

A review-only request does not authorize edits. Keep the user's uncommitted changes.

## How to work

- Read the code you change or judge in full: whole functions, their callers, their tests, and the design document that covers them. A keyword search only finds where something is named; never conclude that something is missing, unused, or safe from search results alone.
- Refactor instead of bloating. When a change does not fit the code as it is, reshape the code it touches until it does, rather than adding special cases, flags, wrappers, or a parallel path beside it. Judge a change by the code it leaves behind, not by the size of its diff.
- Remove replaced code, and update its callers, tests, and documents in the same change. Add no compatibility aliases or shims without an explicit requirement.
- ucli is below v1.0.0, so no release promises backward compatibility. When something is wrong, correct it rather than preserve it; such a change still needs the user's decision (see Stop and ask), and a change to anything a released version had goes in the changelog.
- Commits, pull requests, and anything else you publish carry no AI attribution or tool advertising.
- Run the affected tests first, then the full check: `uv run --locked --group release python scripts/check_release.py`. Stage new files first, because checks may build from tracked files only, and judge a check by its own exit status, never by filtered output. For a documentation-only change, check links and examples against the code and say why the runtime tests were not rerun.

## How to report

After a change, report what changed, what you ran and its result, what failed or could not be checked, and every user-visible contract change. Never claim a check passed without running it.

For a review, list actionable findings first, by severity. Give each a file and line, the scenario that triggers it, its impact, and the evidence. Keep confirmed defects apart from hypotheses, questions, and optional improvements, and say what you did not check. If you find nothing, say so without calling the code safe. Reviewing your own change is not an independent audit.
