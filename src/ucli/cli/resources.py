"""The commands every resource has, the same for each: ``list``; ``get``,
where the API reads one item in full; ``create``, ``edit``, and ``delete``,
where a user can change it; and ``move``, where its items apply in an order.

A resource says what is its own, as a ``ListingKind``, a ``ReadableKind``,
an ``EditableKind``, or an ``OrderedKind``, and ``add_listing``,
``add_reading``, ``add_editing``, and ``add_moving`` give its command group
the commands.
Each follows *parse options, resolve what they refer to, act, render*. A
change is confirmed before it is sent, and refused before anything is sent
when nobody is there to confirm it and ``--no-confirm`` was not given.
``act_on`` gives a command of a resource's own that acts on one item, such
as restarting a device, the same steps.
"""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from typing import Annotated, Any
from uuid import UUID

import typer
from pydantic import TypeAdapter

from ucli.application import changes
from ucli.application.changes import Reorderable
from ucli.application.console import Console
from ucli.application.documents import (
    as_yaml,
    document,
    document_of,
    parsed,
    with_settings,
)
from ucli.cli.completion import completing
from ucli.cli.editing import (
    confirm,
    confirm_by_typing,
    difference,
    edited,
    read_file,
    require_confirmation,
)
from ucli.cli.invocation import Invocation, current
from ucli.cli.output import Table, View, flatten, show
from ucli.cli.templates import template
from ucli.errors import InputError
from ucli.filters import parse
from ucli.models import Entry, Item, Payload, Record, WriteModel
from ucli.resources.editable import Editable, EditableDetails
from ucli.resources.listing import Detailed, Listing
from ucli.resources.ordering import Placement, Side

NO_CONFIRM_OPTION = typer.Option(
    "--no-confirm", help="Make the change without asking; what it does is still shown."
)
"""The option of every command that changes something."""


class ListingKind[S: Entry](ABC):
    """What ``list`` needs to know of a resource whose list holds ``S``."""

    noun: str
    """What one is called, such as ``network``."""
    article: str = "a"
    """The noun's indefinite article, such as ``an`` for ``ACL rule``."""
    plural: str
    owner: str = "a site's"
    """Whose they are, such as ``the console's`` for countries."""
    filter_example: str | None
    """A filter for the help, such as ``name.like('iot*')``; None for a list
    that cannot be filtered."""
    columns: tuple[str, ...]
    """The list's column headings."""

    @abstractmethod
    async def opened(self, console: Console) -> Listing[S]:
        """The resource of ``console``, or of its site."""

    @abstractmethod
    def row(self, item: S, named: Mapping[UUID, str]) -> tuple[str, ...]:
        """``item``'s cells under ``columns``, with ``named`` what ``lookup``
        found."""

    async def lookup(self, console: Console) -> Mapping[UUID, str]:
        """The names of what a list's rows refer to by ID, such as a
        policy's zones, by their IDs; empty for none."""
        return {}


class ReadableKind[S: Item, D: Payload](ListingKind[S]):
    """What ``get`` needs to know too, of a resource whose details are
    ``D``."""

    @property
    @abstractmethod
    def reference(self) -> str | None:
        """What names one, besides its ID, such as ``name``; None for one
        only its ID names, such as a LAG."""

    @abstractmethod
    async def opened(self, console: Console) -> Detailed[S, D]:
        """The resource of ``console``'s site."""

    @abstractmethod
    def name(self, item: S | D) -> str:
        """What names ``item``, as ``reference`` says."""

    def views(self, item: D) -> tuple[View, ...]:
        """``item`` in full, as a table shows it."""
        return (flatten(document(item)),)

    async def names(self, console: Console) -> list[str]:
        """What names each one of ``console``'s site, for completion."""
        return [self.name(item) for item in await (await self.opened(console)).list()]

    def argument(self) -> typer.models.ArgumentInfo:
        """The argument that names one, or gives its ID."""
        named = "ID" if self.reference is None else f"{self.reference} or ID"
        return typer.Argument(
            metavar=self.noun.lower().replace(" ", "-"),
            help=f"The {self.noun}'s {named}.",
            autocompletion=completing(self.names),
        )


