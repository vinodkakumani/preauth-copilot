"""A tiny simulated payer API.

These endpoints stand in for the real eligibility / benefits / network /
authorization APIs a clinic would call. They read the synthetic JSON data in
``data/`` and are called over HTTP by the tool functions in ``agent/tools.py``.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse


DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _load(name: str) -> Any:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


MEMBERS = {m["member_id"]: m for m in _load("members.json")}
POLICIES = _load("policies.json")
PROVIDERS = {(p["npi"], p["payer_id"]): p for p in _load("providers.json")}
AUTHORIZATIONS = _load("authorizations.json")

router = APIRouter(prefix="/mock-api", tags=["mock payer API"])


def _error(status: int, message: str, hint: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": message, "hint": hint})


def _parse_date(value: str, field: str) -> date | JSONResponse:
    try:
        if not isinstance(value, str) or len(value) != 10:
            raise ValueError
        return date.fromisoformat(value)
    except ValueError:
        return _error(
            400,
            f"'{field}' must be an ISO date in YYYY-MM-DD format; got {value!r}.",
            f"Use the {field} returned by parse_message, for example 2027-01-15.",
        )


@router.get("/payer/eligibility")
def eligibility(
    member_id: str = Query(..., description="Member ID from HL7 IN1-49 or X12 NM1*IL*...*MI."),
    service_date: str = Query(..., description="Date of service, YYYY-MM-DD."),
) -> Any:
    """Does this member have active coverage on the date of service?"""
    as_of = _parse_date(service_date, "service_date")
    if isinstance(as_of, JSONResponse):
        return as_of

    member = MEMBERS.get(member_id.strip())
    if not member:
        return _error(
            404,
            f"No member found with member_id '{member_id}'.",
            "Use the member_id returned by parse_message. For HL7 that is IN1-49 "
            "(not the MRN or policy number); for X12 it is NM1*IL*...*MI. "
            "If that member_id is still not found, finish with NEEDS_REVIEW and "
            "say so; do not substitute another member's ID.",
        )

    start = date.fromisoformat(member["coverage_start"])
    end = date.fromisoformat(member["coverage_end"])
    active = start <= as_of <= end
    data = {
        "member_id": member["member_id"],
        "payer_id": member["payer_id"],
        "payer_name": member["payer_name"],
        "plan_id": member["plan_id"],
        "plan_name": member["plan_name"],
        "plan_type": member["plan_type"],
        "coverage_status": "ACTIVE" if active else "INACTIVE",
        "as_of_date": as_of.isoformat(),
        "coverage_start": member["coverage_start"],
        "coverage_end": member["coverage_end"],
        "referral_required": member["referral_required"],
    }
    if not active:
        if as_of < start:
            data["reason"] = f"Coverage starts on {member['coverage_start']}."
        else:
            data["reason"] = f"Coverage ended on {member['coverage_end']}."
    return data


@router.get("/payer/prior-auth-policy")
def prior_auth_policy(
    payer_id: str = Query(..., description="Payer ID from the parsed message."),
    service_code: str = Query(..., description="CPT/service code from the parsed message."),
) -> Any:
    """Is this service covered, does it need prior auth, and what is required?"""
    policy = POLICIES.get(payer_id.strip(), {}).get(service_code.strip())
    if not policy:
        return _error(
            404,
            f"No prior-authorization policy found for payer '{payer_id}' and service code '{service_code}'.",
            "Check the payer_id and service_code returned by parse_message. "
            "The service code must be one of the message's service_codes. If no policy "
            "exists for that code, finish with NEEDS_REVIEW; do not guess another code.",
        )
    return {"payer_id": payer_id, "service_code": service_code, **policy}


@router.get("/payer/providers")
def provider_network(
    npi: str = Query(..., description="Ordering provider NPI from the parsed message."),
    payer_id: str = Query(..., description="Payer ID from the parsed message."),
) -> Any:
    """Check whether a provider is in the payer's network."""
    record = PROVIDERS.get((npi.strip(), payer_id.strip()))
    if not record:
        return _error(
            404,
            f"No provider record found for NPI '{npi}' with payer '{payer_id}'.",
            "Use provider.npi from parse_message (HL7 PV1-7 or X12 NM1*1P*...*XX). "
            "If that NPI still has no record, finish with NEEDS_REVIEW and say so; do not "
            "substitute another provider.",
        )
    return record


@router.get("/payer/authorizations")
def existing_authorization(
    member_id: str = Query(..., description="Member ID from the parsed message."),
    service_code: str = Query(..., description="CPT/service code to check."),
    service_date: str = Query(..., description="Date of service, YYYY-MM-DD."),
) -> Any:
    """Look for an APPROVED authorization that is valid on the service date."""
    as_of = _parse_date(service_date, "service_date")
    if isinstance(as_of, JSONResponse):
        return as_of

    for_member_service = [
        a for a in AUTHORIZATIONS
        if a["member_id"] == member_id and a["service_code"] == service_code
    ]
    active = [
        a for a in for_member_service
        if a["status"] == "APPROVED"
        and date.fromisoformat(a["valid_from"]) <= as_of <= date.fromisoformat(a["valid_through"])
    ]
    if active:
        return {"found": True, "authorization": active[0], "service_date": as_of.isoformat()}
    if for_member_service:
        return {
            "found": False,
            "service_date": as_of.isoformat(),
            "message": "An authorization exists for this member and service, but it is not valid on the service date.",
        }
    return {
        "found": False,
        "service_date": as_of.isoformat(),
        "message": "No authorization exists for this member and service.",
    }
