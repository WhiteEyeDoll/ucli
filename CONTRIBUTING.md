# Contributing

ucli changes the configuration of real networks, so a change is judged first on whether it can send a request nobody asked for, and only then on anything else. Small, focused changes with tests are the easiest to review.

## Set up

You need Python 3.14 or newer and [uv](https://docs.astral.sh/uv/). From the repository root, install the locked environment:

```sh
uv sync --locked
```

Then run the test suite:

```sh
uv run pytest
```

The [development container](.devcontainer/devcontainer.json) runs the same `uv sync --locked` when it is created. The test suite never contacts a UniFi console and needs no credentials. The [development guide](docs/development.md) covers the rest of the workflow: the checks and releases.

## Before you write code

- Read the [coding conventions](docs/conventions.md). They are rules, not suggestions, and they override what nearby code does.
- Read the [design overview](docs/design/README.md) and the design document for the area you are changing.
- Read the [test-suite guide](docs/testing.md). Every behaviour change needs a regression test, at the lowest level that shows it.
- Use synthetic data everywhere: tests, issues, examples, and commit messages. Never include real API keys, console addresses, or site or device IDs.

## Check your change

Run the affected tests while you work, then the full check before you open a pull request:

```sh
uv run --locked --group release python scripts/check_release.py
```

It runs the linters, the type checker, the test suite with coverage, the package builds, and the dependency audit; [release check](docs/development.md#release-check) describes each stage. Do not lower the coverage threshold, add exclusions, or turn off a check to make it pass. For a documentation change, check that links and examples match the current code.

## Pull requests and review

Describe what changed and why, what you ran to check it, and anything users will see differently. When output snapshots change, say what users now see.

**Tools, including language models.** You may use any tool to write a change, including a language model, but you are its author: you must understand every line, be able to explain why it is right, and have run the checks yourself. Coding agents work under [AGENTS.md](AGENTS.md).

Reviewers look for concrete defects, not style preferences: a request sent that the user did not confirm, a wrong site or resource, an API key in output or errors, the [boundaries](AGENTS.md#boundaries) crossed, tests that skip failure paths, and callers, tests, and documents not updated with a changed contract.

Keep behaviour-preserving cleanup apart from intentional contract changes. Every change is reviewed by a person before it is merged; a change to credential handling, dependencies, CI, or the release workflow needs that reviewer's particular attention, and the [security policy](SECURITY.md#areas-that-need-human-review) lists those areas.

## Reporting problems

Report security problems privately, as the [security policy](SECURITY.md) describes, never in a public issue.
