"""``ucli devices`` and ``ucli pending-devices``: the devices a site has
adopted, and those the console sees pending adoption, read only.

The commands come from ``ucli.cli.resources``; what is a device's own is
here: its columns, its ports and radios, shown as tables of their own,
``statistics``, and ``power-cycle``, which acts on a port.
"""

import asyncio
from collections.abc import Mapping
from typing import Annotated
from uuid import UUID

import typer

from ucli.application import changes
from ucli.application.console import Console
from ucli.application.documents import document
from ucli.cli.editing import confirm, require_confirmation
from ucli.cli.invocation import current
from ucli.cli.output import Table, View, flatten, show, text
from ucli.cli.resources import (
    YES_OPTION,
    ListingKind,
    ReadableKind,
    add_listing,
    add_reading,
)
from ucli.resources.devices import (
    Device,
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


@app.command("power-cycle")
def power_cycle(
    context: typer.Context,
    device: Annotated[str, DEVICES.argument()],
    port: Annotated[
        int, typer.Argument(min=1, help="The port's index, as `get` shows it.")
    ],
    *,
    yes: Annotated[bool, YES_OPTION] = False,
) -> None:
    """Cut a port's PoE power and restore it, restarting what it powers."""
    invocation = current(context)
    require_confirmation(invocation, yes=yes)

    async def cycled() -> Device:
        async with invocation.console() as console:
            devices = await console.devices()
            device_id = await devices.resolve(device)

            def confirmed(shown: Device) -> None:
                confirm(
                    invocation,
                    f"Port {port} of the device '{shown.name}' will lose its PoE "
                    "power for a moment, and what it powers will restart.",
                    yes=yes,
                )

            async def cycle(shown: Device) -> Device:
                await devices.port_action(
                    device_id, port, action=PortPowerCycle(action="POWER_CYCLE")
                )
                return shown

            return await changes.act(devices, device_id, cycle, confirm=confirmed)

    shown = asyncio.run(cycled())
    typer.echo(f"Power-cycled port {port} of the device '{shown.name}'.", err=True)


pending = typer.Typer(
    help="The devices the console sees pending adoption.", no_args_is_help=True
)
add_listing(pending, _PendingDevices())
