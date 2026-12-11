"""The shared model bases: wire names, strictness, and unknown fields."""

import pytest
from pydantic import TypeAdapter, ValidationError

from ucli.models import Payload, Record, SetOf, Settings, VlanId, WriteModel


class Part(Settings):
    vlan_id: VlanId
    comment: str | None = None


class PartWrite(Part, WriteModel):
    pass


class Resource(Payload):
    display_name: str
    parts: tuple[Part, ...]
    main: Part | None = None
    kinds: SetOf[Part] = frozenset()


RESOURCE = TypeAdapter(Resource)


def test_unknown_fields_are_kept_aside_at_every_depth() -> None:
    # As the transport parses a response.
    resource = RESOURCE.validate_json(
        b'{"displayName": "x", "newSetting": 1,'
        b' "parts": [{"vlanId": 2}, {"vlanId": 3, "newPart": true}],'
        b' "main": {"vlanId": 4, "newMain": null},'
        b' "kinds": [{"vlanId": 6}, {"vlanId": 5, "newKind": 0}]}',
        extra="allow",
    )

    assert resource.unknown_fields() == (
        "newSetting",
        "parts[1].newPart",
        "main.newMain",
        "kinds[0].newKind",
    )


def test_a_set_compares_in_any_order_and_is_written_in_order() -> None:
    one = RESOURCE.validate_json(
        b'{"displayName": "x", "parts": [], "kinds": [{"vlanId": 3}, {"vlanId": 2}]}'
    )
    other = RESOURCE.validate_json(
        b'{"displayName": "x", "parts": [], "kinds": [{"vlanId": 2}, {"vlanId": 3}]}'
    )

    assert one == other
    assert one.model_dump(mode="json", by_alias=True)["kinds"] == [
        {"vlanId": 2, "comment": None},
        {"vlanId": 3, "comment": None},
    ]


def test_a_payload_built_in_python_refuses_an_unknown_field() -> None:
    with pytest.raises(ValidationError):
        Resource.model_validate({"display_name": "x", "parts": (), "colour": "red"})


def test_the_wire_form_uses_the_apis_names_and_leaves_out_absent_fields() -> None:
    assert PartWrite(vlan_id=10).to_wire() == {"vlanId": 10}
    assert PartWrite(vlan_id=10, comment="lab").to_wire() == {
        "vlanId": 10,
        "comment": "lab",
    }


@pytest.mark.parametrize(
    "document",
    [b'{"vlanId": "10"}', b'{"vlanId": 10.0}', b'{"vlanId": 4010}', b'{"vlanId": 0}'],
)
def test_a_value_of_the_wrong_type_or_range_is_refused(document: bytes) -> None:
    with pytest.raises(ValidationError) as raised:
        Part.model_validate_json(document)

    # The bases hide what was sent from the error.
    assert "input_value" not in str(raised.value)


def test_models_are_immutable() -> None:
    class Settings(Record):
        name: str

    settings = Settings(name="x")

    with pytest.raises(ValidationError):
        settings.name = "y"  # ty: ignore[invalid-assignment]
