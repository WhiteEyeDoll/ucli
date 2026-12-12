# Command line

[Design overview](README.md) · [Architecture](architecture.md) · [Client library](client.md)

> **Status: implemented.**

What the proof of concept got wrong, and this design answers: its interactive prompts were patched together one field at a time, driving it without them took long command lines, and everything came from environment variables, with no configuration file.

## Commands

```text
ucli [GLOBAL OPTIONS] RESOURCE ACTION [ARGUMENTS] [OPTIONS]
```

| Command | Does |
| ------- | ---- |
| `ucli profile add NAME [--url URL] [--api-key-stdin] [--fingerprint SHA256] [--site SITE] [--timeout SECONDS]` | Saves a console as a profile: its address, API key, certificate, and default site |
| `ucli profile list`, `show [NAME]`, `remove NAME`, `default NAME` | Manage the saved profiles |
| `ucli profile check [NAME]` | Connects, and reports the Network application's version and the sites the key can see |
| `ucli sites list` | Lists the console's sites |
| `ucli networks list [--filter EXPR] [--limit N]` | Lists a site's networks |
| `ucli networks get NETWORK` | Shows one network in full |
| `ucli networks create [-f FILE] [--no-confirm]` | Creates a network from a file, or interactively |
| `ucli networks edit NETWORK [-f FILE \| --set FIELD=VALUE ...] [--no-confirm]` | Changes a network in the editor, from a file, or field by field |
| `ucli networks delete NETWORK [--no-confirm]` | Deletes a network |
| `ucli networks references NETWORK` | Shows what refers to a network, such as WiFi broadcasts |
| `ucli dns-policies list`, `get`, `create`, `edit`, `delete` | The same, for a site's DNS policies: the records its gateway answers, and the domains it forwards |
| `ucli traffic-matching-lists list`, `get`, `create`, `edit`, `delete` | The same, for a site's lists of ports and addresses, which rules match traffic against |
| `ucli acl-rules list`, `get`, `create`, `edit`, `delete` | The same, for what a site's switches let through, or block, by IPv4 address, network, and port, or by MAC address |
| `ucli firewall-zones list`, `get`, `create`, `edit`, `delete` | The same, for the groups of a site's gateway networks that firewall policies allow or block traffic between; a system-defined zone that is not configurable is refused before anything is sent |
| `ucli firewall-policies list`, `get`, `create`, `edit`, `delete` | The same, for what a site's gateway allows or blocks between firewall zones, listed with their zones' names; an edit of a policy the console derives is refused before anything is sent |
| `ucli acl-rules move RULE --before RULE \| --after RULE [--no-confirm]` | Moves an ACL rule just before or after another, showing the order before and after as a diff to confirm, and lists the rules in their new order |
| `ucli firewall-policies move POLICY --before PLACE \| --after PLACE [--no-confirm]` | The same, for a policy among those between the same two zones; a place is a policy, or `system-defined` for the system-defined policies, which a policy may be moved past |
| `ucli firewall-policies logging POLICY [--syslog\|--no-syslog] [--flows\|--no-flows] [--no-confirm]` | Patches only whether a policy logs what it matches to syslog, and reports it in Insights Flows, once confirmed; a derived policy is refused before asking, and Network 10.6 refuses flows |
| `ucli devices list`, `get`, `statistics` | Lists a site's adopted devices, and shows one in full, with its ports and radios as tables, or its latest statistics, such as its uptime, load, and uplink rates |
| `ucli devices adopt MAC-ADDRESS [--ignore-device-limit] [--no-confirm]` | Adopts a device pending adoption into the site, once confirmed, and says its state, which is ADOPTING for a while; refuses, before asking, a device the site may not adopt |
| `ucli devices restart DEVICE [--no-confirm]` | Restarts a device, once confirmed |
| `ucli devices remove DEVICE [--no-confirm]` | Removes a device from the site, which resets one that is online to factory defaults, once its name is typed, as for `delete` |
| `ucli devices power-cycle DEVICE PORT [--no-confirm]` | Cuts a port's PoE power and restores it, restarting what it powers, once confirmed; the console refuses a port without PoE |
| `ucli device-tags list`, `radius-profiles list`, `vpn-servers list`, `site-to-site-vpn-tunnels list`, `wans list` | Lists a site's device tags, RADIUS profiles, VPN servers, site-to-site VPN tunnels, and WANs, which the API has no get of; WANs cannot be filtered |
| `ucli countries list`, `dpi-applications list`, `dpi-categories list` | Lists the console's countries, whose codes a firewall policy's regions are, and the applications and categories of applications its deep packet inspection recognises, whose IDs a policy's traffic filters name |
| `ucli clients list`, `get` | Lists the clients connected to a site, and shows one in full; a client is named by its MAC address, as the API cannot filter clients by name |
| `ucli clients authorize-guest CLIENT [--time-limit-minutes N] [--data-usage-limit-mbytes N] [--rx-rate-limit-kbps N] [--tx-rate-limit-kbps N] [--no-confirm]`, `unauthorize-guest CLIENT [--no-confirm]` | Authorizes a guest with new limits, replacing any authorization it has, or unauthorizes and disconnects it, once confirmed, and shows the authorization granted or revoked |
| `ucli pending-devices list` | Lists the devices the console sees pending adoption, by their MAC addresses |
| `ucli lags list`, `get`, `mc-lag-domains list`, `get`, `switch-stacks list`, `get` | Lists a site's link aggregation groups (LAGs), MC-LAG domains, and switch stacks, naming their switches by device name, and shows one in full; a LAG has no name, so `get` takes its ID |

