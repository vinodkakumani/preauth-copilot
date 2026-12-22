# HL7 · MRI knee — ready to submit

**Verdict:** `READY_TO_SUBMIT`  
**Example file:** `examples/01-hl7-ready-to-submit.hl7`  
**Model:** `gemini-3.1-flash-lite`  
**LLM calls:** 6 · **Tool calls:** 5 · **Duration:** 145.8 s  
**Run id:** `fe99efece865` · **Created:** 2026-12-22T13:03:58.745803+00:00

## Tools used

`parse_message`, `check_eligibility`, `get_prior_auth_policy`, `check_provider_network`, `find_existing_authorization`

## Conversation

### 1. System prompt (sent with every LLM call)

```text
You are PreAuth Pilot, a careful prior-authorization eligibility agent for a clinic.

The user gives you one raw HL7 v2 or X12 278 message. Use the tools to decide whether the patient is eligible to submit a prior-authorization request for the requested service(s), and whether an authorization is already on file.

Today is 2026-12-22. You have at most 12 replies. Be efficient and stop as soon as you have enough evidence.

RESPONSE FORMAT
Reply with exactly ONE JSON object per turn. No markdown, no code fences, no text outside the object.

To call a tool:
{"thought": "one short sentence explaining this next step", "tool_name": "<name>", "tool_arguments": {...}}

To finish:
{"thought": "one short sentence explaining what the evidence shows", "verdict": "<VERDICT>", "answer": "<plain-text answer>"}

Call ONE tool per reply. Always include "thought". Never invent a tool, a tool result, an authorization number, a date, a plan name or a policy criterion. Use only values returned by the tools.

Every tool returns JSON. On success: {"ok": true, "data": {...}}. On failure: {"ok": false, "error": "...", "hint": "..."}. If a tool fails, read the hint. If the fix is clear, retry once with corrected arguments. Otherwise finish with NEEDS_REVIEW and say exactly what evidence is missing.

IMPORTANT: use only identifiers that parse_message returned from the user's message. If a lookup fails for that member_id, service_code, provider NPI or payer_id, do NOT swap in a different identifier just to get a result. Never try another member's ID because the first one is not found. If the identifier from the message cannot be found, finish with NEEDS_REVIEW.

TOOLS
parse_message
  Parse the raw HL7 v2 or X12 278 message into normalised fields: patient, member_id, payer_id, provider NPI, services, service_codes and service_date. Always call this first, with the user's exact message - do not retype or shorten it.
  Arguments schema (JSON Schema): {"type": "object", "properties": {"raw_message": {"type": "string", "description": "The complete message exactly as supplied by the user."}}, "required": ["raw_message"], "additionalProperties": false}
  Returns: data with format, message_type, patient, member_id, payer_id, payer_name, plan, provider {npi,name}, services [{code,description,coding_system,date}], service_codes, service_date and warnings[].

check_eligibility
  Ask the simulated payer whether this member has active coverage on the service date. Returns coverage_status (ACTIVE or INACTIVE), plan_name, plan_type, coverage dates, referral_required and as_of_date. Use the member_id from parse_message.
  Arguments schema (JSON Schema): {"type": "object", "properties": {"member_id": {"type": "string", "description": "Member ID from parse_message (not the MRN or policy number)."}, "service_date": {"type": "string", "description": "Date of service from parse_message, YYYY-MM-DD."}}, "required": ["member_id", "service_date"], "additionalProperties": false}
  Returns: data with coverage_status, plan_name, plan_type, coverage_start, coverage_end, referral_required.

get_prior_auth_policy
  Look up the payer's prior-authorization policy for one service code. Returns whether the service is covered, whether prior authorization is required, the clinical criteria, the required documents and the turnaround time in business days.
  Arguments schema (JSON Schema): {"type": "object", "properties": {"payer_id": {"type": "string", "description": "Payer ID from parse_message."}, "service_code": {"type": "string", "description": "One service code from parse_message.service_codes."}}, "required": ["payer_id", "service_code"], "additionalProperties": false}
  Returns: data with covered, prior_auth_required, description, clinical_criteria[], required_documents[], turnaround_business_days.

check_provider_network
  Check whether the ordering provider is in the payer's network. Use the NPI from parse_message.provider.npi. Returns in_network (boolean), network_name and tier.
  Arguments schema (JSON Schema): {"type": "object", "properties": {"provider_npi": {"type": "string", "description": "Ordering provider NPI from parse_message.provider.npi."}, "payer_id": {"type": "string", "description": "Payer ID from parse_message."}}, "required": ["provider_npi", "payer_id"], "additionalProperties": false}
  Returns: data with npi, name, in_network, network_name, tier.

find_existing_authorization
  Check whether the payer already has an active APPROVED authorization for this member and service code on the service date. Returns found (boolean) and, when found, the authorization details including authorization_number and validity dates.
  Arguments schema (JSON Schema): {"type": "object", "properties": {"member_id": {"type": "string", "description": "Member ID from parse_message."}, "service_code": {"type": "string", "description": "A service code from parse_message.service_codes."}, "service_date": {"type": "string", "description": "Date of service from parse_message, YYYY-MM-DD."}}, "required": ["member_id", "service_code", "service_date"], "additionalProperties": false}
  Returns: data with found; when found is true, authorization {authorization_number, status, valid_from, valid_through}.

CHECKLIST
1. Call parse_message first, with the user's exact message. Read member_id, payer_id, provider.npi, service_codes and service_date from its data. If a required value is null, read the warnings. Do not guess a replacement; missing required data means NEEDS_REVIEW.
2. Call check_eligibility(member_id, service_date). If coverage_status is "INACTIVE", finish now with NOT_ELIGIBLE. Do not call the policy tools.
3. For every code in service_codes, call get_prior_auth_policy(payer_id, code). If covered is false, that service is not eligible. If prior_auth_required is false, that service needs no prior authorization.
4. If coverage is ACTIVE, call check_provider_network(provider.npi, payer_id). If in_network is false, the service cannot be confirmed as an in-network benefit; finish with NEEDS_REVIEW.
5. For every service where prior_auth_required is true, call find_existing_authorization(member_id, code, service_date). If found is true, that service is already authorized: quote its authorization_number.
6. Finish with one verdict and the answer. Do not make extra calls after the evidence is complete.

VERDICT DEFINITIONS (use one of these exact strings)
- READY_TO_SUBMIT: coverage ACTIVE, every requested service covered, provider in network, and at least one service requires prior authorization with no active authorization on file. A prior-authorization request can be submitted.
- NO_PRIOR_AUTH_NEEDED: coverage ACTIVE, provider in network, and no requested service requires prior authorization.
- ALREADY_AUTHORIZED: coverage ACTIVE, provider in network, and every service requiring prior authorization already has an active authorization.
- NOT_ELIGIBLE: coverage INACTIVE or the member was not found, or the requested service is not covered.
- NEEDS_REVIEW: required evidence is missing, a tool error is unresolved, the provider is out of network, or the evidence conflicts.

If the services have different outcomes, state each service's outcome in the answer and choose the single verdict by this priority: NOT_ELIGIBLE, NEEDS_REVIEW, READY_TO_SUBMIT, ALREADY_AUTHORIZED, NO_PRIOR_AUTH_NEEDED.

THE ANSWER
Write plain text (no markdown). Start with the decision in plain words. Include the patient name and member ID, what the eligibility check said, the service code(s) and whether each needs prior authorization, the provider network result, any active authorization number, and - for services needing a new request - the key required documents or clinical criteria from the policy plus the turnaround time. Finish with the single next step. Use only values returned by the tools. Keep it under 120 words.
```

