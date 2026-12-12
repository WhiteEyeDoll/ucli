# Client library

[Design overview](README.md) · [Architecture](architecture.md) · [Command line](cli.md)

> **Status: implemented for sites, networks, DNS policies, traffic matching lists, ACL rules, firewall zones, firewall policies, reading, adopting, restarting, and removing devices, their latest statistics, power-cycling a port's PoE, reading devices pending adoption, clients and authorizing guests, switching (LAGs, MC-LAG domains, and switch stacks), and the supporting lists (countries, DPI applications and categories, device tags, RADIUS profiles, VPN servers, site-to-site VPN tunnels, and WANs).** The rest of the API follows the same patterns [after v0.1.0](../../TODO.md#after-v010).

## The API it targets

ucli targets the latest UniFi Network API: v11.1.61 when this was written, documented at `https://developer.ui.com/network/v11.1.61/`. Its OpenAPI specification is kept in the repository, beside a list of [known differences](#models-and-the-specification), and moving to a newer version is a deliberate change that updates both.

A console may run an older Network application: the [test server](../../TODO.md#a-disposable-test-server-unifi-os-server), UniFi OS Server 6.0.24, bundles 10.6.109. The client does not refuse an older one. `Client.info()` reports the version, and an endpoint the console does not have fails as any request the console refuses.

## Using it

```python
from pydantic import SecretStr

from ucli.client import Client
from ucli.filters import field

async with Client("https://192.0.2.1", api_key=SecretStr(key)) as client:
    print((await client.info()).application_version)
    site = await client.sites.find("default")
    networks = client.networks(site.id)
    for summary in await networks.list(where=field("vlanId").ge(100)):
        print(summary.name, summary.vlan_id)
    iot = await networks.find("iot")
```

- **`Client(url, *, api_key, tls=..., timeout=...)`** opens one HTTP session to one console and closes it on leaving the `async with` block. `url` is the console's own `https://` address; the client adds `/proxy/network/integration/v1/`. The API key is a `SecretStr`, so it never shows in a `repr`.
- **Resources** are reached from the client: global ones as attributes (`client.sites`, `client.countries`, `client.dpi_applications`, `client.dpi_categories`, `client.pending_devices`), site-scoped ones by site (`client.networks(site_id)`, `client.dns_policies(site_id)`, `client.traffic_matching_lists(site_id)`, `client.acl_rules(site_id)`, `client.firewall_zones(site_id)`, `client.firewall_policies(site_id)`, `client.devices(site_id)`, `client.clients(site_id)`, `client.device_tags(site_id)`, `client.radius_profiles(site_id)`, `client.vpn_servers(site_id)`, `client.site_to_site_vpn_tunnels(site_id)`, `client.wans(site_id)`, `client.lags(site_id)`, `client.mc_lag_domains(site_id)`, `client.switch_stacks(site_id)`). A resource is a thin object over the transport; creating one sends nothing.
- **Operations** are coroutines named after the API's, with typed arguments and results: `list`, `get`, `create`, `update`, `delete`, and resource-specific ones such as `networks.references(id)`, `devices.statistics(id)`, a device's latest statistics, `devices.adopt(DeviceAdoption(...))`, which adopts a device pending adoption that `pending_devices.find(mac_address, site_id=...)` finds, if that site may adopt it, `devices.remove(id)`, which resets a device that is online to factory defaults, `devices.act(id, action=DeviceRestart(...))`, `devices.port_action(id, port_idx, action=PortPowerCycle(action="POWER_CYCLE"))`, which cuts a port's PoE power and restores it, and the console refuses for a port without PoE, `clients.act(id, action=...)`, which authorizes or unauthorizes a guest and returns what authorization it granted or revoked, and `acl_rules.ordering()` and `acl_rules.reorder(ids)`, which read and replace the order ACL rules apply in, and `firewall_policies.order(pair)`, the same for the policies of one `ZonePair`, whose `PolicyOrder` holds those before and those after the system-defined policies; `ucli.resources.ordering.placed(order, item_id, placement, noun=...)` makes an order with one item moved before or after another, and `PolicyOrder.placed`, a policy's, in which `SYSTEM_DEFINED` is the system-defined policies' place, so a move may cross them. They come from shared bases, so every resource that has one behaves alike: `ucli.resources.listing.Listing` gives every list endpoint `list`, of entries that each have a `key()`, such as a country's code; `Identified` adds `find` and `resolve`, for items with IDs and names; `Detailed` adds `get`, and a LAG, which has no name, is resolved by its ID alone; and `ucli.resources.editable.Editable` adds `create`, `update`, and `delete`. Each takes the resource's path, filter declaration, and models.
- **`find(name)`** returns the one resource with that name, looked up with the API's own filter, `name.eq(...)`; a site also matches its internal reference, such as `default`, and a DNS policy, which has no name, is found by its domain, which several policies may share, and a client, whose name the API cannot filter, by its MAC address. No match is a `NotFoundError`, and more than one an `AmbiguousNameError` listing their IDs. Sites have no get by ID in the API, so `sites.find` lists them.
- **`resolve(reference)`** returns the ID a person's reference names: what reads as a UUID is an ID, returned without a request, and anything else a name, which `find` finds. Front ends use it, so a person can name a resource instead of giving its ID, and every front end applies the same rule.

The library is asynchronous, built on httpx's `AsyncClient`, and has no synchronous variant. A front end that is synchronous, such as the CLI, runs an event loop for what it asks of the library.

## TLS

A console usually presents a self-signed certificate, which normal verification refuses. Turning verification off would let anyone between the user and the console read the API key, so the client offers, as `tls`:

- **`verify`** (the default): the system's trusted certificates and the host name, for a console with a certificate a public or private CA signed.
- **`Trust(certificate=pem)`**: a certificate the user has accepted, usually the console's own self-signed one, as the only trust anchor. Only that certificate, or one it signed, is accepted; the host name is not checked, because consoles' self-signed certificates name `unifi.local` or similar rather than the address used.
- **`insecure`**: no verification at all, for a disposable test server on the same machine only. The CLI never offers it for a console.

`presented_certificate(url)` reads the certificate a console presents, with only a TLS handshake, and says whether `verify` would accept it; its `fingerprint` is the SHA-256 a user compares. How a user accepts it belongs to the [CLI's profiles](cli.md#profiles).

## Models

Each resource has hand-written pydantic models, by role:

| Role | Base | Example | Unknown fields from the server |
| ---- | ---- | ------- | ------------------------------ |
| What a list returns | `Item`, a `Payload` with an ID | `NetworkSummary` | Kept aside, reported by `unknown_fields` |
| What a get returns | `Item`; `EditableDetails` for a resource a user changes, which has `as_write()` | `Network`, one model per management type behind one discriminated union | Kept aside, reported by `unknown_fields` |
| What a create or update sends | `WriteModel` | `NetworkWrite`, a union of the same shape | Refused: the caller wrote them |

Listing and getting return different models where the API does: a network's overview in a list leaves out its DHCP guarding and IP configuration, and a model that served both could not tell "not in the overview" from "not set". A DNS policy is listed in full, so a list and a get return the same `DnsPolicy`, one model per type.

Field names are snake_case in Python (`vlan_id`) and the API's camelCase on the wire and in files (`vlanId`), so a file matches the API reference.

What a user sets of a resource is its settings, models of neither role. A network's details and its write model share them, by management type: the details add what the console keeps itself, the ID, the metadata, and whether it is the site's default; the write model adds `to_wire()`, and narrows a setting a write cannot send, such as a VLAN ID above 4009. A part of a resource both read and written, such as a network's IPv4 configuration, is one settings model, held by both. No model is both a payload and a write model, so what a get returned cannot be sent by mistake: `as_write()` turns it into what an update would send to keep it unchanged. The transport parses every response keeping unknown fields aside at every depth, settings included, not only at the top.

**Stricter than the specification.** An IP address is an `IPv4Address`, not a string; a VLAN ID a write sends is an integer from 1 to 4009, never a string holding one, and one read back is any 802.1Q allows, from 1 to 4094, since the console gives a network it makes itself one above 4009; a closed set of strings is a `Literal`. A value the server sends that breaks one of these rules fails parsing loudly, and is either a bug in the model or a quirk to record (below), never something to coerce silently.

**Nothing invented.** A write model's optional field defaults to absent, and an absent field is left out of the request, so the console applies its own default. The proof of concept defaulted `mdnsForwardingEnabled` to `true`, which overrode the site's own setting; a field the API requires has no default in the model at all.

**Updates replace the whole resource.** The API's updates are `PUT`s of the complete resource (only firewall policies offer `PATCH`, of their logging alone, which `firewall_policies.patch(id, FirewallPolicyPatch(...))` sends), so a field the request leaves out is reset. Changing one field of a network is therefore get, change, put. If the get returned fields ucli does not model, because the console is newer than ucli, a put would drop them; `update` reads the resource itself first, and refuses one that has `unknown_fields`, naming them, rather than reset settings nobody asked to change. `as_write()` refuses a network holding a value no write can, such as the console's own network on VLAN 4040, since the update would be refused too, and so do `as_write()` and `update` for an item the console lets nobody change, such as a system-defined zone that is not configurable or a policy the console derives, which a resource's details say with `require_changeable()`.

### Models and the specification

The specification of the targeted version is kept as `spec/openapi.json`. A test compares each model's structure with it: field names, which fields are required, and the discriminator values. A model may be stricter in type than the specification, but may not differ in a name or a shape.

`spec/known-differences.toml` lists, each with its evidence, where the API's real behaviour differs from its specification, and where the specification contradicts itself. The first entries come from the proof of concept and the test server:

- `trustedDhcpServerIpAddresses` came back from a console with empty strings as placeholders when fewer than three servers were set, which UniFi support confirmed; the test server's Network 10.6.109 does not do it.
- A wrong API key is refused by UniFi OS before the Network application, with a body of its own instead of the API's error body.
- A system-defined network's metadata has `configurable`, a boolean the specification does not list.
- A switch that routes brings a gateway network the console makes itself, "Inter-VLAN routing", on VLAN 4040, above the specification's 4009; a write with that VLAN ID is refused.
- A DHCP server without a domain name comes back with an empty one.
- A filtered list of traffic matching lists has a total that counts every list.
- A traffic matching list's IPv4 range that does not rise is refused with 500, not as invalid.
- A port's PoE type is an integer whose values the specification lists as strings.
- An IPv4 ACL rule with a port filter is refused unless it has a protocol filter too.
- A filtered list of firewall zones, too, has a total that counts every zone.
- So do filtered lists of countries, DPI applications, and DPI categories.
- A derived RADIUS profile escapes a filter on its origin, whether it asks for derived profiles or the others.
- On a site with the zone-based firewall, a gateway network needs a zone, though the specification makes it optional.
- An update of a system-defined zone that is not configurable fails, often with 500, so ucli refuses it before sending.
- For a moment after a gateway network is deleted, listing the firewall zones is refused.
- A Teleport client's details do not declare the type they are chosen by.
- A port action on a device that is not online, such as a switch being provisioned again, is refused whatever the port, for a moment even after the device is listed online.
- A firewall policy the console derives itself may have no name, though the specification requires one.
- Network 10.6.109 neither gives nor takes a firewall policy's `reportFlowEnabled`, which the specification requires.
- The specification lists a firewall policy's named protocols in lowercase, such as `tcp_udp`, but its discriminator, and the console, use uppercase, such as `TCP_UDP`.

An entry of the kind `undocumented-field` lets a model declare a field its schema lacks; the comparison test reads them.

## Pagination

List endpoints take `offset` and `limit`, at most 200, and answer with a page: `offset`, `limit`, `count`, `totalCount`, and `data`. `list()` fetches pages of 200 until it has `totalCount` items, and returns them as a tuple; `list(limit=n)` stops after `n`.

Pages are read one after another, so a resource added or removed while they are read can shift the offsets: an item may be missed or appear twice. `list()` drops duplicates by ID, and if the total changed between pages, or the items read fall short of it, it fails with the code `list_changed` rather than return a list it knows may be incomplete.

An endpoint may count every item in its total, whatever the filter, as traffic matching lists do ([known difference](#models-and-the-specification) `unfiltered-total-count`); its `Endpoint` says so, and a filtered list of it is read until a page is shorter than asked for. Such a list cannot tell that it changed while it was read.

## Filtering

List endpoints, and a few deletions, take a `filter` in the API's own syntax:

| Form | Example |
| ---- | ------- |
| A property and a function | `name.like('iot*')`, `vlanId.in(10, 20)`, `deviceId.isNull()` |
| A set property and a set function | `features.contains('switching')`, `features.containsAny('switching', 'gateway')`, `interfaces.isEmpty()` |
| A combination | `and(enabled.eq(true), vlanId.ge(100))`, `or(...)` |
| A negation | `not(name.like('guest*'))` |

Strings are single-quoted, with a quote doubled to escape it; other values are integers, decimals, ISO 8601 timestamps, `true` or `false`, and UUIDs. In a `like` pattern, `*` stands for any text, `.` for any one character, and `\` before either for itself, so `domain.like('*.example.com')` also matches `nasexample.com`, and `'*\.example.com'` does not. A property that holds a set, such as a device's `features`, takes the set functions, `contains`, `containsAny`, `containsAll`, `containsExactly`, and `isEmpty`, with the values as arguments; the API reference also shows sets in brackets, `[1, 2]`, which the test server refuses as an argument, and ucli does too. Each endpoint lists which properties it filters by and with which functions: a network's `name` takes `like`, but `enabled` only `eq` and `ne`.

`ucli.filters` holds one typed expression tree, with two ways in and one way out:

- **Built in Python**: `field("name").like("iot*")`, combined with `&`, `|`, and `~`.
- **Parsed from text**: `parse("and(enabled.eq(true), vlanId.ge(100))")`, for what a person types; a mistake is refused with its position, before any request.
- **Rendered** to the API's syntax in one place, which owns the quoting and escaping.

Each resource declares what it can be filtered by, such as `NETWORK_FILTERS` for networks and `SITE_FILTERS` for sites: each property's type and allowed functions. `list(where=...)` checks the expression against it before sending, and refuses a property or function the endpoint does not allow. A test compares these declarations with the endpoint tables in the specification. The console checks again on its side, and refuses with `api.request.invalid-filter`.

## Errors

Every error is a `UcliError` with a safe message and a short `code`. A `Client` that cannot be built raises `UcliError` itself: an address that is not `https://` (`invalid_url`), an API key no header can carry (`invalid_api_key`), or a trusted certificate that is not one (`invalid_certificate`). Each subclass is a way a caller handles errors:

| Class | When | Carries |
| ----- | ---- | ------- |
| `TransportError` | The console could not be reached: connection refused, name not found, TLS verification failed (code `certificate_not_trusted`), timed out (`timed_out`) | `sent`: whether a request may have reached the console |
| `ApiError` | The console answered with an error | `status`, the API's `code` and `message`, `request_id` |
| `AuthenticationError` (an `ApiError`) | 401: the API key is missing, wrong, or revoked | |
| `NotFoundError` | 404: no such resource; or `find(name)` matched none | |
| `ResponseError` | The console answered with something ucli cannot read: not JSON, or not what the model expects; or a list changed while it was read (`list_changed`) | Which fields failed and why, never their values |
| `FilterError` | A filter expression that cannot be parsed, or that the resource does not allow | The position, for parsed text |
| `AmbiguousNameError` | `find(name)` matched more than one resource | Their IDs |
| `UnwritableError` | An update of a resource whose read had fields ucli does not model (`unknown_fields`), or `as_write()` of one holding values no write can (`unwritable_values`) | Their names |

A read, a get or one page of a list, is retried once after a connection failure, since it changes nothing; a second failure is raised. A change is never retried: a `TransportError` after a change was sent has `sent=True`, because the change may have happened, and its message says to check with a get.

## Not in v0.1

- **The cloud connector.** Ubiquiti's cloud can proxy the same API, at `https://api.ui.com/v1/connector/consoles/{consoleId}/proxy/network/integration`, with a Site Manager API key, reaching a console without a direct network path. It would be a second kind of profile and transport base; it waits until it is needed.
- **A synchronous client.** Only if a program needs one; it would share the models, filtering, and request building.
