# Changelog

## v0.1.0 (Mallard), unreleased

The first release, rebuilt from the proof of concept.

- A live suite against a disposable UniFi OS Server, built from Ubiquiti's own installer and run with rootless podman, with an emulated gateway and switch adopted and the zone-based firewall on.
- The project's checks, CI, and release workflow: lint, formatting, types, duplication, spelling, tests with 95% coverage, package and container builds, and a dependency audit.
- The command line: `profile`, `sites list`, `networks` with `list`, `get`, `create`, `edit`, `delete`, and `references`, `dns-policies`, `traffic-matching-lists`, `acl-rules`, `firewall-zones`, and `firewall-policies` with the same, but `references`, `move` of `acl-rules` and `firewall-policies`, which changes the order they apply in, `devices` with `list` and `get`, and `list` of `device-tags`, `radius-profiles`, `vpn-servers`, `site-to-site-vpn-tunnels`, `wans`, `countries`, `dpi-applications`, and `dpi-categories`; changes from a file, `--set`, or the editor, with a template that describes each field, confirmed before they are sent; table, JSON, and YAML output; and exit statuses that tell a wrong command from a failed console.
- Profiles: the configuration file, API keys in the system keyring or a private file, accepted certificates, and `UCLI_*` environment variables for scripts and CI.
- An asynchronous client library for the integration API, v11.1.61: sites, networks, DNS policies, traffic matching lists, ACL rules and their order, firewall zones, firewall policies and their order between each pair of zones, reading devices, and the supporting lists (countries, DPI applications and categories, device tags, RADIUS profiles, VPN servers, site-to-site VPN tunnels, and WANs), with typed models by network management type, DNS policy type, list type, rule type, and each kind of a firewall policy's action, protocol, traffic filter, and schedule, pagination, filter expressions with sets, TLS by verification or a trusted certificate, and errors that never show an API key or a response's data.
