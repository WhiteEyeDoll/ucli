# To do

Planned for v0.1.0 (Mallard), the first release, rebuilt from the proof of concept on `main`. Nothing here is implemented yet, unless an entry says which part is done.

The proof of concept is reference material, not a base: take its findings and ideas, not its shape. The work goes in this order:

1. [A disposable test server](#a-disposable-test-server-unifi-os-server), as a spike.
2. [Design documents](#design-documents), reviewed before the code they describe.
3. [The client library](#the-client-library).
4. [The command-line tool](#the-command-line-tool).
5. [A live suite](#a-live-suite) against the test server.

## A disposable test server: UniFi OS Server

There is no hardware to test against, and the OpenAPI specification is too loose to prove the models right, so the API's real behaviour has to come from a server. UniFi OS Server, Ubiquiti's self-hosted UniFi OS, could be one, run like scorch's local Zulip server: a command with `up`, `status`, and `down`, rootless podman, nothing kept between runs.

Ubiquiti publishes no container image, but its Linux installer embeds one. The plan is a Containerfile of ucli's own that extracts it from the official installer, pinned by version and digest, and runs it under podman with systemd; the image is built locally or in CI, never published. Community projects that do the same are references only.

A spike, in progress, answers:

- Does the extracted image run under rootless podman, without `--privileged`, and how long does a fresh start take?
- Can first-time setup be automated: a local owner without a UI.com account, and an API key, without the browser wizard?
- Which UniFi Network version does it bundle, and how close is its API to the one ucli targets?
- Can networks be created, changed, and deleted with no adopted devices?

If setup cannot be automated, the fallback is one manual setup whose saved state each run restores.

## Design documents

Written first, for review, then kept as the current design:

- **Architecture**: the client library is the product; the CLI, and any later front end, is built on it and never the other way round.
- **Client API**: resources, pagination, filtering, errors, and what a library user imports.
- **CLI**: commands, configuration and profiles, input, output, confirmation, and exit statuses.
- **Coding conventions and glossary**, adapted from scorch's.

## The client library

There is no official SDK, so ucli's client is its own: the transport, the models, and the errors.

### Models

Hand-written pydantic models, deliberately stricter than Ubiquiti's OpenAPI specification, which types IP addresses as plain strings and has had inconsistencies. Never generated from it. What the proof of concept found carries over:

- `trustedDhcpServerIpAddresses` comes back with empty strings as placeholders when fewer than three servers are set, per UniFi support.
- The specification states limits the models should enforce: `vlanId` 1–4009, and only the default network 1; `prefixLength` 8–30; `leaseTimeSeconds` 0–31536000; at least one trusted DHCP server.
- `mdnsForwardingEnabled` on a gateway network means the site's default when it is null; a write model that defaults it to `true` overrides the site's setting.

### Drift from the specification

A test compares the models' structure with the specification of the targeted API version: field names, required fields, and discriminator values. A model may be stricter in type, an address where the specification has a string, but may not differ in name or shape. Each known error in the specification, and each quirk of the server, is listed in one file with its evidence, so updating to a new API version shows exactly what changed.

### Pagination

List endpoints take `offset` and `limit`, at most 200. Listing fetches every page by default, with a way to stop at a number of items.

### Filtering

List endpoints, and some deletions, take a `filter`: property expressions such as `name.like('iot*')` and `vlanId.in(10, 20)`, combined with `and(...)` and `or(...)` and negated with `not(...)`. Strings are single-quoted, with a quote doubled to escape it; other values are integers, decimals, ISO 8601 timestamps, booleans, UUIDs, and sets in brackets. Each endpoint lists which properties it filters and with which functions; for networks, `name` takes `like` but `enabled` only `eq` and `ne`.

- A small typed expression tree, rendered to the filter syntax in one place.
- A parser from the syntax to the same tree, so an expression a person types is refused with a readable message before any request.
- Each resource declares its filterable properties and functions, and the client refuses others. A test checks the declarations against the endpoint tables in the specification.

### Errors

The API's error body carries a `code`, a `message`, and, on server errors, a `requestId`. The client raises its own exceptions, one per way a caller handles them, and never puts an API key or a raw response in a message.

### Open questions

- Synchronous, asynchronous, or both: httpx offers both.
- What a library user configures directly, and what only the CLI's profiles provide.

## The command-line tool

The proof of concept's CLI was hard to use: its interactive prompts were patched together, driving it without them took long command lines, and everything came from environment variables, with no configuration file.

- **Configuration and profiles.** A configuration file with named profiles, each a console: its address, site, and TLS verification. API keys in the system keyring, as scorch keeps its credentials. Environment variables override a profile, for CI and scripts. `config` commands manage it, writing files privately and atomically.
- **Input.** `create -f FILE` and `edit NAME`, which opens the resource as YAML in `$EDITOR` and sends only what changed; options for the common fields. Interactive creation asks only the choices that decide a resource's shape, such as a network's management type, then opens the editor on a commented template.
- **Confirmation.** Nothing that changes a network is sent without the user's confirmation, or an option that gives it in advance.
- **Output.** A table for people, JSON and YAML for scripts.
- **Commands for v0.1.0.** `sites` and `networks`: list, get, create, edit, delete, and a network's references.

## A live suite

Tests against the [test server](#a-disposable-test-server-unifi-os-server), run apart from the main suite and never against a real console: they create, read, change, and delete what they need, and leave nothing behind.

## After v0.1.0

The rest of the API, each resource on the same client and CLI patterns: devices, clients, WiFi broadcasts, hotspot guests and vouchers, firewall zones and policies, ACL rules, DNS policies, traffic matching lists, switching, and the supporting lists (countries, DPI categories and applications, device tags, RADIUS profiles, VPN servers and tunnels, WANs).