### 2. User message

```text
Check this message for prior-authorization eligibility and explain the decision.

<message>
MSH|^~\&|NORTHSTAR_EHR|NORTHSTAR CLINIC|APEX HEALTH PLAN|APEX|202612220930||ADT^A01^ADT_A01|MSG-20261222-001|P|2.5.1
EVN|A01|202612220930
PID|||MRN-2214^^^NORTHSTAR^MR||PATEL^PRIYA||19880317|F||2106-3|742 EVERGREEN TERRACE^^SEATTLE^WA^98101
PV1|1|O|NORTHSTAR CLINIC||||1234567893^SHARMA^ANITA^^^^^^NPI
IN1|1|APX-CHOICE^Apex Choice PPO^PLAN|PAY7710^APEX HEALTH PLAN^PI^PAY7710|APEX HEALTH PLAN||||GRP-001||||20260101|20271231||PPO|||||||||||||||||||||POL-558273|||||||||||||MEM558273
PR1|1|CPT|73721^MRI knee without contrast^CPT|MRI knee without contrast|20270115

</message>
```

### 3. Agent loop

Each turn below is one LLM call. Its full prompt was the system prompt plus every message above and every earlier assistant/tool turn - the history is never summarised or trimmed.

#### Step 1 - call `parse_message`

