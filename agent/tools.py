"""Custom tools for the prior-authorization agent.

Each tool has a name, a description, a JSON-Schema for its arguments and a
helpful failure path. Tool errors are returned as data (never raised to the
loop) so the model can read the hint and correct itself on the next turn.
"""

from __future__ import annotations

import json
import os
from datetime import date
from typing import Any, Callable

import requests

from .parsers import ParseError, parse_message


class ToolError(Exception):
    """A tool failure with an optional actionable hint."""

    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.hint = hint


def _api_base() -> str:
    return os.environ.get("PREAUTH_API_BASE", "http://127.0.0.1:8000").rstrip("/")


def _api_get(path: str, params: dict[str, Any]) -> Any:
    """GET a simulated payer endpoint; turn errors into a ToolError."""
    url = _api_base() + path
    try:
        response = requests.get(url, params=params, timeout=5)
    except requests.RequestException as exc:
        raise ToolError(
            f"Could not reach the simulated payer API at {url}: {exc}",
            "The local server may not be running. Start it with "
            "`.venv/bin/python server.py` and try again.",
        ) from exc
    try:
        body = response.json()
    except ValueError as exc:
        raise ToolError(
            f"The simulated payer API returned a non-JSON response (HTTP {response.status_code}).",
            "Check that PREAUTH_API_BASE points at the PreAuth Pilot server.",
        ) from exc
    if response.status_code != 200:
        message = body.get("error") if isinstance(body, dict) else None
        hint = body.get("hint") if isinstance(body, dict) else None
        raise ToolError(
            message or f"The simulated payer API returned HTTP {response.status_code}.",
            hint,
        )
    return body


def _check_date(value: str) -> str:
    try:
        if len(value) != 10:
            raise ValueError
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError) as exc:
        raise ToolError(
            f"service_date must be an ISO date (YYYY-MM-DD); got {value!r}.",
            "Use the service_date that parse_message returned, for example 2027-01-15.",
        ) from exc


# --------------------------------------------------------------------- tools


def _parse_message_tool(raw_message: str) -> dict[str, Any]:
    try:
        return parse_message(raw_message)
    except ParseError as exc:
        raise ToolError(str(exc), "Paste the complete message; it must start with MSH for HL7 v2 or ISA for X12 278.") from exc


def _check_eligibility_tool(member_id: str, service_date: str) -> dict[str, Any]:
    return _api_get(
        "/mock-api/payer/eligibility",
        {"member_id": member_id.strip(), "service_date": _check_date(service_date)},
    )


def _get_prior_auth_policy_tool(payer_id: str, service_code: str) -> dict[str, Any]:
    return _api_get(
        "/mock-api/payer/prior-auth-policy",
        {"payer_id": payer_id.strip(), "service_code": service_code.strip()},
    )


def _check_provider_network_tool(provider_npi: str, payer_id: str) -> dict[str, Any]:
    return _api_get(
        "/mock-api/payer/providers",
        {"npi": provider_npi.strip(), "payer_id": payer_id.strip()},
    )


def _find_existing_authorization_tool(member_id: str, service_code: str, service_date: str) -> dict[str, Any]:
    return _api_get(
        "/mock-api/payer/authorizations",
        {
            "member_id": member_id.strip(),
            "service_code": service_code.strip(),
            "service_date": _check_date(service_date),
        },
    )


def _schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


