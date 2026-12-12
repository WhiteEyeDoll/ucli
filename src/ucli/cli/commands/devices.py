"""``ucli devices`` and ``ucli pending-devices``: the devices a site has
adopted, and those the console sees pending adoption.

The commands come from ``ucli.cli.resources``; what is a device's own is
here: its columns, its ports and radios, shown as tables of their own,
``statistics``; ``adopt``, ``restart``, and ``remove``, which change a
device; and ``power-cycle``, which acts on a port.
"""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from typing import Annotated
from uuid import UUID

import typer
from pydantic import ValidationError

from ucli.application import changes
from ucli.application.console import Console
from ucli.application.documents import document
from ucli.cli.editing import confirm, confirm_by_typing, require_confirmation
from ucli.cli.invocation import Invocation, current
from ucli.cli.output import Table, View, flatten, show, text
from ucli.cli.resources import (
    NO_CONFIRM_OPTION,
    ListingKind,
    ReadableKind,
    act_on,
    add_listing,
    add_reading,
)
from ucli.errors import InputError
from ucli.resources.devices import (
    Device,
    DeviceAdoption,
    DeviceRestart,
    Devices,
    DeviceStatistics,
    DeviceSummary,
    PendingDevice,
    PendingDevices,
    PortPowerCycle,
)