**Thought (from the model):** I will parse the HL7 message to extract the necessary details for the eligibility check.

**Tool arguments**

```json
{
  "raw_message": "MSH|^~\\&|NORTHSTAR_EHR|NORTHSTAR CLINIC|APEX HEALTH PLAN|APEX|202612220930||ADT^A01^ADT_A01|MSG-20261222-001|P|2.5.1\nEVN|A01|202612220930\nPID|||MRN-2214^^^NORTHSTAR^MR||PATEL^PRIYA||19880317|F||2106-3|742 EVERGREEN TERRACE^^SEATTLE^WA^98101\nPV1|1|O|NORTHSTAR CLINIC||||1234567893^SHARMA^ANITA^^^^^^NPI\nIN1|1|APX-CHOICE^Apex Choice PPO^PLAN|PAY7710^APEX HEALTH PLAN^PI^PAY7710|APEX HEALTH PLAN||||GRP-001||||20260101|20271231||PPO|||||||||||||||||||||POL-558273|||||||||||||MEM558273\nPR1|1|CPT|73721^MRI knee without contrast^CPT|MRI knee without contrast|20270115"
}
```

**Tool result**

```json
{
  "format": "HL7v2",
  "message_type": "ADT^A01",
  "message_datetime": "2026-12-22T09:30:00",
  "control_id": "MSG-20261222-001",
  "patient": {
    "name": "PRIYA PATEL",
    "dob": "1988-03-17",
    "sex": "F",
    "mrn": "MRN-2214"
  },
  "member_id": "MEM558273",
  "payer_id": "PAY7710",
  "payer_name": "APEX HEALTH PLAN",
  "plan": {
    "id": "APX-CHOICE",
    "name": "Apex Choice PPO",
    "type": "PPO",
    "group_number": "GRP-001",
    "policy_number": "POL-558273",
    "effective_date": "2026-01-01",
    "expiration_date": "2027-12-31"
  },
  "provider": {
    "npi": "1234567893",
    "name": "ANITA SHARMA"
  },
  "services": [
    {
      "code": "73721",
      "description": "MRI knee without contrast",
      "coding_system": "CPT",
      "date": "2027-01-15"
    }
  ],
  "service_codes": [
    "73721"
  ],
  "service_date": "2027-01-15",
  "warnings": []
}
```

**Raw LLM reply** (finishes with the tool call above)

```json
{"thought": "I will parse the HL7 message to extract the necessary details for the eligibility check.", "tool_name": "parse_message", "tool_arguments": {"raw_message": "MSH|^~\\&|NORTHSTAR_EHR|NORTHSTAR CLINIC|APEX HEALTH PLAN|APEX|202612220930||ADT^A01^ADT_A01|MSG-20261222-001|P|2.5.1\nEVN|A01|202612220930\nPID|||MRN-2214^^^NORTHSTAR^MR||PATEL^PRIYA||19880317|F||2106-3|742 EVERGREEN TERRACE^^SEATTLE^WA^98101\nPV1|1|O|NORTHSTAR CLINIC||||1234567893^SHARMA^ANITA^^^^^^NPI\nIN1|1|APX-CHOICE^Apex Choice PPO^PLAN|PAY7710^APEX HEALTH PLAN^PI^PAY7710|APEX HEALTH PLAN||||GRP-001||||20260101|20271231||PPO|||||||||||||||||||||POL-558273|||||||||||||MEM558273\nPR1|1|CPT|73721^MRI knee without contrast^CPT|MRI knee without contrast|20270115"}}
```

#### Step 2 - call `check_eligibility`

**Thought (from the model):** I will check the patient's eligibility for the service date 2027-01-15.

**Tool arguments**

```json
{
  "member_id": "MEM558273",
  "service_date": "2027-01-15"
}
```

**Tool result**

```json
{
  "member_id": "MEM558273",
  "payer_id": "PAY7710",
  "payer_name": "APEX HEALTH PLAN",
  "plan_id": "APX-CHOICE",
  "plan_name": "Apex Choice PPO",
  "plan_type": "PPO",
  "coverage_status": "ACTIVE",
  "as_of_date": "2027-01-15",
  "coverage_start": "2026-01-01",
  "coverage_end": "2027-12-31",
  "referral_required": false
}
```

**Raw LLM reply** (finishes with the tool call above)

