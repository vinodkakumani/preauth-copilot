# X12 278 · lumbar MRIs — already authorized

**Verdict:** `ALREADY_AUTHORIZED`  
**Example file:** `examples/02-x12-already-authorized.x12`  
**Model:** `gemini-3.1-flash-lite`  
**LLM calls:** 8 · **Tool calls:** 7 · **Duration:** 58.9 s  
**Run id:** `208890aa70d9` · **Created:** 2026-12-22T13:06:44.527033+00:00

## Tools used

`parse_message`, `check_eligibility`, `check_provider_network`, `get_prior_auth_policy` x2, `find_existing_authorization` x2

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
ISA*00*          *00*          *ZZ*NORTHSTARCLINIC*ZZ*APEXHEALTH     *270105*0900*^*00501*000000278*0*T*:~
GS*HI*NORTHSTARCLINIC*APEXHEALTH*20270105*0900*278*X*005010X217~
ST*278*0001*005010X217~
BHT*0007*13*PA-TRACE-8841*20270105*0900~
HL*1**20*1~
NM1*X3*2*APEX HEALTH PLAN*****PI*PAY7710~
HL*2*1*21*1~
NM1*1P*2*NORTHSTAR SPINE CLINIC*****XX*1234567893~
HL*3*2*22*1~
NM1*IL*1*CARTER*MORGAN****MI*MEM884210~
N3*742 EVERGREEN TERRACE~
N4*SEATTLE*WA*98101~
DMG*D8*19840615*F~
HL*4*3*EV*1~
TRN*1*PA-TRACE-8841*9123456789~
UM*HS*I*2*11:B~
HI*ABK:M5126~
HL*5*4*SS*0~
SV1*HC:72148**UN*1~
DTP*472*D8*20270115~
HL*6*4*SS*0~
SV1*HC:72158**UN*1~
DTP*472*D8*20270115~
SE*22*0001~
GE*1*278~
IEA*1*000000278~