TOOL_SPECS: dict[str, dict[str, Any]] = {
    "parse_message": {
        "description": (
            "Parse the raw HL7 v2 or X12 278 message into normalised fields: patient, "
            "member_id, payer_id, provider NPI, services, service_codes and service_date. "
            "Always call this first, with the user's exact message - do not retype or shorten it."
        ),
        "returns": (
            "data with format, message_type, patient, member_id, payer_id, payer_name, "
            "plan, provider {npi,name}, services [{code,description,coding_system,date}], "
            "service_codes, service_date and warnings[]."
        ),
        "parameters": _schema(
            {"raw_message": {"type": "string", "description": "The complete message exactly as supplied by the user."}},
            ["raw_message"],
        ),
        "func": _parse_message_tool,
    },
    "check_eligibility": {
        "description": (
            "Ask the simulated payer whether this member has active coverage on the service date. "
            "Returns coverage_status (ACTIVE or INACTIVE), plan_name, plan_type, coverage dates, "
            "referral_required and as_of_date. Use the member_id from parse_message."
        ),
        "returns": "data with coverage_status, plan_name, plan_type, coverage_start, coverage_end, referral_required.",
        "parameters": _schema(
            {
                "member_id": {"type": "string", "description": "Member ID from parse_message (not the MRN or policy number)."},
                "service_date": {"type": "string", "description": "Date of service from parse_message, YYYY-MM-DD."},
            },
            ["member_id", "service_date"],
        ),
        "func": _check_eligibility_tool,
    },
    "get_prior_auth_policy": {
        "description": (
            "Look up the payer's prior-authorization policy for one service code. Returns whether "
            "the service is covered, whether prior authorization is required, the clinical criteria, "
            "the required documents and the turnaround time in business days."
        ),
        "returns": "data with covered, prior_auth_required, description, clinical_criteria[], required_documents[], turnaround_business_days.",
        "parameters": _schema(
            {
                "payer_id": {"type": "string", "description": "Payer ID from parse_message."},
                "service_code": {"type": "string", "description": "One service code from parse_message.service_codes."},
            },
            ["payer_id", "service_code"],
        ),
        "func": _get_prior_auth_policy_tool,
    },
    "check_provider_network": {
        "description": (
            "Check whether the ordering provider is in the payer's network. Use the NPI from "
            "parse_message.provider.npi. Returns in_network (boolean), network_name and tier."
        ),
        "returns": "data with npi, name, in_network, network_name, tier.",
        "parameters": _schema(
            {
                "provider_npi": {"type": "string", "description": "Ordering provider NPI from parse_message.provider.npi."},
                "payer_id": {"type": "string", "description": "Payer ID from parse_message."},
            },
            ["provider_npi", "payer_id"],
        ),
        "func": _check_provider_network_tool,
    },
    "find_existing_authorization": {
        "description": (
            "Check whether the payer already has an active APPROVED authorization for this member "
            "and service code on the service date. Returns found (boolean) and, when found, the "
            "authorization details including authorization_number and validity dates."
        ),
        "returns": "data with found; when found is true, authorization {authorization_number, status, valid_from, valid_through}.",
        "parameters": _schema(
            {
                "member_id": {"type": "string", "description": "Member ID from parse_message."},
                "service_code": {"type": "string", "description": "A service code from parse_message.service_codes."},
                "service_date": {"type": "string", "description": "Date of service from parse_message, YYYY-MM-DD."},
            },
            ["member_id", "service_code", "service_date"],
        ),
        "func": _find_existing_authorization_tool,
    },
}


def describe_tools() -> str:
    """The tool catalogue shown to the LLM (names, descriptions, schemas)."""
    blocks = []
    for name, spec in TOOL_SPECS.items():
        blocks.append(
            f"{name}\n"
            f"  {spec['description']}\n"
            f"  Arguments schema (JSON Schema): {json.dumps(spec['parameters'], ensure_ascii=False)}\n"
            f"  Returns: {spec['returns']}"
        )
    return "\n\n".join(blocks)


def _type_ok(value: Any, expected: str) -> bool:
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    return True


def _validate_arguments(name: str, args: Any) -> dict[str, Any]:
    spec = TOOL_SPECS[name]
    schema = spec["parameters"]
    if not isinstance(args, dict):
        raise ToolError(
            f"tool_arguments for {name} must be a JSON object, not {type(args).__name__}.",
            f"Send tool_arguments as an object with: {', '.join(schema['required'])}.",
        )
    missing = [key for key in schema["required"] if key not in args or args[key] is None]
    if missing:
        raise ToolError(
            f"{name} is missing required argument(s): {', '.join(missing)}.",
            f"{name} takes: {', '.join(schema['required'])}. See the Arguments schema above.",
        )
    unknown = [key for key in args if key not in schema["properties"]]
    if unknown:
        raise ToolError(
            f"{name} got unexpected argument(s): {', '.join(unknown)}.",
            f"Allowed arguments for {name}: {', '.join(schema['properties'])}. Check the spelling.",
        )
    for key, value in args.items():
        expected = schema["properties"][key].get("type")
        if expected and not _type_ok(value, expected):
            raise ToolError(
                f"{name}: argument '{key}' must be a {expected}; got {type(value).__name__}.",
                f"Pass {key} as a {expected}. Example: {json.dumps(schema['properties'][key].get('description', ''))}",
            )
    return args


def call_tool(name: str, args: Any) -> dict[str, Any]:
    """Run one tool and return the envelope the model sees.

    Never raises: every failure (bad name, bad arguments, payer API error,
    parser error) comes back as ``{"ok": false, "error": ..., "hint": ...}``
    so the agent can read it and try a corrected call.
    """
    if not isinstance(name, str) or name not in TOOL_SPECS:
        return {
            "ok": False,
            "error": f"Unknown tool: {name!r}.",
            "hint": f"Available tools: {', '.join(TOOL_SPECS)}. Use one of those names exactly.",
        }
    try:
        clean_args = _validate_arguments(name, args)
        data = TOOL_SPECS[name]["func"](**clean_args)
        return {"ok": True, "data": data}
    except ToolError as exc:
        out = {"ok": False, "error": str(exc)}
        if exc.hint:
            out["hint"] = exc.hint
        return out
    except Exception as exc:  # never let a tool crash the loop
        return {
            "ok": False,
            "error": f"Tool {name} failed unexpectedly: {type(exc).__name__}: {exc}",
            "hint": "Try the previous call again with corrected arguments. If it still fails, "
                    "finish with verdict NEEDS_REVIEW and say what evidence could not be retrieved.",
        }
