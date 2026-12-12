# ucli

A Python client library and command-line tool for the [UniFi Network API](https://developer.ui.com/), the integration API a UniFi console or UniFi OS Server serves at `/proxy/network/integration/`.

> **Status:** being rebuilt. The first proof of concept, on `main`, is being replaced on the `rebuild` branch; `v0.1.0` follows once the rebuild is done. The client library and the command line work for sites, networks, DNS policies, traffic matching lists, ACL rules, firewall zones, firewall policies, reading, adopting, restarting, and removing devices, their latest statistics, power-cycling a port's PoE, reading devices pending adoption, clients and authorizing guests, switching (LAGs, MC-LAG domains, and switch stacks), and the supporting lists (countries, DPI applications and categories, device tags, RADIUS profiles, VPN servers, site-to-site VPN tunnels, and WANs): see the [command line's design](docs/design/cli.md) for its commands.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) and the [documentation index](docs/README.md).

## License

[MIT](LICENSE)
