"""``ucli dns-policies``: what is a DNS policy's own at the command line; the
commands every editable resource shares are tested with networks."""

import json

import pytest
import yaml

from tests.cli.conftest import Ucli
from tests.support.fake_api import DNS_POLICIES, SITE_ID, FakeApi, a_record
from tests.support.snapshots import render_result
from tests.support.terminal import ScriptedTerminal

pytestmark = pytest.mark.usefixtures("home")


@pytest.fixture
def nas(api: FakeApi) -> str:
    """An A record for ``nas.example.com``; its ID."""
    return api.add_dns_policy(a_record("nas.example.com", "192.0.2.10"))


def test_list_shows_what_each_type_answers(ucli: Ucli, api: FakeApi, snapshot):
    for wire in DNS_POLICIES:
        api.add_dns_policy(wire)
    assert render_result(ucli("dns-policies", "list")) == snapshot


def test_get_by_domain_prints_what_create_reads(
    ucli: Ucli, api: FakeApi, nas: str, terminal: ScriptedTerminal
):
    shown = ucli("-o", "yaml", "dns-policies", "get", "nas.example.com")
    assert shown.exit_code == 0, shown.output
    assert yaml.safe_load(shown.stdout)["id"] == nas
    terminal.stdin = shown.stdout
    created = ucli("dns-policies", "create", "-f", "-", "--no-confirm")
    assert created.exit_code == 0, created.output
    assert json.loads(api.requests[-1].content) == a_record(
        "nas.example.com", "192.0.2.10"
    )


def test_a_shared_domain_needs_the_id(ucli: Ucli, api: FakeApi):
    api.add_dns_policy(DNS_POLICIES[0])
    api.add_dns_policy(DNS_POLICIES[1])
    result = ucli("dns-policies", "get", "nas.example.com")
    assert result.exit_code == 2
    assert "More than one DNS policy is named 'nas.example.com'" in result.stderr


def test_create_in_the_editor_from_the_template_of_a_type(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    terminal.answers = ["txt_record"]
    terminal.edits = [
        lambda text: (
            text.replace("domain:  # text", "domain: example.com")
            .replace("enabled:  # true or false", "enabled: true")
            .replace("text:  # text", "text: v=spf1 -all")
        )
    ]
    terminal.confirmations = [True]
    result = ucli("dns-policies", "create")
    assert result.exit_code == 0, result.output
    assert terminal.asked == [
        (
            "Type (A_RECORD, AAAA_RECORD, CNAME_RECORD, MX_RECORD, SRV_RECORD, "
            "TXT_RECORD, FORWARD_DOMAIN)"
        ),
        "Apply",
    ]
    assert terminal.edited[0].startswith("# A TXT record: text about a domain name.\n")
    assert json.loads(api.requests[-1].content) == DNS_POLICIES[5]


def test_edit_field_by_field(ucli: Ucli, api: FakeApi, nas: str):
    result = ucli(
        "dns-policies", "edit", "nas.example.com",
        "--set", "ipv4Address=192.0.2.20", "--no-confirm",
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    assert "-ipv4Address: 192.0.2.10\n+ipv4Address: 192.0.2.20\n" in result.stderr
    assert api.dns_policies[str(SITE_ID)][nas]["ipv4Address"] == "192.0.2.20"


def test_delete_asks_for_the_domain(
    ucli: Ucli, api: FakeApi, nas: str, terminal: ScriptedTerminal, snapshot
):
    terminal.answers = ["nas.example.com"]
    result = ucli("dns-policies", "delete", nas)
    assert render_result(result) == snapshot
    assert terminal.asked == ["Type the DNS policy's domain to delete it"]
    assert api.dns_policies[str(SITE_ID)] == {}