class EditableKind[S: Item, D: EditableDetails, W: WriteModel](ReadableKind[S, D]):
    """What ``create``, ``edit``, and ``delete`` need to know too, of a
    resource whose creates and updates send ``W``."""

    @property
    @abstractmethod
    def reference(self) -> str:
        """What names one, besides its ID, which a delete asks for."""

    write: TypeAdapter[W]
    kept: Collection[str]
    """The wire names of what the console keeps itself, which a file read
    for a write ignores."""
    shape: str
    """What decides a new one's fields, such as ``management type``."""
    templates: Mapping[str, type[W]]
    """The write model of each shape, by its value."""

    @abstractmethod
    async def opened(self, console: Console) -> Editable[S, D, W]:
        """The resource of ``console``'s site."""

    @abstractmethod
    def identified(self, item: D) -> str:
        """``item``'s name, and what tells it from others of that name."""

    async def warning(self, console: Console, resource_id: UUID) -> str | None:
        """What to show, besides the item, before ``resource_id`` is
        deleted; None for nothing."""
        return None

    def read(self, given: Mapping[str, object]) -> W:
        """``given``, a file's fields, as what to write."""
        return parsed(given, self.write, ignored=self.kept)


class OrderedKind[S: Item, D: EditableDetails, W: WriteModel, O, T](
    EditableKind[S, D, W]
):
    """What ``move`` needs to know too, of a resource whose items apply in
    an order, ``O``, of places ``T``, such as their IDs."""

    @abstractmethod
    async def order_of(self, console: Console, moving: UUID) -> Reorderable[O]:
        """The order the item ``moving`` has a place in."""

    @abstractmethod
    async def sharing(self, console: Console, moving: UUID) -> Sequence[S]:
        """The items of the order ``moving`` has a place in."""

    @abstractmethod
    async def place(self, console: Console, reference: str) -> T:
        """The place ``reference``, given to ``--before`` or ``--after``,
        names."""

    @abstractmethod
    def moved(self, order: O, moving: UUID, placement: Placement[T]) -> O:
        """``order`` with ``moving`` where ``placement`` says."""

    @abstractmethod
    def places(self, order: O) -> Sequence[T]:
        """``order``'s places, the first first."""

    def place_help(self, side: Side) -> str:
        """What ``--before`` or ``--after`` takes."""
        return f"Move it just {side} this {self.noun}, by {self.reference} or ID."


def add_listing[S: Entry](app: typer.Typer, kind: ListingKind[S]) -> None:
    """Give ``app`` the command ``list`` of ``kind``."""

    @app.command("list", help=f"List {kind.owner} {kind.plural}.")
    def list_(
        context: typer.Context,
        *,
        filter_text: Annotated[
            str | None,
            typer.Option(
                "--filter",
                metavar="EXPR",
                help=_filter_help(kind),
            ),
        ] = None,
        limit: Annotated[
            int | None, typer.Option(min=1, help=f"At most this many {kind.plural}.")
        ] = None,
    ) -> None:
        _list(current(context), kind, filter_text=filter_text, limit=limit)


def _filter_help[S: Entry](kind: ListingKind[S]) -> str:
    if kind.filter_example is None:
        return f"None: {kind.plural} cannot be filtered."
    example = kind.filter_example
    return f'Only the {kind.plural} this filter matches, such as "{example}".'


def add_reading[S: Item, D: Payload](
    app: typer.Typer, kind: ReadableKind[S, D]
) -> None:
    """Give ``app`` the commands ``list`` and ``get`` of ``kind``."""
    add_listing(app, kind)

    @app.command("get", help=f"Show {kind.article} {kind.noun} in full.")
    def get(context: typer.Context, reference: Annotated[str, kind.argument()]) -> None:
        invocation = current(context)

        async def got() -> D:
            async with invocation.console() as console:
                resource = await kind.opened(console)
                return await resource.get(await resource.resolve(reference))

        show_details(invocation, kind, asyncio.run(got()))