</message>
```

### 3. Agent loop

Each turn below is one LLM call. Its full prompt was the system prompt plus every message above and every earlier assistant/tool turn - the history is never summarised or trimmed.

#### Step 1 - call `parse_message`

**Thought (from the model):** Parsing the raw X12 278 message to extract patient, provider, and service details.

**Tool arguments**

```json
{
  "raw_message": "ISA*00*          *00*          *ZZ*NORTHSTARCLINIC*ZZ*APEXHEALTH     *270105*0900*^*00501*000000278*0*T*:~\nGS*HI*NORTHSTARCLINIC*APEXHEALTH*20270105*0900*278*X*005010X217~\nST*278*0001*005010X217~\nBHT*0007*13*PA-TRACE-8841*20270105*0900~\nHL*1**20*1~\nNM1*X3*2*APEX HEALTH PLAN*****PI*PAY7710~\nHL*2*1*21*1~\nNM1*1P*2*NORTHSTAR SPINE CLINIC*****XX*1234567893~\nHL*3*2*22*1~\nNM1*IL*1*CARTER*MORGAN****MI*MEM884210~\nN3*742 EVERGREEN TERRACE~\nN4*SEATTLE*WA*98101~\nDMG*D8*19840615*F~\nHL*4*3*EV*1~\nTRN*1*PA-TRACE-8841*9123456789~\nUM*HS*I*2*11:B~\nHI*ABK:M5126~\nHL*5*4*SS*0~\nSV1*HC:72148**UN*1~\nDTP*472*D8*20270115~\nHL*6*4*SS*0~\nSV1*HC:72158**UN*1~\nDTP*472*D8*20270115~\nSE*22*0001~\nGE*1*278~\nIEA*1*000000278~"
}
```

**Tool result**

```json
{
  "format": "X12 278",
  "message_type": "278",
  "message_datetime": "2027-01-05T09:00:00",
  "control_id": "0001",
  "trace_id": "PA-TRACE-8841",
  "patient": {
    "name": "MORGAN CARTER",
    "dob": "1984-06-15",
    "sex": "F",
    "mrn": null
  },
  "member_id": "MEM884210",
  "payer_id": "PAY7710",
  "payer_name": "APEX HEALTH PLAN",
  "plan": {},
  "provider": {
    "npi": "1234567893",
    "name": "NORTHSTAR SPINE CLINIC"
  },
  "services": [
    {
      "code": "72148",
      "description": null,
      "coding_system": "HC",
      "date": "2027-01-15"
    },
    {
      "code": "72158",
      "description": null,
      "coding_system": "HC",
      "date": "2027-01-15"
    }
  ],
  "service_codes": [
    "72148",
    "72158"
  ],
  "service_date": "2027-01-15",
  "warnings": []
}
```

**Raw LLM reply** (finishes with the tool call above)

```json
{"thought": "Parsing the raw X12 278 message to extract patient, provider, and service details.", "tool_name": "parse_message", "tool_arguments": {"raw_message": "ISA*00*          *00*          *ZZ*NORTHSTARCLINIC*ZZ*APEXHEALTH     *270105*0900*^*00501*000000278*0*T*:~\nGS*HI*NORTHSTARCLINIC*APEXHEALTH*20270105*0900*278*X*005010X217~\nST*278*0001*005010X217~\nBHT*0007*13*PA-TRACE-8841*20270105*0900~\nHL*1**20*1~\nNM1*X3*2*APEX HEALTH PLAN*****PI*PAY7710~\nHL*2*1*21*1~\nNM1*1P*2*NORTHSTAR SPINE CLINIC*****XX*1234567893~\nHL*3*2*22*1~\nNM1*IL*1*CARTER*MORGAN****MI*MEM884210~\nN3*742 EVERGREEN TERRACE~\nN4*SEATTLE*WA*98101~\nDMG*D8*19840615*F~\nHL*4*3*EV*1~\nTRN*1*PA-TRACE-8841*9123456789~\nUM*HS*I*2*11:B~\nHI*ABK:M5126~\nHL*5*4*SS*0~\nSV1*HC:72148**UN*1~\nDTP*472*D8*20270115~\nHL*6*4*SS*0~\nSV1*HC:72158**UN*1~\nDTP*472*D8*20270115~\nSE*22*0001~\nGE*1*278~\nIEA*1*000000278~"}}
```

#### Step 2 - call `check_eligibility`

**Thought (from the model):** Checking eligibility for member MEM884210 on the service date 2027-01-15.

**Tool arguments**

```json
{
  "member_id": "MEM884210",
  "service_date": "2027-01-15"
}
```

**Tool result**

```json
{
  "member_id": "MEM884210",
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
{"thought": "Checking eligibility for member MEM884210 on the service date 2027-01-15.", "tool_name": "check_eligibility", "tool_arguments": {"member_id": "MEM884210", "service_date": "2027-01-15"}}
```

#### Step 3 - call `check_provider_network`

**Thought (from the model):** Checking if the provider is in-network for the payer.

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
{"thought": "Checking if the provider is in-network for the payer.", "tool_name": "check_provider_network", "tool_arguments": {"provider_npi": "1234567893", "payer_id": "PAY7710"}}
```

#### Step 4 - call `get_prior_auth_policy`

**Thought (from the model):** Checking prior authorization policy for service code 72148.

**Tool arguments**

```json
{
  "payer_id": "PAY7710",
  "service_code": "72148"
}
```

**Tool result**

```json
{
  "payer_id": "PAY7710",
  "service_code": "72148",
  "description": "MRI lumbar spine without contrast",
  "coding_system": "CPT",
  "covered": true,
  "prior_auth_required": true,
  "clinical_criteria": [
    "Low back pain for at least 6 weeks",
    "A documented trial of conservative care for at least 4 weeks",
    "No lumbar MRI in the previous 6 months"
  ],
  "required_documents": [
    "Signed order from the ordering provider",
    "Clinical notes describing symptoms and treatment to date"
  ],
  "turnaround_business_days": 3
}
```

**Raw LLM reply** (finishes with the tool call above)

```json
{"thought": "Checking prior authorization policy for service code 72148.", "tool_name": "get_prior_auth_policy", "tool_arguments": {"payer_id": "PAY7710", "service_code": "72148"}}
```

#### Step 5 - call `get_prior_auth_policy`

**Thought (from the model):** Checking prior authorization policy for service code 72158.

**Tool arguments**

```json
{
  "payer_id": "PAY7710",
  "service_code": "72158"
}
```

**Tool result**

```json
{
  "payer_id": "PAY7710",
  "service_code": "72158",
  "description": "MRI lumbar spine with and without contrast",
  "coding_system": "CPT",
  "covered": true,
  "prior_auth_required": true,
  "clinical_criteria": [
    "Low back pain for at least 6 weeks",
    "A documented trial of conservative care for at least 4 weeks",
    "Contrast is clinically necessary, or a prior non-contrast study was inconclusive"
  ],
  "required_documents": [
    "Signed order from the ordering provider",
    "Clinical notes describing symptoms, treatment to date and why contrast is needed"
  ],
  "turnaround_business_days": 3
}
```

**Raw LLM reply** (finishes with the tool call above)

```json
{"thought": "Checking prior authorization policy for service code 72158.", "tool_name": "get_prior_auth_policy", "tool_arguments": {"payer_id": "PAY7710", "service_code": "72158"}}
```

#### Step 6 - call `find_existing_authorization`

**Thought (from the model):** Checking if there is an existing authorization for service code 72148.

**Tool arguments**

```json
{
  "member_id": "MEM884210",
  "service_code": "72148",
  "service_date": "2027-01-15"
}
```

**Tool result**

```json
{
  "found": true,
  "authorization": {
    "authorization_number": "AUTH-PA-10042",
    "member_id": "MEM884210",
    "service_code": "72148",
    "status": "APPROVED",
    "valid_from": "2026-12-01",
    "valid_through": "2027-03-01"
  },
  "service_date": "2027-01-15"
}
```

**Raw LLM reply** (finishes with the tool call above)

```json
{"thought": "Checking if there is an existing authorization for service code 72148.", "tool_name": "find_existing_authorization", "tool_arguments": {"member_id": "MEM884210", "service_code": "72148", "service_date": "2027-01-15"}}
```

#### Step 7 - call `find_existing_authorization`

**Thought (from the model):** Checking if there is an existing authorization for service code 72158.

**Tool arguments**

```json
{
  "member_id": "MEM884210",
  "service_code": "72158",
  "service_date": "2027-01-15"
}
```

**Tool result**

```json
{
  "found": true,
  "authorization": {
    "authorization_number": "AUTH-PA-10043",
    "member_id": "MEM884210",
    "service_code": "72158",
    "status": "APPROVED",
    "valid_from": "2026-12-01",
    "valid_through": "2027-03-01"
  },
  "service_date": "2027-01-15"
}
```

**Raw LLM reply** (finishes with the tool call above)

```json
{"thought": "Checking if there is an existing authorization for service code 72158.", "tool_name": "find_existing_authorization", "tool_arguments": {"member_id": "MEM884210", "service_code": "72158", "service_date": "2027-01-15"}}
```

### 4. Final LLM reply

**Thought:** All services are covered, the provider is in-network, and both services already have active authorizations on file.

**Verdict:** `ALREADY_AUTHORIZED`

```json
{"thought": "All services are covered, the provider is in-network, and both services already have active authorizations on file.", "verdict": "ALREADY_AUTHORIZED", "answer": "The patient, Morgan Carter (MEM884210), has active coverage with Apex Choice PPO. The provider, Northstar Spine Clinic, is in-network. Both requested services, 72148 (MRI lumbar spine without contrast) and 72158 (MRI lumbar spine with and without contrast), require prior authorization but already have active approvals on file. Service 72148 is authorized under AUTH-PA-10042, and service 72158 is authorized under AUTH-PA-10043. Both authorizations are valid through 2027-03-01. No further action is required."}
```

### 5. Answer shown to the user

The patient, Morgan Carter (MEM884210), has active coverage with Apex Choice PPO. The provider, Northstar Spine Clinic, is in-network. Both requested services, 72148 (MRI lumbar spine without contrast) and 72158 (MRI lumbar spine with and without contrast), require prior authorization but already have active approvals on file. Service 72148 is authorized under AUTH-PA-10042, and service 72158 is authorized under AUTH-PA-10043. Both authorizations are valid through 2027-03-01. No further action is required.

[Full structured run record](runs/x12-authorized.json) - includes the complete transcript, timings and arguments.
