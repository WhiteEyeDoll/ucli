# To do

Planned for v0.1.0 (Mallard), the first release, rebuilt from the proof of concept on `main`. Nothing here is implemented yet, unless an entry says which part is done.

The proof of concept is reference material, not a base: take its findings and ideas, not its shape. The work goes in this order:

1. [A disposable test server](#a-disposable-test-server-unifi-os-server), as a spike. Done.
2. [Design documents](#design-documents), reviewed before the code they describe. Drafted.
3. [The client library](#the-client-library).
4. [The command-line tool](#the-command-line-tool).
5. [A live suite](#a-live-suite) against the test server.

## A disposable test server: UniFi OS Server

There is no hardware to test against, and the OpenAPI specification is too loose to prove the models right, so the API's real behaviour has to come from a server. UniFi OS Server, Ubiquiti's self-hosted UniFi OS, is one, run like scorch's local Zulip server: a command with `up`, `status`, and `down`, rootless podman, nothing kept between runs.

A spike showed it works, and a second run reproduced it:

- **Image.** Ubiquiti publishes no container image, but its Linux installer is a program with a ZIP archive appended, and the archive's `image.tar` is an OCI image podman builds on directly (`FROM oci-archive:`). A Containerfile of ucli's own extracts it from the official installer, pinned by URL and digest, without running the installer; the image is built locally or in CI, never published.
- **Running it.** Rootless, without `--privileged` or added capabilities, with `--systemd=always` and `--network pasta:--ns-ifname,eth0`: UniFi OS expects one interface named `eth0` and restarts in a loop without it. It uses about 1.6 GB of memory.
- **Setup.** Fully automated, with a local owner and no UI.com account: `POST /api/setup`, a fresh sign-in for its CSRF token, then an API key from the users service. About 72 s from start to a working key.
- **Version.** UniFi OS Server 6.0.24 bundles UniFi Network 10.6.109, older than the v11.1.61 API reference; what was added since cannot be tested on it.
- **Networks without devices.** Unmanaged networks can be created, changed, and deleted. Switch- and gateway-managed networks are refused with 400, for lack of a switch or gateway, so only those refusals can be tested; the site's system-defined Default network can be read but not deleted.
- **Filtering.** The server checks each property's allowed functions itself: `enabled.like('x')` is refused with 400 `api.request.invalid-filter`.

Still to do: move the spike's draft Containerfile and `up`/`status`/`down` command into the repository with tests, and try it on CI, where rootless podman 4.9 needs `passt` installed, or slirp4netns with `NET_ADMIN`, for the `eth0` interface.

## Design documents

Drafted in [`docs/design/`](docs/design/README.md), with the [conventions](docs/conventions.md) and the [glossary](docs/glossary.md), for review. Each design document ends with its open questions; the code waits for their answers.

## The client library

As [designed](docs/design/client.md):

- The shared model bases, the error classes, and the transport, with TLS by verification or a trusted certificate.
- Pagination and filtering, with each resource's filter declaration checked against the specification.
- Sites and networks: summaries, details, and write models, by management type; the proof of concept's models are the starting point, checked against the [design's rules](docs/design/client.md#models).
- `spec/openapi.json` for v11.1.61, the structural comparison test, and `spec/known-differences.yaml`.
- The conventions test, once the first models exist.

## The command-line tool

As [designed](docs/design/cli.md): profiles with keyring credentials and trusted certificates, `sites list`, and `networks` with `list`, `get`, `create`, `edit`, `delete`, and `references`, with the editor, files, `--set`, and confirmation.

## A live suite

Tests against the [test server](#a-disposable-test-server-unifi-os-server), run apart from the main suite and never against a real console: they create, read, change, and delete what they need, and leave nothing behind.

## After v0.1.0

The rest of the API, each resource on the same client and CLI patterns: devices, clients, WiFi broadcasts, hotspot guests and vouchers, firewall zones and policies, ACL rules, DNS policies, traffic matching lists, switching, and the supporting lists (countries, DPI categories and applications, device tags, RADIUS profiles, VPN servers and tunnels, WANs).
