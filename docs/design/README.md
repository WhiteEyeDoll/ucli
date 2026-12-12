# Design overview

[Documentation index](../README.md) · [Contributing](../../CONTRIBUTING.md) · [Conventions](../conventions.md) · [Glossary](../glossary.md)

These documents describe how ucli is built and why. ucli is a Python client library for the UniFi Network API, and a command-line tool built on it. Its central rule is that nothing changes a network that the user did not ask for and confirm, and that what ucli knows about the API is checked against a real server, not assumed from documents.

> **Status: decided and implemented for sites, networks, DNS policies, traffic matching lists, ACL rules, firewall zones, firewall policies, reading, adopting, restarting, and removing devices, their latest statistics, power-cycling a port's PoE, reading devices pending adoption, clients and authorizing guests, switching (LAGs, MC-LAG domains, and switch stacks), and the supporting lists (countries, DPI applications and categories, device tags, RADIUS profiles, VPN servers, site-to-site VPN tunnels, and WANs).** Written before the code it describes, during the rebuild, and reviewed; the code follows it.

## Read by concern

| Document | Answers |
| -------- | ------- |
| [Architecture](architecture.md) | Which package owns the transport, the models, filtering, the application layer front ends share, and the terminal? Which may import which? |
| [Client library](client.md) | How a program talks to a console: the client, resources, models, pagination, filtering, errors, and the API version ucli targets |
| [Command line](cli.md) | The commands, profiles and credentials, input, output, confirmation, and exit statuses |

## Core decisions

1. **The library is the product.** The CLI is one front end built on it, and never the other way round; anything the CLI does with the API, a program can do through the library.
2. **ucli's own models are the typed layer.** There is no official SDK. The models are written by hand and are stricter than Ubiquiti's OpenAPI specification, which is a reference for structure and for drift between versions, not an authority on types.
3. **The server is the authority on behaviour.** The API's behaviour is checked against a disposable UniFi OS Server; what the documents say and the server does differently is recorded with its evidence.
4. **Nothing is invented.** The library sends only what its caller gave: it adds no defaults that would override the console's own, and a change whose outcome is unknown is never sent again.
5. **A change is confirmed.** The CLI shows what a change will send and asks before sending it; the library leaves authorization to its caller.
6. **Presentation stays at the edge.** The library never prompts or prints; prompts, tables, and documents belong to the front end.
7. **Asynchronous.** The library's operations are coroutines over one asynchronous HTTP session; a synchronous front end runs an event loop for them.