Every resource follows the same verbs: `list`, `get`, `create`, `edit`, and `delete`, from one implementation, `ucli.cli.resources`, which a resource gives only what is its own: its columns, the names of what its rows refer to by ID, such as a firewall policy's zones, which a table looks up once, the shapes it can take, such as a network's management types, and what it is named by; and, for `move`, the order an item has a place in. Global options: `--profile NAME` (`-p`), `--site SITE`, `--output table|json|yaml` (`-o`), `--version`, and `--help` (`-h`).

Each command parses its options, then runs what it asks of the [asynchronous library](client.md#using-it) in one event loop, and renders the result after the loop ends. Prompts and the editor that a change needs between two requests, such as its confirmation, run in a worker thread, so the event loop is never blocked.

### Referring to resources

`NETWORK`, `DNS_POLICY`, `TRAFFIC_MATCHING_LIST`, `ACL_RULE`, `FIREWALL_ZONE`, `FIREWALL_POLICY`, `DEVICE`, and `SITE` take an ID or a name, a DNS policy's being its domain, which the library's [`resolve`](client.md#using-it) turns into an ID: what reads as a UUID is an ID, and anything else a name, which `find` looks up: a name that matches more than one is refused, listing the matches' IDs. A site also matches its internal reference, such as `default`.

### Shell completion

`--install-completion` and `--show-completion` set up completion for the user's shell. Commands, options, and profile names complete from the configuration alone; the names of sites and a site's resources complete only from a profile that answers within a second, and complete nothing otherwise, so a slow or unreachable console never stalls the shell.

## Profiles

A profile is one console and how to reach it. The configuration file is `$XDG_CONFIG_HOME/ucli/config.yaml` (`~/.config/ucli/` by default):

```yaml
default: home
profiles:
  home:
    url: https://192.0.2.1
    site: default
    certificate: certificates/home.pem
    timeout: 10
```

- **`profile add`** asks for what is missing: the address, then the API key, hidden as it is typed. It connects, shows the certificate's SHA-256 fingerprint and asks whether to trust it, the way SSH asks about a new host, and saves the accepted certificate beside the configuration. `--fingerprint SHA256` accepts the certificate without asking if, and only if, its fingerprint matches, for unattended setup. A certificate the system's own certificates verify is not asked about or saved. It then lists the sites the key can see, which checks the key: one site is the default; of several, the user chooses, or, with nobody to ask, none is saved and `default` is used. Each value can be given as an option instead, and the key on standard input (`--api-key-stdin`), so a script can add a profile without prompts. Nothing is saved until all of this succeeds.
- **API keys** go in the system keyring, under the service `ucli` and the profile's name. Only a keyring that encrypts what it keeps counts: macOS Keychain, Secret Service, or KWallet. Where there is none, such as in a container, `credentials: file` in the configuration keeps them in `credentials.yaml` beside it instead, under `api_keys`, readable by the user alone.
- **Files** are written privately and atomically, and refused when another user than its owner or root owns them, or when anyone else can change them; `credentials.yaml` also when anyone else can read it.
- **Choosing a profile.** `--profile`, else `UCLI_PROFILE`, else the default, else the only profile saved. The first profile added becomes the default.
- **Environment variables** stand in for a profile, for scripts and CI: `UCLI_URL` and `UCLI_API_KEY`, with `UCLI_CERTIFICATE`, the path of a PEM file, for a certificate to trust, so CI needs no configuration file. A profile chosen as well as `UCLI_URL` is refused, as is `UCLI_API_KEY` or `UCLI_CERTIFICATE` without `UCLI_URL`, so a key is never sent to a console it was not meant for. `UCLI_SITE` overrides the profile's site, and `--site` overrides both; without any, the site is `default`.

## Input

A resource is read from and written to files as the API shapes it, in YAML or JSON, with the API's field names, so a file matches the API reference.

- **From a file.** `create -f network.yaml`, or `-f -` for standard input.
- **In the editor.** `edit NETWORK` opens the network as YAML in `$VISUAL` or `$EDITOR`. Fields the API sets itself, such as `id` and `metadata`, are left out of the file. When the editor closes, the file is checked against the model; a mistake reopens the editor with the error at the top, and an unchanged or emptied file cancels.
- **Field by field.** `edit NETWORK --set enabled=false --set vlanId=30` changes the named fields and nothing else, without an editor. A value is read as YAML, so `true`, `30`, and `[a, b]` have their types, and `null` removes a field; a dotted name, such as `dhcpGuarding.trustedDhcpServerIpAddresses`, reaches into a mapping. A file and `--set` together are refused.
- **Interactively.** `create` without `-f`, at a terminal, asks only the choices that decide the resource's shape, such as a network's management type, then opens the editor on a template of that shape: the fields to fill in, optional ones commented out, each with a line from the API reference above it and what it takes beside it, such as `an integer from 1 to 4009`.
- **Round trip.** `get -o yaml` prints the same shape `create -f` and `edit -f` read, and those ignore the fields the API sets itself, so a network can be copied or kept in version control.

An update replaces the whole resource ([why](client.md#models)), so every way of editing starts from what the console holds now. An edit that changes nothing sends nothing: from a file or `--set` it says so and succeeds; in the editor it cancels.

## Confirmation

Nothing that changes a network is sent without confirmation:

- **Create and edit** show what will change, as a diff of the YAML for an edit, and ask `Apply? [y/N]`.
- **Delete** shows the network and what refers to it, and asks the user to type its name, since deleting a network can cut devices off.
- **`--no-confirm`** makes the change without asking, for scripts; what it does is still shown. Without a terminal, a change without `--no-confirm` is refused before anything is sent.

## Output

- **`table`**, the default wherever the output goes, so a command prints the same thing at a terminal and in a pipe: chosen columns for people. Its layout is not a contract.
- **`json`** and **`yaml`**: the API's shapes, a list as a list, for scripts and files. These are contracts.

`output: json` or `output: yaml` in the configuration changes the default. Errors go to standard error in table output, as `error[CODE]: MESSAGE`; in JSON and YAML output, an error is a document `{"error": {"code": ..., "message": ...}}` on standard output, so a script reads one stream. Prompts, what a change will do, and what was done, such as `Deleted the network 'iot'.`, go to standard error, so standard output holds only results.

## Errors and exit statuses

| Exit status | Meaning |
| :---------: | ------- |
| `0` | Done |
| `1` | The console or the connection failed, or the user cancelled |
| `2` | The command, its options, its input, or the configuration is wrong; a name that matches more than one resource; a filter that cannot be used; a change nobody is there to confirm |
| `130` | Interrupted |

Each error has a short code, such as `not_found`, `authentication_failed`, `confirmation_required`, or `invalid_input`; when the console gave its own, such as `api.network.validation.gateway-not-found-on-site`, it is shown too. When the outcome of a change is unknown, the message says so and how to check. Messages never hold the API key, a request body, or a traceback.