class _Devices(ReadableKind[DeviceSummary, Device]):
    noun = "device"
    plural = "devices"
    reference = "name"
    filter_example = "features.contains('switching')"
    columns = ("NAME", "MODEL", "STATE", "IP ADDRESS", "MAC ADDRESS", "FIRMWARE", "ID")

    async def opened(self, console: Console) -> Devices:
        return await console.devices()

    def name(self, item: DeviceSummary | Device) -> str:
        return item.name

    def row(self, item: DeviceSummary, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (
            item.name,
            item.model,
            item.state,
            str(item.ip_address),
            item.mac_address,
            text(item.firmware_version),
            str(item.id),
        )

    def views(self, item: Device) -> tuple[View, ...]:
        shown = document(item)
        shown.pop("interfaces", None)
        views: list[View] = [flatten(shown)]
        ports = item.interfaces.ports or ()
        if ports:
            views.append(
                Table(
                    columns=("PORT", "STATE", "CONNECTOR", "SPEED", "MAX SPEED", "POE"),
                    rows=tuple(
                        (
                            str(port.idx),
                            port.state,
                            port.connector,
                            text(port.speed_mbps),
                            str(port.max_speed_mbps),
                            "" if port.poe is None else port.poe.state,
                        )
                        for port in ports
                    ),
                )
            )
        radios = item.interfaces.radios or ()
        if radios:
            views.append(
                Table(
                    columns=("GHZ", "CHANNEL", "WIDTH", "STANDARD", "POWER"),
                    rows=tuple(
                        (
                            str(radio.frequency_ghz),
                            text(radio.channel),
                            str(radio.channel_width_mhz),
                            radio.wlan_standard,
                            radio.tx_power_mode,
                        )
                        for radio in radios
                    ),
                )
            )
        return tuple(views)


class _PendingDevices(ListingKind[PendingDevice]):
    noun = "pending device"
    plural = "devices pending adoption"
    owner = "the console's"
    filter_example = "supported.eq(true)"
    columns = ("MAC ADDRESS", "MODEL", "STATE", "IP ADDRESS", "SUPPORTED", "FIRMWARE")

    async def opened(self, console: Console) -> PendingDevices:
        return console.client.pending_devices

    def row(self, item: PendingDevice, named: Mapping[UUID, str]) -> tuple[str, ...]:
        return (
            item.mac_address,
            item.model,
            item.state,
            str(item.ip_address),
            text(item.supported),
            text(item.firmware_version),
        )


DEVICES = _Devices()

app = typer.Typer(help="The devices a site has adopted.", no_args_is_help=True)
add_reading(app, DEVICES)


@app.command("statistics")
def statistics(
    context: typer.Context, device: Annotated[str, DEVICES.argument()]
) -> None:
    """Show a device's latest statistics, such as its uptime and load."""
    invocation = current(context)

    async def read() -> DeviceStatistics:
        async with invocation.console() as console:
            devices = await console.devices()
            return await devices.statistics(await devices.resolve(device))

    latest = asyncio.run(read())
    shown = document(latest)
    shown.pop("interfaces", None)
    views: list[View] = [flatten(shown)]
    radios = latest.interfaces.radios or ()
    if radios:
        views.append(
            Table(
                columns=("GHZ", "TX RETRIES %"),
                rows=tuple(
                    (str(radio.frequency_ghz), text(radio.tx_retries_pct))
                    for radio in radios
                ),
            )
        )
    show(invocation.output, document(latest), *views)


@app.command("adopt")
def adopt(
    context: typer.Context,
    mac_address: Annotated[
        str,
        typer.Argument(
            metavar="MAC-ADDRESS",
            help="The MAC address of a device pending adoption, as "
            "`pending-devices list` shows it.",
        ),
    ],
    *,
    ignore_device_limit: Annotated[
        bool,
        typer.Option(help="Adopt it even if the site has as many devices as it may."),
    ] = False,
    no_confirm: Annotated[bool, NO_CONFIRM_OPTION] = False,
) -> None:
    """Adopt a device pending adoption into the site."""
    try:
        adoption = DeviceAdoption(
            mac_address=mac_address, ignore_device_limit=ignore_device_limit
        )
    except ValidationError:
        raise InputError(
            "A MAC address is six pairs of hexadecimal digits apart by colons, "
            "such as 00:00:5e:00:53:21."
        ) from None
    invocation = current(context)
    require_confirmation(invocation, no_confirm=no_confirm)

    def confirmed(shown: PendingDevice) -> None:
        confirm(
            invocation,
            f"The {shown.model} at {shown.ip_address}, "
            f"{shown.mac_address}, will be adopted into the site.",
            no_confirm=no_confirm,
        )

    async def adopted() -> Device:
        async with invocation.console() as console:
            devices = await console.devices()
            site_id = await console.site_id()
            return await changes.act(
                lambda: console.client.pending_devices.find(
                    adoption.mac_address, site_id=site_id
                ),
                lambda _: devices.adopt(adoption),
                confirm=confirmed,
            )

    device = asyncio.run(adopted())
    typer.echo(
        f"Adopting the device '{device.name}', {device.id}; it is {device.state}.",
        err=True,
    )


@app.command("restart")
def restart(
    context: typer.Context,
    device: Annotated[str, DEVICES.argument()],
    *,
    no_confirm: Annotated[bool, NO_CONFIRM_OPTION] = False,
) -> None:
    """Restart a device; it is offline until it is back."""

    def confirmed(invocation: Invocation, shown: Device) -> None:
        confirm(
            invocation,
            f"The device '{shown.name}' will restart, and be offline until it is back.",
            no_confirm=no_confirm,
        )

    shown = _change(
        context,
        device,
        lambda devices, shown: devices.act(
            shown.id, action=DeviceRestart(action="RESTART")
        ),
        confirmed=confirmed,
        no_confirm=no_confirm,
    )
    typer.echo(f"Restarting the device '{shown.name}'.", err=True)


@app.command("remove")
def remove(
    context: typer.Context,
    device: Annotated[str, DEVICES.argument()],
    *,
    no_confirm: Annotated[bool, NO_CONFIRM_OPTION] = False,
) -> None:
    """Remove a device from the site; one that is online is reset to factory
    defaults."""

    def confirmed(invocation: Invocation, shown: Device) -> None:
        confirm_by_typing(
            invocation,
            f"The device '{shown.name}' ({shown.model}, {shown.id}) will be removed "
            "from the site and, if it is online, reset to factory defaults.",
            asked="Type the device's name to remove it",
            expected=shown.name,
            no_confirm=no_confirm,
        )

    shown = _change(
        context,
        device,
        lambda devices, shown: devices.remove(shown.id),
        confirmed=confirmed,
        no_confirm=no_confirm,
    )
    typer.echo(f"Removed the device '{shown.name}'.", err=True)


@app.command("power-cycle")
def power_cycle(
    context: typer.Context,
    device: Annotated[str, DEVICES.argument()],
    port: Annotated[
        int, typer.Argument(min=1, help="The port's index, as `get` shows it.")
    ],
    *,
    no_confirm: Annotated[bool, NO_CONFIRM_OPTION] = False,
) -> None:
    """Cut a port's PoE power and restore it, restarting what it powers."""

    def confirmed(invocation: Invocation, shown: Device) -> None:
        confirm(
            invocation,
            f"Port {port} of the device '{shown.name}' will lose its PoE power for "
            "a moment, and what it powers will restart.",
            no_confirm=no_confirm,
        )

    shown = _change(
        context,
        device,
        lambda devices, shown: devices.port_action(
            shown.id, port, action=PortPowerCycle(action="POWER_CYCLE")
        ),
        confirmed=confirmed,
        no_confirm=no_confirm,
    )
    typer.echo(f"Power-cycled port {port} of the device '{shown.name}'.", err=True)


def _change(
    context: typer.Context,
    reference: str,
    change: Callable[[Devices, Device], Awaitable[None]],
    *,
    confirmed: Callable[[Invocation, Device], None],
    no_confirm: bool,
) -> Device:
    """Make ``change`` to the device ``reference`` names, once ``confirmed``
    lets it through after showing the device; the device as it was."""
    invocation = current(context)
    require_confirmation(invocation, no_confirm=no_confirm)

    async def changed(devices: Devices, shown: Device) -> Device:
        await change(devices, shown)
        return shown

    return act_on(
        invocation,
        reference,
        changed,
        opened=DEVICES.opened,
        confirmed=lambda shown: confirmed(invocation, shown),
    )


pending = typer.Typer(
    help="The devices the console sees pending adoption.", no_args_is_help=True
)
add_listing(pending, _PendingDevices())