def add_editing[S: Item, D: EditableDetails, W: WriteModel](
    app: typer.Typer, kind: EditableKind[S, D, W]
) -> None:
    """Give ``app`` the commands ``create``, ``edit``, and ``delete`` of
    ``kind``."""
    file_option = typer.Option(
        "--file",
        "-f",
        metavar="FILE",
        help=f"Read the {kind.noun} from FILE, in YAML or JSON; - for standard input.",
    )

    @app.command(
        "create",
        help=f"Create {kind.article} {kind.noun} from a file, or in the editor from a "
        "template.",
    )
    def create(
        context: typer.Context,
        *,
        file: Annotated[str | None, file_option] = None,
        no_confirm: Annotated[bool, NO_CONFIRM_OPTION] = False,
    ) -> None:
        _create(current(context), kind, file=file, no_confirm=no_confirm)

    @app.command(
        "edit",
        help=f"Change {kind.article} {kind.noun} in the editor, from a file, or field "
        "by field.",
    )
    def edit(
        context: typer.Context,
        reference: Annotated[str, kind.argument()],
        *,
        file: Annotated[str | None, file_option] = None,
        settings: Annotated[
            list[str] | None,
            typer.Option(
                "--set",
                metavar="FIELD=VALUE",
                help="Set one field, such as enabled=false; repeat for more.",
            ),
        ] = None,
        no_confirm: Annotated[bool, NO_CONFIRM_OPTION] = False,
    ) -> None:
        _edit(
            current(context),
            kind,
            reference,
            file=file,
            settings=settings or (),
            no_confirm=no_confirm,
        )

    @app.command(
        "delete",
        help=f"Delete {kind.article} {kind.noun}, once its {kind.reference} is "
        "typed to confirm it.",
    )
    def delete(
        context: typer.Context,
        reference: Annotated[str, kind.argument()],
        *,
        no_confirm: Annotated[bool, NO_CONFIRM_OPTION] = False,
    ) -> None:
        _delete(current(context), kind, reference, no_confirm=no_confirm)


def add_moving[S: Item, D: EditableDetails, W: WriteModel, O, T](
    app: typer.Typer, kind: OrderedKind[S, D, W, O, T]
) -> None:
    """Give ``app`` the command ``move`` of ``kind``."""

    def other_option(side: Side) -> typer.models.OptionInfo:
        return typer.Option(
            f"--{side}",
            metavar=kind.noun.lower().replace(" ", "-"),
            help=kind.place_help(side),
            autocompletion=completing(kind.names),
        )

    @app.command(
        "move",
        help=f"Move {kind.article} {kind.noun} just before or after another, which "
        f"changes the order the {kind.plural} apply in.",
    )
    def move(
        context: typer.Context,
        reference: Annotated[str, kind.argument()],
        *,
        before: Annotated[str | None, other_option("before")] = None,
        after: Annotated[str | None, other_option("after")] = None,
        no_confirm: Annotated[bool, NO_CONFIRM_OPTION] = False,
    ) -> None:
        match before, after:
            case str(other), None:
                placement = Placement(side="before", other=other)
            case None, str(other):
                placement = Placement(side="after", other=other)
            case _:
                raise InputError("Give either --before or --after.")
        _move(
            current(context),
            kind,
            reference,
            placement=placement,
            no_confirm=no_confirm,
        )


def show_details[S: Item, D: Payload](
    invocation: Invocation, kind: ReadableKind[S, D], item: D
) -> None:
    """Print ``item``, one of ``kind`` in full."""
    show(invocation.output, document(item), *kind.views(item))


class Listed[S: Entry](Record):
    """A list of a resource's items, and the table that shows them."""

    items: tuple[S, ...]
    table: Table


async def listed[S: Entry](
    invocation: Invocation,
    kind: ListingKind[S],
    items: Sequence[S],
    *,
    console: Console,
) -> Listed[S]:
    """``items``, a list of ``kind`` from ``console``, ready to show: a table
    looks up the names its rows show there, and other output nothing."""
    named = await kind.lookup(console) if invocation.output == "table" else {}
    rows = tuple(kind.row(item, named) for item in items)
    return Listed(items=tuple(items), table=Table(columns=kind.columns, rows=rows))