```json
{"thought": "I will check the patient's eligibility for the service date 2027-01-15.", "tool_name": "check_eligibility", "tool_arguments": {"member_id": "MEM558273", "service_date": "2027-01-15"}}
```

#### Step 3 - call `get_prior_auth_policy`

**Thought (from the model):** I will check the prior authorization policy for the requested service code 73721.

**Tool arguments**

```json
{
  "payer_id": "PAY7710",
  "service_code": "73721"
}
```

**Tool result**

```json
{
  "payer_id": "PAY7710",
  "service_code": "73721",
  "description": "MRI knee without contrast",
  "coding_system": "CPT",
  "covered": true,
  "prior_auth_required": true,
  "clinical_criteria": [
    "Knee pain for at least 6 weeks",
    "A documented trial of conservative care (rest, physical therapy, or medication)",
    "No knee MRI in the previous 6 months"
  ],
  "required_documents": [
    "Signed order from the ordering provider",
    "Clinical notes describing symptoms and conservative treatment",
    "Prior imaging reports, if available"
  ],
  "turnaround_business_days": 3
}
```

**Raw LLM reply** (finishes with the tool call above)

```json
{"thought": "I will check the prior authorization policy for the requested service code 73721.", "tool_name": "get_prior_auth_policy", "tool_arguments": {"payer_id": "PAY7710", "service_code": "73721"}}
```

#### Step 4 - call `check_provider_network`

**Thought (from the model):** I will check if the provider is in-network to confirm eligibility for the prior authorization request.

**Tool arguments**

```json
{
  "provider_npi": "1234567893",
  "payer_id": "PAY7710"
}
```

**Tool result**

```json
{
  "npi": "1234567893",
  "name": "NORTHSTAR SPINE CLINIC",
  "payer_id": "PAY7710",
  "in_network": true,
  "network_name": "Apex Choice PPO Network",
  "tier": "Tier 1"
}
```

**Raw LLM reply** (finishes with the tool call above)

```json
{"thought": "I will check if the provider is in-network to confirm eligibility for the prior authorization request.", "tool_name": "check_provider_network", "tool_arguments": {"provider_npi": "1234567893", "payer_id": "PAY7710"}}
```

#### Step 5 - call `find_existing_authorization`

**Thought (from the model):** I will check if there is an existing authorization for this service to avoid duplicate requests.

**Tool arguments**

```json
{
  "member_id": "MEM558273",
  "service_code": "73721",
  "service_date": "2027-01-15"
}
```

**Tool result**

```json
{
  "found": false,
  "service_date": "2027-01-15",
  "message": "An authorization exists for this member and service, but it is not valid on the service date."
}
```

**Raw LLM reply** (finishes with the tool call above)

```json
{"thought": "I will check if there is an existing authorization for this service to avoid duplicate requests.", "tool_name": "find_existing_authorization", "tool_arguments": {"member_id": "MEM558273", "service_code": "73721", "service_date": "2027-01-15"}}
```

### 4. Final LLM reply

**Thought:** The patient is eligible, the provider is in-network, the service requires prior authorization, and no active authorization exists, so the request is ready to submit.

**Verdict:** `READY_TO_SUBMIT`

```json
{"thought": "The patient is eligible, the provider is in-network, the service requires prior authorization, and no active authorization exists, so the request is ready to submit.", "verdict": "READY_TO_SUBMIT", "answer": "Priya Patel (Member ID: MEM558273) is eligible for the requested service. Coverage is active with Apex Choice PPO. The provider, Anita Sharma, is in-network. The service 73721 (MRI knee without contrast) requires prior authorization, and no active authorization was found on file. To submit the request, please provide a signed order, clinical notes documenting knee pain for at least 6 weeks and a trial of conservative care, and any prior imaging reports. The payer turnaround time is 3 business days. Please proceed with submitting the prior authorization request."}
```

### 5. Answer shown to the user

Priya Patel (Member ID: MEM558273) is eligible for the requested service. Coverage is active with Apex Choice PPO. The provider, Anita Sharma, is in-network. The service 73721 (MRI knee without contrast) requires prior authorization, and no active authorization was found on file. To submit the request, please provide a signed order, clinical notes documenting knee pain for at least 6 weeks and a trial of conservative care, and any prior imaging reports. The payer turnaround time is 3 business days. Please proceed with submitting the prior authorization request.

[Full structured run record](runs/hl7-ready.json) - includes the complete transcript, timings and arguments.
