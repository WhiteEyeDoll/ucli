"""The ``ucli`` command and its global options."""

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as installed_version
from typing import Annotated

import typer

from ucli.application.config import OutputFormat
from ucli.cli.commands import (
    acl_rules,
    clients,
    countries,
    device_tags,
    devices,
    dns_policies,
    dpi,
    firewall_policies,
    firewall_zones,
    networks,
    profile,
    radius_profiles,
    sites,
    switching,
    traffic_matching_lists,
    vpn,
    wans,
)
from ucli.cli.completion import complete_profiles, complete_sites
from ucli.cli.failures import UcliGroup
from ucli.cli.invocation import Invocation
from ucli.cli.release import describe
from ucli.cli.runtime import Runtime


def _show_version(value: bool) -> None:
    if not value:
        return
    try:
        shown = describe(installed_version("ucli"))
    except PackageNotFoundError:
        # Run from a source tree that was never installed.
        shown = "ucli (version unknown)"
    typer.echo(shown)
    raise typer.Exit


app = typer.Typer(
    cls=UcliGroup,
    no_args_is_help=True,
    context_settings={"help_option_names": ["-h", "--help"]},
    pretty_exceptions_enable=False,
)
app.add_typer(profile.app, name="profile")
app.add_typer(sites.app, name="sites")
app.add_typer(networks.app, name="networks")
app.add_typer(dns_policies.app, name="dns-policies")
app.add_typer(devices.app, name="devices")
app.add_typer(devices.pending, name="pending-devices")
app.add_typer(clients.app, name="clients")
app.add_typer(traffic_matching_lists.app, name="traffic-matching-lists")
app.add_typer(acl_rules.app, name="acl-rules")
app.add_typer(firewall_zones.app, name="firewall-zones")
app.add_typer(firewall_policies.app, name="firewall-policies")
app.add_typer(device_tags.app, name="device-tags")
app.add_typer(radius_profiles.app, name="radius-profiles")
app.add_typer(vpn.servers, name="vpn-servers")
app.add_typer(vpn.tunnels, name="site-to-site-vpn-tunnels")
app.add_typer(wans.app, name="wans")
app.add_typer(switching.lags, name="lags")
app.add_typer(switching.mc_lag_domains, name="mc-lag-domains")
app.add_typer(switching.switch_stacks, name="switch-stacks")
app.add_typer(countries.app, name="countries")
app.add_typer(dpi.applications, name="dpi-applications")
app.add_typer(dpi.categories, name="dpi-categories")


@app.callback()
def main(
    context: typer.Context,
    *,
    profile_name: Annotated[
        str | None,
        typer.Option(
            "--profile",
            "-p",
            metavar="NAME",
            help="The profile to use; else UCLI_PROFILE, or the default.",
            autocompletion=complete_profiles,
        ),
    ] = None,
    site: Annotated[
        str | None,
        typer.Option(
            metavar="SITE",
            help="The site, by name or ID; else the profile's, or default.",
            autocompletion=complete_sites,
        ),
    ] = None,
    output: Annotated[
        OutputFormat | None,
        typer.Option(
            "--output",
            "-o",
            metavar="FORMAT",
            help="table for people, or json or yaml for scripts.",
        ),
    ] = None,
    _version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_show_version,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = False,
) -> None:
    """Manage a UniFi Network application through its API."""
    # A test passes its own runtime in Typer's obj.
    given = context.obj
    runtime = given if isinstance(given, Runtime) else Runtime.system()
    context.obj = Invocation(runtime, profile=profile_name, site=site, output=output)
