# Security policy

ucli changes the configuration of UniFi networks and handles API keys that can administer them. It is early software, written by a person using large language models as a directed tool, and it has **not been independently audited**.

## Supported versions

Security fixes go into the latest code only. There is no long-term support branch, no backporting, and no promised response time.

## Reporting a vulnerability

**Do not report vulnerabilities, exploit details, or credentials in public issues or pull requests.**

Report privately through [GitHub's vulnerability reporting form](https://github.com/WhiteEyeDoll/ucli/security/advisories/new) (**Security → Report a vulnerability**). If that form is not available, open an issue that only asks the maintainer for a private channel, without technical details or attachments. The project has no security email address.

Please include, with synthetic or redacted data:

- the commit or version, your operating system, Python version, and how you installed ucli;
- the UniFi Network application version, and the command or API involved;
- what you expected, what happened, the likely impact, and a minimal reproduction;
- sanitized output or a proposed fix, if you have one.

Never send API keys, console addresses, or configuration exports. Do not test against consoles or networks you are not authorized to use.

If an API key has leaked, revoke it in the UniFi Network application now: deleting the public copy does not invalidate it.

## Areas that need human review

Every change is reviewed by a person before it is merged. A change in any of these areas needs that reviewer's particular attention. Generated code gets the same scrutiny as handwritten code, and an agent reviewing its own change, or a generated summary, is not an independent review.

- Requests that change a network: what is sent, to which site and resource, and the confirmation before it.
- Credential storage, TLS verification, and what errors, logs, and output may contain.
- Dependencies, the lockfile, CI permissions, the release workflow, and package contents: [release check](docs/development.md#release-check), [dependency versions](docs/development.md#dependency-versions).

## Disclosure

Coordinate public disclosure with the maintainer so a fix and guidance can be ready; agree on timing case by case. An advisory states the affected versions, the impact, the mitigations, and what is still unknown, without credentials or private data.
