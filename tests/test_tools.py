from __future__ import annotations

from pathlib import Path

from agent.tools import TOOL_SPECS, call_tool


EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def test_at_least_three_tools_each_with_names_descriptions_and_schemas():
    assert len(TOOL_SPECS) >= 3
    for name, spec in TOOL_SPECS.items():
        assert name
        assert len(spec["description"]) > 20
        assert spec["parameters"]["type"] == "object"
        assert "required" in spec["parameters"]
        assert spec["returns"]


def test_parse_message_tool(live_server):
    from agent.parsers import parse_message

    raw = (EXAMPLES / "01-hl7-ready-to-submit.hl7").read_text()
    out = call_tool("parse_message", {"raw_message": raw})
    assert out["ok"] is True
    assert out["data"]["member_id"] == "MEM558273"
    assert out["data"]["service_codes"] == ["73721"]

    bad = call_tool("parse_message", {"raw_message": "not a message"})
    assert bad["ok"] is False
    assert "MSH" in bad["hint"]


def test_check_eligibility_active_and_inactive(live_server):
    active = call_tool("check_eligibility", {"member_id": "MEM558273", "service_date": "2027-01-15"})
    assert active["ok"] is True
    assert active["data"]["coverage_status"] == "ACTIVE"
    assert active["data"]["plan_name"] == "Apex Choice PPO"

    inactive = call_tool("check_eligibility", {"member_id": "MEM660501", "service_date": "2027-01-15"})
    assert inactive["ok"] is True
    assert inactive["data"]["coverage_status"] == "INACTIVE"
    assert "ended" in inactive["data"]["reason"]


def test_unknown_member_returns_helpful_error(live_server):
    out = call_tool("check_eligibility", {"member_id": "MEM000000", "service_date": "2027-01-15"})
    assert out["ok"] is False
    assert "member_id" in out["hint"]
    assert "IN1-49" in out["hint"]


def test_policy_tool_and_unknown_code_error(live_server):
    out = call_tool("get_prior_auth_policy", {"payer_id": "PAY7710", "service_code": "73721"})
    assert out["ok"] is True
    assert out["data"]["prior_auth_required"] is True
    assert out["data"]["required_documents"]

    bad = call_tool("get_prior_auth_policy", {"payer_id": "PAY7710", "service_code": "00000"})
    assert bad["ok"] is False
    assert "service_code" in bad["hint"]
    assert "NEEDS_REVIEW" in bad["hint"]


def test_provider_network_tool(live_server):
    inn = call_tool("check_provider_network", {"provider_npi": "1234567893", "payer_id": "PAY7710"})
    assert inn["ok"] is True and inn["data"]["in_network"] is True

    out = call_tool("check_provider_network", {"provider_npi": "9876543210", "payer_id": "PAY7710"})
    assert out["ok"] is True and out["data"]["in_network"] is False


def test_existing_authorization_tool(live_server):
    found = call_tool(
        "find_existing_authorization",
        {"member_id": "MEM884210", "service_code": "72148", "service_date": "2027-01-15"},
    )
    assert found["ok"] is True and found["data"]["found"] is True
    assert found["data"]["authorization"]["authorization_number"] == "AUTH-PA-10042"

    # The 73721 record for MEM558273 exists but expired long before the service date.
    expired = call_tool(
        "find_existing_authorization",
        {"member_id": "MEM558273", "service_code": "73721", "service_date": "2027-01-15"},
    )
    assert expired["ok"] is True and expired["data"]["found"] is False


def test_unknown_tool_and_bad_arguments_return_hints_not_exceptions(live_server):
    unknown = call_tool("no_such_tool", {})
    assert unknown["ok"] is False and "Available tools" in unknown["hint"]

    missing = call_tool("check_eligibility", {"member_id": "MEM558273"})
    assert missing["ok"] is False
    assert "service_date" in missing["error"]
    assert "member_id, service_date" in missing["hint"]

    unexpected = call_tool("check_eligibility", {"member_id": "MEM558273", "service_date": "2027-01-15", "x": 1})
    assert unexpected["ok"] is False and "unexpected" in unexpected["error"]

    wrong_type = call_tool("check_eligibility", {"member_id": 123, "service_date": "2027-01-15"})
    assert wrong_type["ok"] is False and "must be a string" in wrong_type["error"]

    bad_date = call_tool("check_eligibility", {"member_id": "MEM558273", "service_date": "next week"})
    assert bad_date["ok"] is False and "YYYY-MM-DD" in bad_date["error"]
