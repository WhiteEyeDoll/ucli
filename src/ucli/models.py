"""The shared model bases and the value types more than one resource uses.

Every model ucli defines subclasses one of the bases here, which set its
configuration; no other module writes a ``ConfigDict``
(docs/conventions.md#pydantic). Models are validated in strict mode: from
JSON, an address or a UUID arrives as a string, but a number written as a
string is refused rather than coerced.
"""

from abc import abstractmethod
from collections.abc import Hashable, Iterator, Mapping
from types import MappingProxyType
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    SerializerFunctionWrapHandler,
    ValidationError,
    WrapSerializer,
)
from pydantic.alias_generators import to_camel

# Every model under the API's wire names has one configuration, so settings
# combine with either role. A field's docstring is its description, which a
# create's template shows.
_WIRE = ConfigDict(
    use_attribute_docstrings=True,
    alias_generator=to_camel,
    validate_by_alias=True,
    validate_by_name=True,
    serialize_by_alias=True,
    frozen=True,
    extra="forbid",
    strict=True,
    hide_input_in_errors=True,
)


class Record(BaseModel):
    """ucli's own records: every field declared, nothing coerced."""

    model_config = ConfigDict(
        frozen=True, extra="forbid", strict=True, hide_input_in_errors=True
    )


class Payload(BaseModel):
    """What the API returns, under its wire names.

    The transport parses every response keeping fields no model declares
    aside rather than refusing them, at every depth, so a resource a newer
    Network application added fields to can still be read;
    ``unknown_fields`` names them, and an update refuses a resource that has
    any (docs/design/client.md#models). Built in Python, a payload refuses
    an unknown field like any other model.
    """

    model_config = _WIRE

    def unknown_fields(self) -> tuple[str, ...]:
        """The wire paths of every field the console sent that no model
        declares, in this model and the models it holds."""
        return tuple(_unknown(self, ""))


class Settings(BaseModel):
    """What of a resource a user sets, under the API's wire names, with
    neither role of its own: the fields a resource's details and its write
    model share, and a part of a resource both read and written, such as a
    network's IPv4 configuration.

    A resource's details combine its settings with ``Payload``, its write
    model with ``WriteModel``; no model is both. A setting takes any value
    the console may hold; a write model narrows one a write cannot send. An
    optional setting defaults to absent, which a write leaves out, so the
    console applies its own default instead of one ucli would invent.
    """

    model_config = _WIRE


class WriteModel(Settings):
    """What a create or an update sends: a resource's settings, and nothing
    the console keeps itself.

    Every field is the caller's: an unknown one is refused.
    """

    def to_wire(self) -> dict[str, object]:
        """The request body: wire names, JSON values, absent fields left out."""
        return self.model_dump(mode="json", exclude_none=True)


def _unknown(value: object, path: str) -> Iterator[str]:
    if isinstance(value, BaseModel):
        for name in value.model_extra or {}:
            yield f"{path}{name}"
        for name, field in type(value).model_fields.items():
            wire = field.alias or name
            yield from _unknown(getattr(value, name), f"{path}{wire}.")
    elif isinstance(value, tuple | frozenset):
        ordered = value if isinstance(value, tuple) else _in_order(value)
        for index, item in enumerate(ordered):
            yield from _unknown(item, f"{path.removesuffix('.')}[{index}].")


def _in_order[T](values: frozenset[T]) -> list[T]:
    """``values`` in an order that stays the same: by their text, which
    models, unlike strings, have an order of."""
    return sorted(values, key=str)


type SetOf[T] = Annotated[frozenset[T], PlainSerializer(_in_order)]
"""Values the API holds as a set: it may give them back in another order, so
they compare as a set, and are written in order, so output stays the same."""

type VlanId = Annotated[int, Field(ge=1, le=4009)]
"""A VLAN ID a network can be given: the API refuses one above 4009."""

type AnyVlanId = Annotated[int, Field(ge=1, le=4094)]
"""Any VLAN ID 802.1Q allows, as a network read from the console may have:
the console gives one it makes itself an ID above 4009
(spec/known-differences.toml, inter-vlan-routing-network)."""

type ResourceId = UUID
"""The ID the API gives a resource."""


class Metadata(Payload):
    """Where an item of a resource came from."""

    origin: Literal["USER_DEFINED", "SYSTEM_DEFINED", "ORCHESTRATED", "DERIVED"]
    # Sent, though the specification has no such field:
    # spec/known-differences.toml, metadata-configurable.
    configurable: bool | None = None


class Entry(Payload):
    """One entry of a list, which ``key`` tells apart from the others, such
    as a country by its code."""

    @abstractmethod
    def key(self) -> Hashable:
        """What no other entry of the list has."""


class Item(Entry):
    """One item of a resource, as a list or a get returns it, which its ID
    tells apart."""

    id: ResourceId

    def key(self) -> ResourceId:
        return self.id


def problems(
    error: ValidationError, *, whole: str, explained: bool, most: int
) -> tuple[str, ...]:
    """Where ``error`` failed, as paths such as ``ipv4Configuration.vlanId``
    or ``data[3].id``, ``whole`` for the value itself: each with pydantic's
    message when ``explained``, else with its type alone, since a message
    may quote part of the value. At most ``most``, then a count of the rest.
    """
    found = error.errors(include_url=False, include_input=False)
    shown = [
        f"{_location(problem['loc']) or whole}: {problem['msg']}"
        if explained
        else f"{_location(problem['loc']) or whole} ({problem['type']})"
        for problem in found[:most]
    ]
    if len(found) > most:
        shown.append(f"and {len(found) - most} more")
    return tuple(shown)


def _location(location: tuple[int | str, ...]) -> str:
    path = ""
    for part in location:
        path += f"[{part}]" if isinstance(part, int) else f".{part}"
    return path.removeprefix(".")


def _read_only[K, V](value: Mapping[K, V]) -> Mapping[K, V]:
    return MappingProxyType(dict(value))


def _as_dict(value: Mapping[object, object], handler: SerializerFunctionWrapHandler):
    return handler(dict(value))


type ReadOnlyMap[K, V] = Annotated[
    Mapping[K, V], AfterValidator(_read_only), WrapSerializer(_as_dict)
]
"""A mapping a frozen model can hold: copied when validated, read-only
afterwards, and serialized as a plain object."""


def empty_map[K, V]() -> Mapping[K, V]:
    """The default of a ``ReadOnlyMap`` field, as
    ``Field(default_factory=empty_map)``: a plain default would be copied for
    each model, which a read-only mapping refuses."""
    return MappingProxyType({})
