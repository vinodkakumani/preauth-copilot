"""Deterministic parsers for the two message types PreAuth Pilot accepts.

The LLM never parses the raw text itself: it calls ``parse_message`` (this
module) and gets the same normalised shape for both HL7 v2 and X12 278.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any


class ParseError(ValueError):
    """A problem in the user's message - safe to show back to the model."""


def _date_from_digits(value: str | None) -> str | None:
    if not value:
        return None
    digits = re.sub(r"\D", "", value)
    if len(digits) < 8:
        return None
    try:
        dt = datetime.strptime(digits[:8], "%Y%m%d")
    except ValueError:
        return None
    return dt.date().isoformat()


def _hl7_datetime(value: str | None) -> str | None:
    digits = re.sub(r"\D", "", value or "")
    d = _date_from_digits(digits)
    if not d:
        return None
    if len(digits) >= 14:
        return f"{d}T{digits[8:10]}:{digits[10:12]}:{digits[12:14]}"
    if len(digits) >= 12:
        return f"{d}T{digits[8:10]}:{digits[10:12]}:00"
    return d


def _field(segment: list[str], index: int) -> str:
    """Return field ``index`` of a split segment (index 0 is the segment name)."""
    return segment[index] if index < len(segment) else ""


def _split_components(value: str, separator: str) -> list[str]:
    return value.split(separator) if value else [""]


def _component(value: str, index: int, separator: str) -> str:
    parts = _split_components(value, separator)
    return parts[index].strip() if index < len(parts) else ""


def _plain_text(value: str, separator: str) -> str:
    """Join the components of an XON/XPN field into readable text."""
    return " ".join(p.strip() for p in value.split(separator) if p.strip())


def parse_hl7(text: str) -> dict[str, Any]:
    """Parse the subset of HL7 v2 that PreAuth Pilot uses.

    Fields used: MSH-7/9/10, PID-3/5/7/8, PV1-7 (NPI), IN1-2/3/4/12/13/15/36/49
    (plan, payer, plan dates, policy number, insured's ID number) and PR1-2/3/5
    (coding system, procedure code, procedure date).
    """
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    if not lines or not lines[0].startswith("MSH"):
        raise ParseError("Expected an HL7 v2 message starting with 'MSH'.")

    field_sep = lines[0][3]  # MSH-1 is the character immediately after "MSH"
    msh = lines[0].split(field_sep)
    if len(msh) < 10:
        raise ParseError(
            "The MSH segment is too short. An HL7 v2 message needs at least "
            "MSH-1 through MSH-10 (separators, sending app, message type, control ID)."
        )

    encoding = _field(msh, 1)
    comp_sep = encoding[0] if encoding else "^"

    first: dict[str, list[str]] = {}
    all_segments: list[list[str]] = []
    for line in lines:
        parts = line.split(field_sep)
        name = (parts[0] or "").strip()
        all_segments.append(parts)
        if name and name not in first:
            first[name] = parts

    msh9 = _field(msh, 8)
    type_parts = msh9.split(comp_sep)
    message_type = "^".join(p for p in type_parts[:2] if p) or "unknown"

    # ---- Patient (PID) -------------------------------------------------
    patient: dict[str, Any] = {"name": None, "dob": None, "sex": None, "mrn": None}
    pid = first.get("PID")
    warnings: list[str] = []
    if pid:
        patient["mrn"] = _component(_field(pid, 3), 0, comp_sep) or None
        name_field = _field(pid, 5)
        family = _component(name_field, 0, comp_sep)
        given = _component(name_field, 1, comp_sep)
        patient["name"] = " ".join(p for p in (given, family) if p) or None
        patient["dob"] = _date_from_digits(_field(pid, 7))
        patient["sex"] = _plain_text(_field(pid, 8), comp_sep) or None
    else:
        warnings.append("No PID segment found, so the patient demographics are missing.")

    # ---- Ordering / attending provider (PV1-7, an XCN) -----------------
    provider_npi: str | None = None
    provider_name: str | None = None
    pv1 = first.get("PV1")
    if pv1:
        xcn = _field(pv1, 7)
        if xcn:
            parts = _split_components(xcn, comp_sep)
            provider_npi = parts[0].strip() or None
            family = parts[1].strip() if len(parts) > 1 else ""
            given = parts[2].strip() if len(parts) > 2 else ""
            provider_name = " ".join(p for p in (given, family) if p) or None

    # ---- Insurance (IN1) -----------------------------------------------
    in1 = first.get("IN1")
    member_id = payer_id = payer_name = None
    plan_id = plan_name = plan_type = group_number = policy_number = None
    coverage_start = coverage_end = None
    if in1:
        member_id = _component(_field(in1, 49), 0, comp_sep) or None  # Insured's ID Number
        payer_id = _component(_field(in1, 3), 0, comp_sep) or None
        payer_name = _plain_text(_field(in1, 4), comp_sep) or None
        plan_field = _field(in1, 2)
        plan_id = _component(plan_field, 0, comp_sep) or None
        plan_name = _component(plan_field, 1, comp_sep) or None
        plan_type = _component(_field(in1, 15), 0, comp_sep) or None
        group_number = _component(_field(in1, 8), 0, comp_sep) or None
        policy_number = _component(_field(in1, 36), 0, comp_sep) or None
        coverage_start = _date_from_digits(_field(in1, 12))
        coverage_end = _date_from_digits(_field(in1, 13))
    else:
        warnings.append("No IN1 segment found, so the member ID and payer are missing.")

    # ---- Requested procedure(s) (PR1) ----------------------------------
    services: list[dict[str, Any]] = []
    for parts in all_segments:
        if (parts[0] or "").strip() != "PR1":
            continue
        code_field = _field(parts, 3)
        code = _component(code_field, 0, comp_sep)
        if not code:
            continue
        services.append(
            {
                "code": code,
                "description": _component(code_field, 1, comp_sep) or _field(parts, 4) or None,
                "coding_system": _component(code_field, 2, comp_sep) or _field(parts, 2) or None,
                "date": _date_from_digits(_field(parts, 5)),
            }
        )

    service_codes = list(dict.fromkeys(s["code"] for s in services if s.get("code")))
    dates = [s["date"] for s in services if s.get("date")]
    service_date = dates[0] if dates and len(set(dates)) == 1 else (dates[0] if dates else None)
    if dates and len(set(dates)) > 1:
        warnings.append(
            "The PR1 segments have different procedure dates; use the per-service "
            "'date' field instead of 'service_date'."
        )

    if not member_id:
        warnings.append(
            "No member ID found (HL7 IN1-49, Insured's ID Number). "
            "check_eligibility needs a member ID; do not substitute the MRN or policy number."
        )
    if not payer_id:
        warnings.append("No payer ID found (HL7 IN1-3).")
    if not provider_npi:
        warnings.append(
            "No ordering provider NPI found (HL7 PV1-7). Provider network status cannot be checked."
        )
    if not service_codes:
        warnings.append(
            "No PR1 procedure found. The message needs at least one PR1 segment with a CPT code."
        )
    if not service_date and service_codes:
        warnings.append("No procedure date found (HL7 PR1-5).")

    return {
        "format": "HL7v2",
        "message_type": message_type,
        "message_datetime": _hl7_datetime(_field(msh, 6)),
        "control_id": _field(msh, 9) or None,
        "patient": patient,
        "member_id": member_id,
        "payer_id": payer_id,
        "payer_name": payer_name,
        "plan": {
            "id": plan_id,
            "name": plan_name,
            "type": plan_type,
            "group_number": group_number,
            "policy_number": policy_number,
            "effective_date": coverage_start,
            "expiration_date": coverage_end,
        },
        "provider": {"npi": provider_npi, "name": provider_name},
        "services": services,
        "service_codes": service_codes,
        "service_date": service_date,
        "warnings": warnings,
    }


