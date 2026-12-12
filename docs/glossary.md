# Glossary

[Documentation index](README.md) · [Design overview](design/README.md) · [Coding conventions](conventions.md)

Code, CLI output, and documents use these terms with these meanings.

| Term | Meaning |
| ---- | ------- |
| Console | A device or server that runs the UniFi Network application and serves its API: a UniFi gateway or Cloud Key, or UniFi OS Server. |
| Network application | The UniFi Network application on a console; its version decides which endpoints the API has. |
| API | The UniFi Network integration API, at `/proxy/network/integration/v1/` on a console, authenticated by an API key. Never the private API the web application uses. |
| API key | A key created in the Network application, sent as `X-API-KEY`. A secret: never in output, errors, or files other than the credential store. |
| Profile | A saved console: its address, certificate, default site, and API key, under a local name. |
| Site | A site of the Network application; most resources belong to one. Every console has the site `default`. |
| Resource | A kind of thing the API manages, such as networks; also the module and object ucli has for it. |
| Summary | What a list returns for each item, such as `NetworkSummary`: fewer fields than a get returns. |
| Details | What a get returns for one item, such as `Network`: everything the API shows of it. |
| Settings | What of a resource a user sets, such as a network's name, VLAN ID, and IPv4 configuration: what its details and its write model share. |
| Write model | What a create or update sends, such as `NetworkWrite`: a resource's settings, and nothing the console keeps. |
| Wire name | A field's name in the API and in files, camelCase, such as `vlanId`; the Python name is snake_case, `vlan_id`. |
| Device | A UniFi device a site has adopted, such as a gateway, switch, or access point. |
| Power cycle | Cutting a switch port's PoE power and restoring it, which restarts the device the port powers. |
| Client | Something connected to a site now: a computer or phone, wired or wireless, or a VPN or Teleport connection. Named by its MAC address, as the API cannot filter clients by name. |
| Guest | A wired or wireless client whose access type is `GUEST`, which may be authorized, as by a hotspot voucher or a guest action, or not. |
| Pending device | A device the console sees waiting for a site to adopt it; it has no ID yet, so its MAC address tells it apart. |
| LAG | A link aggregation group: switch ports bonded into one link, on one switch, across an MC-LAG domain's two switches, or across a switch stack's units. It has no name, only an ID. |
| MC-LAG domain | Two switches paired, so a LAG can span both. |
| Switch stack | Switches joined to act as one, whose units a LAG can span. |
| DNS policy | A record a site's gateway answers DNS queries with, such as an A or an MX record, or a domain it forwards to another DNS server; named by its domain, which several may share. |
| Management type | A network's `management`: `GATEWAY`, `SWITCH`, or `UNMANAGED`, deciding its shape. |
| Filter | An expression in the API's filter syntax, such as `name.like('iot*')`; also its typed tree in `ucli.filters`. |
| Firewall zone | A group of a site's gateway networks, system-defined, such as Internal and External, or custom, which firewall policies allow or block traffic between; each gateway network is in exactly one. |
| Zone pair | A firewall zone traffic comes from and one it goes to: a firewall policy's source and destination zones, whose user-defined policies apply in an order of their own, some before the system-defined policies and some after. |
| Firewall policy | What a site's gateway does with traffic from one firewall zone to another, allow, block, or reject, by protocol, address, port, network, region, domain, application, and schedule; user-defined, system-defined, or derived by the console from other settings, which nobody may change. |
| ACL rule | A rule a site's switches enforce, letting through or blocking IPv4 traffic by address, network, and port, or a network's traffic by MAC address; the rules apply in an order, which only a move changes. |
| Traffic matching list | A named list of ports, IPv4 addresses, or IPv6 addresses on a site, which rules such as firewall policies match traffic against. |
| Unknown field | A field a console returned that ucli does not model, such as one a newer Network application added; an update refuses a resource that has one. |
| Known difference | A recorded way the API's behaviour differs from its specification, in `spec/known-differences.toml`, with its evidence. |
| Test server | The disposable UniFi OS Server the live suite runs against. |
