# To do

Planned for v0.1.0 (Mallard), the first release, rebuilt from the proof of concept on `main`. Nothing here is implemented yet, unless an entry says which part is done.

The proof of concept is reference material, not a base: take its findings and ideas, not its shape. The work goes in this order:

1. [A disposable test server](#a-disposable-test-server-unifi-os-server), as a spike. Done.
2. [Design documents](#design-documents), reviewed before the code they describe. Done.
3. [The client library](#the-client-library). Done.
4. [The command-line tool](#the-command-line-tool). Done.
5. [A live suite](#a-live-suite) against the test server. Done locally; CI is still to do.

## A disposable test server: UniFi OS Server

There is no hardware to test against, and the OpenAPI specification is too loose to prove the models right, so the API's real behaviour has to come from a server. UniFi OS Server, Ubiquiti's self-hosted UniFi OS, is one, run like scorch's local Zulip server: a command with `up`, `status`, and `down`, rootless podman, nothing kept between runs.

A spike showed it works, and a second run reproduced it:

- **Image.** Ubiquiti publishes no container image, but its Linux installer is a program with a ZIP archive appended, and the archive's `image.tar` is an OCI image podman builds on directly (`FROM oci-archive:`). A Containerfile of ucli's own extracts it from the official installer, pinned by URL and digest, without running the installer; the image is built locally or in CI, never published.
- **Running it.** Rootless, without `--privileged` or added capabilities, with `--systemd=always`, on an internal podman network of its own, which keeps it from reporting to Ubiquiti and Sentry as it otherwise does: UniFi OS expects one interface named `eth0`, which the network names so, and restarts in a loop without it. It uses about 1.6 GB of memory.
- **Setup.** Fully automated, with a local owner and no UI.com account: `POST /api/setup`, a fresh sign-in for its CSRF token, then an API key from the users service. About 72 s from start to a working key.
- **Version.** UniFi OS Server 6.0.24 bundles UniFi Network 10.6.109, older than the v11.1.61 API reference; what was added since cannot be tested on it.
- **Networks without devices.** Unmanaged networks can be created, changed, and deleted. Switch- and gateway-managed networks are refused with 400, for lack of a switch or gateway; the site's system-defined Default network can be read but not deleted.
- **Emulated devices.** [unifi-emu](https://github.com/jamesbraid/unifi-emu) speaks the devices' own inform protocol, and the API adopts its devices like real ones: with a UniFi Gateway Lite adopted, gateway-managed networks can be created, changed, and deleted. A switch may manage a network only once it reports that it routes, which unifi-emu's switches do not; a setting on the `switchcaps` branch of [a fork](https://github.com/WhiteEyeDoll/unifi-emu/tree/switchcaps) lets a fleet entry give a switch the capabilities it reports, and the test switch claims routing.
- **Filtering.** The server checks each property's allowed functions itself: `enabled.like('x')` is refused with 400 `api.request.invalid-filter`.

The Containerfile and `integration.server`, with `build`, `up`, `status`, and `down`, are in the repository; [the test-suite guide](docs/testing.md#the-live-suite) says how to run them. Still to do: run it on CI, where rootless podman 4.9's networks need checking; and, once the live suite has used the fork for a while, offer its `switchcaps` and `docs-placeholder-fwcaps` branches to unifi-emu, so that the build can go back to upstream.

## Design documents

Decided, in [`docs/design/`](docs/design/README.md), with the [conventions](docs/conventions.md) and the [glossary](docs/glossary.md).

## The client library

Done, as [designed](docs/design/client.md): the shared model bases, the errors, the transport with TLS by verification or a trusted certificate, pagination and filtering with sets, and sites, networks, DNS policies, traffic matching lists, ACL rules and their order, firewall zones, firewall policies, their order, and patching their logging, reading, adopting, restarting, and removing devices, their latest statistics, power-cycling a port's PoE, reading devices pending adoption, clients and authorizing guests, switching (LAGs, MC-LAG domains, and switch stacks), and the supporting lists (countries, DPI applications and categories, device tags, RADIUS profiles, VPN servers, site-to-site VPN tunnels, and WANs), tested against an in-memory fake of the API. `spec/openapi.json` is v11.1.61's specification; tests compare every model and filter declaration with it, and `spec/known-differences.toml` records where the API differs.

TLS handshakes are tested against a local server with a self-signed certificate the `openssl` command makes, and [the live suite](#a-live-suite) checks the models against what the test server returns.

## The command-line tool

Done, as [designed](docs/design/cli.md): profiles with keyring credentials and accepted certificates, `sites list`, `networks` with `list`, `get`, `create`, `edit`, `delete`, and `references`, `dns-policies`, `traffic-matching-lists`, `acl-rules`, `firewall-zones`, and `firewall-policies` with the same, but `references`, `move` of ACL rules and firewall policies, `logging` of firewall policies, `devices` with `list`, `get`, `statistics`, `adopt`, `restart`, `remove`, and `power-cycle`, `clients` with `list`, `get`, `authorize-guest`, and `unauthorize-guest`, `list` of devices pending adoption and of the supporting lists, and `list` and `get` of LAGs, MC-LAG domains, and switch stacks, with the editor, files, `--set`, confirmation, and completion of names. Tested through Typer's test runner against the fake console, a scripted terminal, and an in-memory keyring.

## A live suite

Done, in `integration/`: the library and the CLI against the test server, with an emulated gateway and switch adopted, creating, changing, and deleting networks of each management type and leaving nothing behind; reading and writing back the site's Default network; creating, changing, and deleting a DNS policy, a traffic matching list, and an ACL rule of each type; moving an ACL rule; a custom firewall zone, and a network moved between zones; a firewall policy of each action, protocol, kind of traffic filter, and schedule, a policy moved after the system-defined ones, and the derived policies nobody may change; reading the adopted devices and their latest statistics, and filtering them by a set; restarting, removing, and adopting again the emulated switch; the empty list of clients, its filters, and the refusal of a guest action on no such client, as the test server has no clients; the refusals of a power cycle of a port without PoE, of no such port, and of a device without ports, as the emulated switch has no PoE; reading each supporting list, and the lists of pending devices, LAGs, MC-LAG domains, and switch stacks, which are empty on the test server, and filtering each; the refusals of a switch network on an unknown device, of a filter the server does not allow, and of a wrong key; and TLS with the server's own certificate, accepted by its fingerprint. It found, all now in `spec/known-differences.toml`:

- A wrong key is refused by UniFi OS with a body of its own.
- Network 10.6.109 does not pad the trusted DHCP servers.
- A switch that routes brings a network the console makes itself, on VLAN 4040, which ucli could not list.
- A DHCP server without a domain name comes back with an empty one.
- An IPv4 ACL rule with a port filter needs a protocol filter too.
- With the zone-based firewall on, which `up` turns on, a gateway network needs a zone; a system-defined zone that is not configurable fails to update, often with 500; and listing zones fails for a moment after a gateway network is deleted.
- A firewall policy the console derives may have no name, and Network 10.6.109 neither gives nor takes `reportFlowEnabled`.
- Filtered lists of countries and DPI applications and categories count every entry in their totals, and a derived RADIUS profile escapes a filter on its origin.
- A port action on a device that is not online, such as a switch provisioned again after a switch network changes, is refused whatever the port, for a moment even after the device is listed online.

Still to do: run it on CI (see [the test server](#a-disposable-test-server-unifi-os-server)).

## After v0.1.0

The rest of the API, each resource on the same client and CLI patterns: WiFi broadcasts, and hotspot guests and vouchers.

### An Ansible collection

A second front end on the library: Ansible modules that make a console's configuration what a playbook declares. Undecided; first answer:

- Whether ansible-core runs modules on Python 3.14, which ucli requires, or ucli's minimum comes down.
- Whether the CLI's dependencies become an extra, so the modules do not install Typer and Rich.
- Where it lives: a collection repository of its own, pinned to one ucli version, keeps this repository's CI, release workflow, and boundaries as they are.
- How a task names what it manages, where names are not unique: DNS policies share domains, and ACL rules share names.
- Whether a task gives the whole resource, resetting what it leaves out, or only what to change, merged as `--set` does.

Then a proof of concept against the test server: shared connection options (`url`, `api_key` with `no_log`, `site`, TLS) for `module_defaults`, `network` with check and diff modes from `as_write()`, and `network_info`; with the modules' documentation and argument specs made from the models and their field descriptions, as the `create` templates are, so `ansible-test sanity` finds them matching. Then a module and an info module for each resource, and the ACL rules' order as a module that gives it whole.