def show_list[S: Entry](invocation: Invocation, shown: Listed[S]) -> None:
    """Print ``shown``."""
    show(invocation.output, [document(item) for item in shown.items], shown.table)


def act_on[R: Detailed[Any, Any], D, T](
    invocation: Invocation,
    reference: str,
    action: Callable[[R, D], Awaitable[T]],
    *,
    opened: Callable[[Console], Awaitable[R]],
    confirmed: Callable[[D], None],
) -> T:
    """Have ``action`` act on the item ``reference`` names, of what
    ``opened`` opens, once ``confirmed`` lets it through after showing the
    item as it is now; what ``action`` gives.

    The caller has called ``require_confirmation`` first, before anything is
    sent.
    """

    async def acted() -> T:
        async with invocation.console() as console:
            resource = await opened(console)
            item_id = await resource.resolve(reference)
            return await changes.act(
                lambda: resource.get(item_id),
                lambda item: action(resource, item),
                confirm=confirmed,
            )

    return asyncio.run(acted())


def _list[S: Entry](
    invocation: Invocation,
    kind: ListingKind[S],
    *,
    filter_text: str | None,
    limit: int | None,
) -> None:
    where = None if filter_text is None else parse(filter_text)

    async def got() -> Listed[S]:
        async with invocation.console() as console:
            items = await (await kind.opened(console)).list(where=where, limit=limit)
            return await listed(invocation, kind, items, console=console)

    show_list(invocation, asyncio.run(got()))


def _create[S: Item, D: EditableDetails, W: WriteModel](
    invocation: Invocation,
    kind: EditableKind[S, D, W],
    *,
    file: str | None,
    no_confirm: bool,
) -> None:
    require_confirmation(invocation, no_confirm=no_confirm)
    if file is None:
        invocation.require_terminal(f"give the {kind.noun} with -f FILE.")
        write = _drafted(invocation, kind)
    else:
        write = kind.read(_document(read_file(invocation, file)))

    def confirmed(shown: W) -> None:
        confirm(invocation, as_yaml(shown), no_confirm=no_confirm)

    async def created() -> D:
        async with invocation.console() as console:
            return await changes.create(
                await kind.opened(console), write, confirm=confirmed
            )

    show_details(invocation, kind, asyncio.run(created()))


def _edit[S: Item, D: EditableDetails, W: WriteModel](  # noqa: PLR0913 - the options of edit
    invocation: Invocation,
    kind: EditableKind[S, D, W],
    reference: str,
    *,
    file: str | None,
    settings: Sequence[str],
    no_confirm: bool,
) -> None:
    if file is not None and settings:
        raise InputError("Give either -f or --set, not both.")
    require_confirmation(invocation, no_confirm=no_confirm)
    if file is None and not settings:
        invocation.require_terminal("give the change with -f FILE or --set.")
    given = None if file is None else _document(read_file(invocation, file))

    def made(now: W) -> W:
        if given is not None:
            return kind.read(given)
        if settings:
            return kind.read(with_settings(now.to_wire(), settings))
        return edited(invocation, as_yaml(now), kind.read)

    def confirmed(now: W, after: W) -> None:
        confirm(
            invocation, difference(as_yaml(now), as_yaml(after)), no_confirm=no_confirm
        )

    async def changed() -> D | None:
        async with invocation.console() as console:
            resource = await kind.opened(console)
            return await changes.change(
                resource,
                await resource.resolve(reference),
                changed=made,
                confirm=confirmed,
            )

    result = asyncio.run(changed())
    if result is None:
        typer.echo(f"The {kind.noun} already is as given; nothing was sent.", err=True)
        return
    show_details(invocation, kind, result)


