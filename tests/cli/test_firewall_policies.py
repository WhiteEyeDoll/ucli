"""``ucli firewall-policies``: what is a firewall policy's own at the command
line; the commands every editable resource shares are tested with networks."""

import json

import pytest

from tests.cli.conftest import Ucli
from tests.support.fake_api import (
    DERIVED_FIREWALL_POLICY,
    FIREWALL_POLICIES,
    FIREWALL_ZONES,
    FakeApi,
)
from tests.support.snapshots import render_result
from tests.support.terminal import ScriptedTerminal

pytestmark = pytest.mark.usefixtures("home")


def test_list_names_each_policys_zones(ucli: Ucli, api: FakeApi, snapshot):
    for wire in FIREWALL_ZONES:
        api.add_firewall_zone(wire)
    api.add_firewall_policy(FIREWALL_POLICIES[0])
    api.add_firewall_policy(DERIVED_FIREWALL_POLICY)
    assert render_result(ucli("firewall-policies", "list")) == snapshot


def test_list_as_json_looks_up_no_zones(ucli: Ucli, api: FakeApi):
    api.add_firewall_policy(FIREWALL_POLICIES[0])
    result = ucli("-o", "json", "firewall-policies", "list")
    assert result.exit_code == 0, result.output
    assert not any(request.url.path.endswith("/zones") for request in api.requests)


def test_create_starts_from_the_only_template_without_asking(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    wire = FIREWALL_POLICIES[0]
    terminal.edits = [lambda _: json.dumps(wire)]
    terminal.confirmations = [True]
    result = ucli("firewall-policies", "create")
    assert result.exit_code == 0, result.output
    assert terminal.asked == ["Apply"]
    assert json.loads(api.requests[-1].content) == wire


def test_edit_of_a_derived_policy_is_refused_before_the_editor(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    policy_id = api.add_firewall_policy(DERIVED_FIREWALL_POLICY)
    result = ucli("firewall-policies", "edit", policy_id)
    assert result.exit_code != 0
    assert "is derived from other settings, and cannot be changed" in result.stderr
    assert terminal.edits == []
    assert all(request.method == "GET" for request in api.requests)


def test_move_after_the_system_defined_policies(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    ids = [api.add_firewall_policy(wire) for wire in FIREWALL_POLICIES[:3]]
    terminal.confirmations = [True]
    result = ucli(
        "firewall-policies", "move", "no telnet out", "--after", "system-defined"
    )
    assert result.exit_code == 0, result.output
    assert f"-no telnet out ({ids[0]})\n" in result.stderr
    assert f" (SYSTEM_DEFINED)\n+no telnet out ({ids[0]})\n" in result.stderr
    [request] = [request for request in api.requests if request.method == "PUT"]
    assert request.url.path.endswith("/firewall/policies/ordering")
    assert json.loads(request.content) == {
        "orderedFirewallPolicyIds": {
            "beforeSystemDefined": ids[1:],
            "afterSystemDefined": ids[:1],
        }
    }
    assert [line.split()[0] for line in result.stdout.splitlines()[1:]] == [
        "10000",
        "10001",
        "40000",
    ]


def test_logging_is_patched_once_confirmed(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    policy_id = api.add_firewall_policy(FIREWALL_POLICIES[0])
    terminal.confirmations = [True]

    result = ucli("firewall-policies", "logging", policy_id, "--no-syslog")

    assert result.exit_code == 0, result.output
    assert "will have syslog logging off." in result.stderr
    patches = [r for r in api.requests if r.method == "PATCH"]
    assert [json.loads(r.content) for r in patches] == [{"loggingEnabled": False}]


def test_logging_needs_something_to_change(ucli: Ucli, api: FakeApi):
    result = ucli("firewall-policies", "logging", "anything")
    assert result.exit_code == 2
    assert "Give --syslog or --no-syslog, or --flows or --no-flows." in result.stderr
    assert api.requests == []


def test_logging_of_a_derived_policy_is_refused_before_asking(
    ucli: Ucli, api: FakeApi, terminal: ScriptedTerminal
):
    policy_id = api.add_firewall_policy(DERIVED_FIREWALL_POLICY)
    result = ucli("firewall-policies", "logging", policy_id, "--syslog")
    assert result.exit_code != 0
    assert "is derived from other settings, and cannot be changed" in result.stderr
    assert terminal.asked == []
    assert all(request.method == "GET" for request in api.requests)
