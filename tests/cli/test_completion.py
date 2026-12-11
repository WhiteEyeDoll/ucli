"""Completing names: profiles from the configuration, sites and a site's
resources from a console that answers within a second."""

import asyncio

import pytest
import typer

from tests.support.fake_api import DEVICES, FakeApi, unmanaged
from ucli.cli.commands.devices import DEVICES as DEVICE_COMMANDS
from ucli.cli.commands.networks import NETWORKS
from ucli.cli.completion import complete_profiles, complete_sites, completing
from ucli.cli.main import app
from ucli.cli.runtime import Runtime

complete_networks = completing(NETWORKS.names)


def context(runtime: Runtime | None, **options: str) -> typer.Context:
    """The context a completion callback gets: the root command's, with the
    global options given so far."""
    command = typer.main.get_command(app)
    root = typer.Context(command, obj=runtime)
    root.params = dict(options)
    return typer.Context(command, parent=root)


@pytest.mark.usefixtures("home")
def test_profiles_complete_from_the_configuration(runtime: Runtime):
    assert complete_profiles(context(runtime), "ho") == ["home"]
    assert complete_profiles(context(runtime), "x") == []


def test_a_broken_configuration_completes_nothing(
    runtime: Runtime, private_configuration
):
    private_configuration.mkdir(parents=True)
    (private_configuration / "config.yaml").write_text("[")
    assert complete_profiles(context(runtime), "") == []


@pytest.mark.usefixtures("home")
def test_networks_and_sites_complete_from_the_console(runtime: Runtime, api: FakeApi):
    api.add_network(unmanaged("iot", 30))
    api.add_network(unmanaged("guests", 40))
    assert complete_networks(context(runtime, site="default"), "i") == ["iot"]
    assert complete_sites(context(runtime, profile="home"), "") == ["Default"]


@pytest.mark.usefixtures("home")
def test_devices_complete_by_name(runtime: Runtime, api: FakeApi):
    for wire in DEVICES:
        api.add_device(wire)
    complete_devices = completing(DEVICE_COMMANDS.names)
    assert complete_devices(context(runtime), "") == ["Gateway", "Switch", "Hall"]


def test_without_a_profile_nothing_completes(runtime: Runtime):
    assert complete_networks(context(runtime), "") == []


@pytest.mark.usefixtures("home")
def test_a_slow_console_completes_nothing(
    runtime: Runtime, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("ucli.cli.completion.ANSWER_WITHIN", 0.01)

    async def slow(*args: object, **kwargs: object) -> None:
        await asyncio.sleep(1)

    monkeypatch.setattr("ucli.resources.listing.Listing.list", slow)
    assert complete_networks(context(runtime), "") == []


def test_without_a_given_runtime_the_systems_is_used():
    assert complete_profiles(context(None), "") == []
