# Client library

[Design overview](README.md) · [Architecture](architecture.md) · [Command line](cli.md)

> **Status: draft for review.** Nothing here is implemented yet. The examples show the intended shape, not working code.

## The API it targets

ucli targets the latest UniFi Network API: v11.1.61 when this was written, documented at `https://developer.ui.com/network/v11.1.61/`. Its OpenAPI specification is kept in the repository, beside a list of [known differences](#models-and-the-specification), and moving to a newer version is a deliberate change that updates both.

A console may run an older Network application: the [test server](../../TODO.md#a-disposable-test-server-unifi-os-server), UniFi OS Server 6.0.24, bundles 10.6.109. The client does not refuse an older one. `Client.info()` reports the version, and an endpoint the console does not have fails as any request the console refuses.

## Using it

```python
from ucli import Client
from ucli.filters import field

with Client("https://192.0.2.1", api_key=key) as client:
    print(client.info().application_version)
    site = client.sites.get("default")
    networks = client.networks(site.id)
    for summary in networks.list(where=field("vlanId").ge(100)):
        print(summary.name, summary.vlan_id)
    iot = networks.get(summary.id)
```

- **`Client(url, *, api_key, tls=..., timeout=...)`** opens one HTTP session to one console and closes it on leaving the `with` block. `url` is the console's own address; the client adds `/proxy/network/integration/v1/`.
- **Resources** are reached from the client: global ones as attributes (`client.sites`), site-scoped ones by site (`client.networks(site_id)`). A resource is a thin object over the transport; creating one sends nothing.
- **Operations** are methods named after the API's, with typed arguments and results: `list`, `get`, `create`, `update`, `delete`, and resource-specific ones such as `networks.references(id)`.

The library is synchronous, built on httpx. [Asynchronous use](#open-questions) is an open question.

## TLS

A console usually presents a self-signed certificate, which normal verification refuses. Turning verification off would let anyone between the user and the console read the API key, so the client offers, as `tls`:

- **`verify`** (the default): the system's trusted certificates and the host name, for a console with a certificate a public or private CA signed.
- **`trust(certificate)`**: a certificate the user has accepted, usually the console's own self-signed one, as the only trust anchor. Only that certificate, or one it signed, is accepted; the host name is not checked, because consoles' self-signed certificates name `unifi.local` or similar rather than the address used.
- **`insecure`**: no verification at all, for a disposable test server on the same machine only. The CLI never offers it for a console.

How a user accepts a certificate in the first place belongs to the [CLI's profiles](cli.md#profiles).

## Models

Each resource has hand-written pydantic models, by role:

| Role | Base | Example | Unknown fields from the server |
| ---- | ---- | ------- | ------------------------------ |
| What a list returns | `Payload` | `NetworkSummary` | Kept aside, reported by `unknown_fields` |
| What a get returns | `Payload` | `Network`, one model per management type behind one discriminated union | Kept aside, reported by `unknown_fields` |
| What a create or update sends | `WriteModel` | `NetworkWrite`, a union of the same shape | Refused: the caller wrote them |

Listing and getting return different models because the API does: a network's overview in a list leaves out its DHCP guarding and IP configuration, and a model that served both could not tell "not in the overview" from "not set".

Field names are snake_case in Python (`vlan_id`) and the API's camelCase on the wire and in files (`vlanId`), so a file matches the API reference.

**Stricter than the specification.** An IP address is an `IPv4Address`, not a string; a VLAN ID is 1–4009, and only the default network is 1; a closed set of strings is a `Literal`. A value the server sends that breaks one of these rules fails parsing loudly, and is either a bug in the model or a quirk to record (below), never something to coerce silently.

**Nothing invented.** A write model's optional field defaults to absent, and an absent field is left out of the request, so the console applies its own default. The proof of concept defaulted `mdnsForwardingEnabled` to `true`, which overrode the site's own setting; a field the API requires has no default in the model at all.

**Updates replace the whole resource.** The API's updates are `PUT`s of the complete resource (only firewall policies offer `PATCH`), so a field the request leaves out is reset. Changing one field of a network is therefore get, change, put. If the get returned fields ucli does not model, because the console is newer than ucli, a put would drop them; `update` refuses a resource whose read had `unknown_fields`, naming them, rather than reset settings nobody asked to change.

### Models and the specification

The specification of the targeted version is kept as `spec/openapi.json`. A test compares each model's structure with it: field names, which fields are required, and the discriminator values. A model may be stricter in type than the specification, but may not differ in a name or a shape.

`spec/known-differences.yaml` lists, each with its evidence, where the API's real behaviour differs from its specification, and where the specification contradicts itself. The first entries come from the proof of concept and the test server:

- `trustedDhcpServerIpAddresses` comes back with empty strings as placeholders when fewer than three servers are set, which UniFi support confirmed.
- Error bodies carry `statusCode`, `statusName`, `timestamp`, `requestPath`, and `requestId` beside the `code` and `message` the specification describes.

## Pagination

List endpoints take `offset` and `limit`, at most 200, and answer with a page: `offset`, `limit`, `count`, `totalCount`, and `data`. `list()` fetches pages of 200 until it has `totalCount` items, and returns them as a tuple; `list(limit=n)` stops after `n`.

Pages are read one after another, so a resource added or removed while they are read can shift the offsets: an item may be missed or appear twice. `list()` drops duplicates by ID, and if the total changed between the first page and the last, it fails rather than return a list it knows may be incomplete.

## Filtering

List endpoints, and a few deletions, take a `filter` in the API's own syntax:

| Form | Example |
| ---- | ------- |
| A property and a function | `name.like('iot*')`, `vlanId.in(10, 20)`, `deviceId.isNull()` |
| A combination | `and(enabled.eq(true), vlanId.ge(100))`, `or(...)` |
| A negation | `not(name.like('guest*'))` |

Strings are single-quoted, with a quote doubled to escape it; other values are integers, decimals, ISO 8601 timestamps, `true` or `false`, UUIDs, and sets in brackets. Each endpoint lists which properties it filters by and with which functions: a network's `name` takes `like`, but `enabled` only `eq` and `ne`.

`ucli.filters` holds one typed expression tree, with two ways in and one way out:

- **Built in Python**: `field("name").like("iot*")`, combined with `&`, `|`, and `~`.
- **Parsed from text**: `parse("and(enabled.eq(true), vlanId.ge(100))")`, for what a person types; a mistake is refused with its position, before any request.
- **Rendered** to the API's syntax in one place, which owns the quoting and escaping.

Each resource declares what it can be filtered by, `NETWORK_FILTERS` for networks: each property's type and allowed functions. `list(where=...)` checks the expression against it before sending, and refuses a property or function the endpoint does not allow. A test compares these declarations with the endpoint tables in the specification. The console checks again on its side, and refuses with `api.request.invalid-filter`.

## Errors

Every error is a `UcliError` with a safe message and a short `code`. Each subclass is a way a caller handles errors:

| Class | When | Carries |
| ----- | ---- | ------- |
| `TransportError` | The console could not be reached: connection refused, name not found, TLS verification failed, timed out | `sent`: whether a request may have reached the console |
| `ApiError` | The console answered with an error | `status`, the API's `code` and `message`, `request_id` |
| `AuthenticationError` (an `ApiError`) | 401: the API key is missing, wrong, or revoked | |
| `NotFoundError` (an `ApiError`) | 404: no such resource | |
| `ResponseError` | The console answered with something ucli cannot read: not JSON, or not what the model expects | Which fields failed, never their values |
| `FilterError` | A filter expression that cannot be parsed, or that the resource does not allow | The position, for parsed text |
| `UnknownFieldsError` | An update of a resource whose read had fields ucli does not model | Their names |

A `TransportError` after a change was sent has `sent=True`: the change may have happened. Nothing retries it; the message says to check with a get.

## Open questions

1. **Synchronous only?** A synchronous client suits the CLI and scripts. An asynchronous one could share the models, filtering, and request building, with only the transport duplicated; it is worth adding only when a front end, such as a TUI, needs it.
2. **The cloud connector.** Ubiquiti's cloud can proxy the same API, at `https://api.ui.com/v1/connector/consoles/{consoleId}/proxy/network/integration`, with a Site Manager API key. Supporting it would be a second kind of profile and transport base; leave it until asked for.
3. **Retrying reads.** Whether a get or a list retries once after a connection failure, as it changes nothing. A change is never retried, whatever is decided here.
4. **Resolving names.** The CLI lets a person name a network instead of giving its ID (see [references](cli.md#referring-to-resources)). Whether the library offers the same, as `networks.find(name)` over `name.eq(...)`, or leaves it to front ends.