def parse_x12(text: str) -> dict[str, Any]:
    """Parse the fields of an X12 278 prior-authorization request we need.

    Reads transaction set 278 only. It handles the standard ISA delimiters,
    NM1 loops (payer X3/PR, requester 1P, subscriber IL), DMG, and the
    SV1/DTP 472 service lines. This is deliberately a narrow demo parser,
    not a general X12 engine.
    """
    raw = text.strip()
    first_line = raw.splitlines()[0].strip() if raw else ""
    if not first_line.startswith("ISA"):
        raise ParseError("Expected an X12 message starting with 'ISA'.")
    if len(first_line) < 106:
        raise ParseError(
            "The ISA segment is shorter than 106 characters. Make sure the fixed-width "
            "ISA header was not collapsed when the message was copied."
        )

    element_sep = first_line[3]
    segment_term = first_line[-1]
    isa_body = first_line[:-1]
    isa_parts = isa_body.split(element_sep)
    comp_sep = (isa_parts[-1][:1] if isa_parts and isa_parts[-1] else ":")
    if not comp_sep:
        comp_sep = ":"

    segments: list[list[str]] = []
    for chunk in raw.split(segment_term):
        chunk = chunk.strip("\r\n\t ")
        if chunk:
            segments.append(chunk.split(element_sep))

    first: dict[str, list[str]] = {}
    for parts in segments:
        name = (parts[0] or "").strip()
        if name and name not in first:
            first[name] = parts

    st = first.get("ST")
    if not st:
        raise ParseError("No ST segment found, so this is not an X12 transaction set.")
    tx = _field(st, 1).strip()
    if tx != "278":
        raise ParseError(
            f"Unsupported X12 transaction set '{tx or 'unknown'}'. "
            "This demo accepts X12 278 prior-authorization requests only. "
            "Paste a 278 request (ST*278*...), not a 270 eligibility inquiry."
        )

    warnings: list[str] = []
    payer_id = payer_name = provider_npi = provider_name = None
    member_id = member_name = None
    patient_name = None
    dob = sex = None
    trace_ref = None

    # NM1 loops. In the request fixture the payer is X3; PR is the usual
    # payer entity code in a 270. Accept both.
    nm1_segments = [parts for parts in segments if (parts[0] or "").strip() == "NM1"]
    subscriber_nm1 = None
    patient_nm1 = None
    for parts in nm1_segments:
        entity = _field(parts, 1).strip()
        name = _plain_text(_field(parts, 3), comp_sep) or None
        first_name = _field(parts, 4).strip() or None
        if entity in ("PR", "X3"):
            payer_name = name
            payer_id = _component(_field(parts, 9), 0, comp_sep) or None
        elif entity == "1P":
            provider_name = name
            provider_npi = _component(_field(parts, 9), 0, comp_sep) or None
        elif entity == "IL":
            subscriber_nm1 = parts
            member_id = _component(_field(parts, 9), 0, comp_sep) or None
            member_name = " ".join(p for p in (first_name, name) if p) or None
        elif entity == "QC":
            patient_nm1 = parts
            patient_name = " ".join(p for p in (first_name, name) if p) or None

    for parts in segments:
        name = (parts[0] or "").strip()
        if name == "DMG":
            dob = _date_from_digits(_field(parts, 2)) or dob
            sex = _field(parts, 3).strip() or sex
        elif name == "BHT":
            trace_ref = _field(parts, 3).strip() or trace_ref

    if patient_name is None:
        patient_name = member_name

    # Service lines: SV1 products followed by a DTP*472 service date.
    services: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for parts in segments:
        name = (parts[0] or "").strip()
        if name == "SV1":
            composite = _field(parts, 1)
            comps = _split_components(composite, comp_sep)
            if len(comps) >= 2:
                qualifier, code = comps[0].strip(), comps[1].strip()
            else:
                qualifier, code = None, composite.strip()
            current = {
                "code": code or None,
                "description": None,
                "coding_system": qualifier,
                "date": None,
            }
            services.append(current)
        elif name == "DTP" and _field(parts, 1).strip() == "472":
            date_val = _date_from_digits(_field(parts, 3))
            if current is not None and date_val:
                current["date"] = date_val

    services = [s for s in services if s.get("code")]
    service_codes = list(dict.fromkeys(s["code"] for s in services if s.get("code")))
    dates = [s["date"] for s in services if s.get("date")]
    service_date = dates[0] if dates else None
    if dates and len(dates) > 1 and len(set(dates)) > 1:
        # Keep a single top-level date when it is unambiguous; otherwise the
        # agent has to look at services[i].date.
        service_date = None
        warnings.append(
            "The service lines have different dates. Use each item in 'services' "
            "and its own 'date' instead of the top-level service_date."
        )

    if not payer_id:
        warnings.append("No payer found (X12 NM1*X3 or NM1*PR).")
    if not member_id:
        warnings.append("No subscriber member ID found (X12 NM1*IL*...*MI*<member id>).")
    if not provider_npi:
        warnings.append("No requester NPI found (X12 NM1*1P*...*XX*<npi>).")
    if not service_codes:
        warnings.append("No service line found (X12 SV1).")
    if not service_date:
        warnings.append("No service date found (X12 DTP*472).")

    bht = first.get("BHT")
    message_datetime = None
    if bht:
        dt = _date_from_digits(_field(bht, 4))
        tm = _field(bht, 5).strip()
        if dt:
            message_datetime = f"{dt}T{tm[0:2]}:{tm[2:4]}:00" if len(tm) >= 4 else dt

    return {
        "format": "X12 278",
        "message_type": "278",
        "message_datetime": message_datetime,
        "control_id": _field(st, 2) or None,
        "trace_id": trace_ref,
        "patient": {"name": patient_name, "dob": dob, "sex": sex, "mrn": None},
        "member_id": member_id,
        "payer_id": payer_id,
        "payer_name": payer_name,
        "plan": {},
        "provider": {"npi": provider_npi, "name": provider_name},
        "services": services,
        "service_codes": service_codes,
        "service_date": service_date,
        "warnings": warnings,
    }


def parse_message(raw_message: str) -> dict[str, Any]:
    """Detect the message format and return the normalised fields."""
    if not isinstance(raw_message, str):
        raise ParseError("raw_message must be a string containing the full HL7 or X12 message.")
    text = raw_message.lstrip("\ufeff \t\r\n")
    if not text.strip():
        raise ParseError(
            "The message is empty. Paste a full HL7 v2 message (starts with 'MSH') "
            "or an X12 278 request (starts with 'ISA')."
        )
    if text.startswith("MSH"):
        return parse_hl7(text)
    if text.startswith("ISA"):
        return parse_x12(text)
    preview = text.strip().splitlines()[0][:80]
    raise ParseError(
        "Could not identify the message format. It must start with 'MSH' (HL7 v2) "
        f"or 'ISA' (X12 278). The message started with: {preview!r}"
    )
