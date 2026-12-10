"""A resource as a file holds it: reading one for a write, changing one
field by field, and writing one back."""

import pytest
from pydantic import TypeAdapter

from ucli.application.documents import (
    as_yaml,
    document,
    document_of,
    parsed,
    with_settings,
)
from ucli.errors import InputError
from ucli.resources.networks import KEPT_BY_CONSOLE, NetworkWrite, UnmanagedNetworkWrite

WRITE = TypeAdapter(NetworkWrite)
IOT = UnmanagedNetworkWrite(name="iot", enabled=True, vlan_id=30)


def test_a_document_puts_the_field_that_decides_the_shape_first() -> None:
    assert list(document(IOT)) == ["management", "name", "enabled", "vlanId"]


def test_what_is_written_reads_back_the_same() -> None:
    written = document_of(as_yaml(IOT))

    assert written is not None
    assert parsed(written, WRITE, ignored=KEPT_BY_CONSOLE) == IOT


def test_fields_the_console_keeps_are_ignored() -> None:
    kept = document(IOT) | {"id": "00000000-0000-4000-8000-000000000101"}

    assert parsed(kept, WRITE, ignored=KEPT_BY_CONSOLE) == IOT


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("name: [", "Not valid YAML at line 1"),
        ("- a list", "The file must hold a mapping of fields."),
    ],
)
def test_a_file_that_is_not_a_mapping_is_refused(text: str, message: str) -> None:
    with pytest.raises(InputError, match=message):
        document_of(text)


def test_an_empty_file_holds_nothing() -> None:
    assert document_of("") is None


def test_a_wrong_value_is_refused_with_where_it_is() -> None:
    wrong = document(IOT) | {"vlanId": 5000}

    with pytest.raises(InputError, match="vlanId"):
        parsed(wrong, WRITE, ignored=KEPT_BY_CONSOLE)


def test_settings_set_fields_by_path_and_null_removes_one() -> None:
    changed = with_settings(
        {"name": "iot", "dhcpGuarding": {"x": 1}},
        ["vlanId=31", "dhcpGuarding.trusted=[192.0.2.1]", "name=null"],
    )

    assert changed == {"dhcpGuarding": {"x": 1, "trusted": ["192.0.2.1"]}, "vlanId": 31}


@pytest.mark.parametrize(
    ("setting", "message"),
    [
        ("vlanId", "A change is FIELD=VALUE, not 'vlanId'."),
        ("=1", "A change is FIELD=VALUE, not '=1'."),
        ("name.first=x", "name.first: name is not a mapping."),
        ("name=[", "The value of name: Not valid YAML"),
    ],
)
def test_a_setting_that_cannot_apply_is_refused(setting: str, message: str) -> None:
    with pytest.raises(InputError) as raised:
        with_settings({"name": "iot"}, [setting])

    assert raised.value.message.startswith(message)
