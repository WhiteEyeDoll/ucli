# Architecture

[Design overview](README.md) · [Client library](client.md) · [Command line](cli.md)

> **Status: decided and implemented.**

## Goals and non-goals

ucli reads and changes the configuration of a UniFi Network application through its integration API, the one a UniFi console or UniFi OS Server serves at `/proxy/network/integration/v1/`, authenticated by an API key. It offers a Python library and a CLI built on it.

ucli is not a controller, a monitoring system, or a backup tool. It does not use the private, cookie-authenticated API the UniFi web application uses, nor the cloud Site Manager API; reaching a console through Ubiquiti's cloud connector is a possible later addition ([not in v0.1](client.md#not-in-v01)).

## Dependency direction

Arrows mean "uses".

```mermaid
flowchart TD
    CLI[ucli.cli: options, prompts, editor, confirmation wording, rendering, exit statuses] --> Application[ucli.application: configuration, profiles, credentials, consoles, resource files, confirmed changes]
    CLI --> Resources
    CLI --> Filters
    Application --> Client
    Application --> Resources
    Client[ucli.client: Client, the entry point] --> Resources[ucli.resources: one module per API resource]
    Resources --> Transport[ucli.transport: HTTP, authentication, TLS, errors, pages]
    Resources --> Filters[ucli.filters: filter expressions]
    Resources --> Models[ucli.models: shared bases and value types]
    Transport --> Errors[ucli.errors]
    Transport --> Models
    Filters --> Errors
```

The CLI is a front end: a package a person uses ucli through. Every other package is library code, and none imports a front end, Typer, Click, or Rich, so a terminal UI could be a front end of its own.

`ucli.application` is the application layer every front end shares: what a front end would otherwise repeat, such as which profile and site a command uses, how a file holding a resource is read, and the steps of a confirmed change. What only a front end can do, asking a person or running their editor, reaches it as a callback, which it runs in a worker thread. A front end opens a console only through it, never a `Client` of its own, and reads the resources' models and calls their operations on the console it opened. The application layer is library code, not part of the documented library API in v0.1: a program may build a `Client` from its own settings instead.

`tests/test_architecture.py` enforces all of this from the source, and lists the front ends in one place, `FRONT_ENDS`.

## Packages

Paths are under `src/ucli/`.

| Path | Owns | Does not own |
| ---- | ---- | ------------ |
| `errors.py` | `UcliError` and its subclasses, each with a code | Wording for a terminal |
| `models.py` | The shared model bases (`Record`, `Payload`, `Settings`, `WriteModel`) and the value types resources share, such as an IP address or a VLAN ID | A resource's own models |
| `transport.py` | One asynchronous HTTP session to one console: the base URL, the `X-API-KEY` header, TLS verification, timeouts, the one retry of a read, JSON decoding, translating error responses into `ApiError`, and fetching a list endpoint's pages | What a resource's paths or bodies mean |
| `filters.py` | Filter expressions: the tree, its rendering to the API's syntax, the parser from that syntax, and checking an expression against what a resource allows | Which properties a resource filters by |
| `resources/<name>.py` | One API resource, such as `networks.py`: its read and write models, its filterable properties, and its operations, as methods over the transport | HTTP, presentation |
| `resources/listing.py` | What every list endpoint offers, which each resource builds on: `list`, filtered and limited, `find` by name, and `resolve` of a name or ID; and `get`, where the API has it | A resource's paths and models |
| `resources/editable.py` | What every resource a user changes offers: `create`, `update`, which refuses an item with unknown fields, and `delete`; and turning an item's details into what an update sends | A resource's paths and models |
| `client.py` | `Client`, which opens the transport and hands out resources | Configuration files, credentials |
| `application/` | What every front end shares, one module each: ucli's private files and the YAML they hold (`files.py`); the configuration file (`config.py`); API keys in the keyring or a private file (`credentials.py`); saved profiles, environment overrides, and the connection a command uses (`profiles.py`); adding a console, with its certificate and default site, and checking one (`connecting.py`); opening a console and resolving its site (`console.py`); a resource as a file holds it, and `--set`'s field paths (`documents.py`); and creating, changing, reordering, and acting on an item, such as deleting it or power-cycling a port, confirmed (`changes.py`) | Prompts, the editor, rendering, options, exit statuses |
| `cli/` | Commands and options, prompts, the editor, the wording of a confirmation, create templates, rendering, error codes and exit statuses, and the event loop each command runs the application in; the commands every resource has, once, in `resources.py` | HTTP, the API's paths, opening a console, the configuration file's and a resource file's formats, the steps of a change |

## Rules that cross every layer

- An API key is held by the transport and never appears in an error, a log line, output, or a model's `repr`; nor does anything the API marks as secret, such as a WiFi passphrase.
- An error message may carry the `code` and `message` of the API's own error body, and the type of an underlying exception; never that exception's text, any other part of a response, or a request body.
- A request that changes something is sent once. When its outcome is unknown, because the connection failed or timed out after it was sent, the error says so and nothing retries it.
