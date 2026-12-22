from __future__ import annotations

from pathlib import Path

import pytest

from agent.parsers import ParseError, parse_message


EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def read(name: str) -> str:
    return (EXAMPLES / name).read_text(encoding="utf-8")


def test_hl7_example_normalises_patient_member_provider_service():
    parsed = parse_message(read("01-hl7-ready-to-submit.hl7"))
    assert parsed["format"] == "HL7v2"
    assert parsed["message_type"] == "ADT^A01"
    assert parsed["member_id"] == "MEM558273"
    assert parsed["payer_id"] == "PAY7710"
    assert parsed["patient"]["name"] == "PRIYA PATEL"
    assert parsed["patient"]["dob"] == "1988-03-17"
    assert parsed["provider"]["npi"] == "1234567893"
    assert parsed["service_codes"] == ["73721"]
    assert parsed["service_date"] == "2027-01-15"
    assert parsed["services"][0]["description"] == "MRI knee without contrast"
    assert parsed["warnings"] == []


def test_hl7_accepts_carriage_return_segments():
    raw = read("01-hl7-ready-to-submit.hl7").replace("\n", "\r")
    assert parse_message(raw)["member_id"] == "MEM558273"


def test_x12_278_extracts_both_services_and_provider():
    parsed = parse_message(read("02-x12-already-authorized.x12"))
    assert parsed["format"] == "X12 278"
    assert parsed["message_type"] == "278"
    assert parsed["member_id"] == "MEM884210"
    assert parsed["payer_id"] == "PAY7710"
    assert parsed["provider"] == {"npi": "1234567893", "name": "NORTHSTAR SPINE CLINIC"}
    assert parsed["service_codes"] == ["72148", "72158"]
    assert parsed["service_date"] == "2027-01-15"
    assert [s["date"] for s in parsed["services"]] == ["2027-01-15", "2027-01-15"]


def test_x12_270_is_rejected_with_helpful_message():
    raw = read("02-x12-already-authorized.x12").replace(
        "ST*278*0001*005010X217", "ST*270*0001*005010X279"
    )
    with pytest.raises(ParseError, match="270"):
        parse_message(raw)


def test_unknown_format_raises():
    with pytest.raises(ParseError):
        parse_message("hello, this is not a message")
    with pytest.raises(ParseError):
        parse_message("   ")


def test_missing_in1_produces_warnings_not_fake_values():
    lines = [line for line in read("01-hl7-ready-to-submit.hl7").splitlines() if not line.startswith("IN1")]
    parsed = parse_message("\n".join(lines))
    assert parsed["member_id"] is None
    assert any("IN1-49" in w for w in parsed["warnings"])


def test_inactive_and_unknown_examples_parse():
    assert parse_message(read("03-hl7-inactive-coverage.hl7"))["member_id"] == "MEM660501"
    assert parse_message(read("04-hl7-unknown-member.hl7"))["member_id"] == "MEM000000"
    assert parse_message(read("05-hl7-no-prior-auth-needed.hl7"))["service_codes"] == ["99213"]