def _delete[S: Item, D: EditableDetails, W: WriteModel](
    invocation: Invocation,
    kind: EditableKind[S, D, W],
    reference: str,
    *,
    no_confirm: bool,
) -> None:
    require_confirmation(invocation, no_confirm=no_confirm)

    async def deleted() -> D:
        async with invocation.console() as console:
            resource = await kind.opened(console)
            resource_id = await resource.resolve(reference)
            warning = await kind.warning(console, resource_id)

            def confirmed(shown: D) -> None:
                _confirm_deletion(
                    invocation, kind, item=shown, warning=warning, no_confirm=no_confirm
                )

            async def delete(item: D) -> D:
                await resource.delete(resource_id)
                return item

            return await changes.act(
                lambda: resource.get(resource_id), delete, confirm=confirmed
            )

    gone = asyncio.run(deleted())
    typer.echo(f"Deleted the {kind.noun} '{kind.name(gone)}'.", err=True)


def _move[S: Item, D: EditableDetails, W: WriteModel, O, T](
    invocation: Invocation,
    kind: OrderedKind[S, D, W, O, T],
    reference: str,
    *,
    placement: Placement[str],
    no_confirm: bool,
) -> None:
    require_confirmation(invocation, no_confirm=no_confirm)

    async def moved() -> Listed[S] | None:
        async with invocation.console() as console:
            resource = await kind.opened(console)
            moving = await resource.resolve(reference)
            where = Placement(
                side=placement.side, other=await kind.place(console, placement.other)
            )
            named = {
                item.id: kind.name(item) for item in await kind.sharing(console, moving)
            }

            def shown(order: O) -> str:
                return _lines(kind.places(order), named)

            def confirmed(now: O, then: O) -> None:
                confirm(
                    invocation,
                    difference(shown(now), shown(then)),
                    no_confirm=no_confirm,
                )

            changed = await changes.reorder(
                await kind.order_of(console, moving),
                changed=lambda order: kind.moved(order, moving, where),
                confirm=confirmed,
            )
            if changed is None:
                return None
            now = await kind.sharing(console, moving)
            return await listed(invocation, kind, now, console=console)

    result = asyncio.run(moved())
    if result is None:
        typer.echo(f"The {kind.noun} already is there; nothing was sent.", err=True)
        return
    show_list(invocation, result)


def _lines(places: Sequence[object], named: Mapping[UUID, str]) -> str:
    """``places`` as lines, the first first: each item's name and ID, and
    what is no item, such as the system-defined policies, as it is."""
    return "".join(
        f"{named[place]} ({place})\n"
        if isinstance(place, UUID) and place in named
        else f"({place})\n"
        for place in places
    )


def _confirm_deletion[S: Item, D: EditableDetails, W: WriteModel](
    invocation: Invocation,
    kind: EditableKind[S, D, W],
    *,
    item: D,
    warning: str | None,
    no_confirm: bool,
) -> None:
    """Show what will be deleted, and go on only when the user types its
    name, or ``--no-confirm`` says not to ask."""
    shown = f"The {kind.noun} {kind.identified(item)} will be deleted."
    confirm_by_typing(
        invocation,
        shown if warning is None else f"{shown}\n{warning}",
        asked=f"Type the {kind.noun}'s {kind.reference} to delete it",
        expected=kind.name(item),
        no_confirm=no_confirm,
    )


def _document(text: str) -> dict[str, object]:
    found = document_of(text)
    if found is None:
        raise InputError("The file is empty.")
    return found


def _drafted[S: Item, D: EditableDetails, W: WriteModel](
    invocation: Invocation, kind: EditableKind[S, D, W]
) -> W:
    """What the user writes in the editor, from the template of the shape
    they choose, or of the only one."""
    if len(kind.templates) == 1:
        [only] = kind.templates.values()
        return edited(invocation, template(only), kind.read)
    choices = ", ".join(kind.templates)
    answer = invocation.runtime.terminal.prompt(
        f"{kind.shape.capitalize()} ({choices})"
    ).upper()
    chosen = kind.templates.get(answer)
    if chosen is None:
        raise InputError(f"The {kind.shape} is one of {choices}.")
    return edited(invocation, template(chosen), kind.read)
