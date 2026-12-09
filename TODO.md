# To do

Planned for v0.1.0 (Mallard), the first release, rebuilt from the proof of concept on `main`. Nothing here is implemented yet, unless an entry says which part is done.

The proof of concept is reference material, not a base: take its findings and ideas, not its shape. The work goes in this order:

1. [A disposable test server](#a-disposable-test-server-unifi-os-server), as a spike. Done.
2. [Design documents](#design-documents), reviewed before the code they describe. Done.
3. [The client library](#the-client-library). Done.
4. [The command-line tool](#the-command-line-tool). Done but for one item.
5. [A live suite](#a-live-suite) against the test server. Done locally; CI is still to do.

## A disposable test server: UniFi OS Server

There is no hardware to test against, and the OpenAPI specification is too loose to prove the models right, so the API's real behaviour has to come from a server. UniFi OS Server, Ubiquiti's self-hosted UniFi OS, is one, run like scorch's local Zulip server: a command with `up`, `status`, and `down`, rootless podman, nothing kept between runs.

A spike showed it works, and a second run reproduced it:

- **Image.** Ubiquiti publishes no container image, but its Linux installer is a program with a ZIP archive appended, and the archive's `image.tar` is an OCI image podman builds on directly (`FROM oci-archive:`). A Containerfile of ucli's own extracts it from the official installer, pinned by URL and digest, without running the installer; the image is built locally or in CI, never published.
- **Running it.** Rootless, without `--privileged` or added capabilities, with `--systemd=always` and `--network pasta:--ns-ifname,eth0`: UniFi OS expects one interface named `eth0` and restarts in a loop without it. It uses about 1.6 GB of memory.
- **Setup.** Fully automated, with a local owner and no UI.com account: `POST /api/setup`, a fresh sign-in for its CSRF token, then an API key from the users service. About 72 s from start to a working key.
- **Version.** UniFi OS Server 6.0.24 bundles UniFi Network 10.6.109, older than the v11.1.61 API reference; what was added since cannot be tested on it.
- **Networks without devices.** Unmanaged networks can be created, changed, and deleted. Switch- and gateway-managed networks are refused with 400, for lack of a switch or gateway, so only those refusals can be tested; the site's system-defined Default network can be read but not deleted.
- **Filtering.** The server checks each property's allowed functions itself: `enabled.like('x')` is refused with 400 `api.request.invalid-filter`.

The Containerfile and `integration.server`, with `build`, `up`, `status`, and `down`, are in the repository; [the test-suite guide](docs/testing.md#the-live-suite) says how to run them. Still to do: run it on CI, where rootless podman 4.9 needs `passt` installed, or slirp4netns with `NET_ADMIN`, for the `eth0` interface.

## Design documents

Decided, in [`docs/design/`](docs/design/README.md), with the [conventions](docs/conventions.md) and the [glossary](docs/glossary.md).

## The client library

Done, as [designed](docs/design/client.md): the shared model bases, the errors, the transport with TLS by verification or a trusted certificate, pagination and filtering, and sites and networks, tested against an in-memory fake of the API. `spec/openapi.json` is v11.1.61's specification; tests compare every model and filter declaration with it, and `spec/known-differences.toml` records where the API differs.

TLS handshakes are tested against a local server with a self-signed certificate the `openssl` command makes, and [the live suite](#a-live-suite) checks the models against what the test server returns. Switch-managed networks, and gateway-managed ones other than the site's Default network, are checked against the specification only, since the test server has no gateway or switch.

## The command-line tool

Done, as [designed](docs/design/cli.md): profiles with keyring credentials and accepted certificates, `sites list`, and `networks` with `list`, `get`, `create`, `edit`, `delete`, and `references`, with the editor, files, `--set`, confirmation, and completion of names. Tested through Typer's test runner against the fake console, a scripted terminal, and an in-memory keyring.

Still to do: a line from the API reference for each field of a `create` template. The models carry no descriptions yet; once they do, the template shows them.

## A live suite

Done, in `integration/`: the library and the CLI against the test server, creating, changing, and deleting unmanaged networks and leaving nothing behind; reading the site's Default network as a gateway network; the refusals of gateway and switch networks, of a filter the server does not allow, and of a wrong key; and TLS with the server's own certificate, accepted by its fingerprint. It found that a wrong key is refused by UniFi OS with a body of its own, and that Network 10.6.109 does not pad the trusted DHCP servers, both now in `spec/known-differences.toml`.

Still to do: run it on CI (see [the test server](#a-disposable-test-server-unifi-os-server)).

## After v0.1.0

The rest of the API, each resource on the same client and CLI patterns: devices, clients, WiFi broadcasts, hotspot guests and vouchers, firewall zones and policies, ACL rules, DNS policies, traffic matching lists, switching, and the supporting lists (countries, DPI categories and applications, device tags, RADIUS profiles, VPN servers and tunnels, WANs).
