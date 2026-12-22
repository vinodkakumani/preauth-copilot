# Example messages

All patient, member and payer data here is synthetic. No PHI.

| File | What it is | Expected outcome |
|---|---|---|
| `01-hl7-ready-to-submit.hl7` | HL7 v2 ADT^A01 with PR1 knee MRI `73721` | `READY_TO_SUBMIT` |
| `02-x12-already-authorized.x12` | X12 278 request, lumbar MRIs `72148` + `72158` | `ALREADY_AUTHORIZED` |
| `03-hl7-inactive-coverage.hl7` | HL7 ADT, member `MEM660501`, coverage ended 2026-09-30 | `NOT_ELIGIBLE` |
| `04-hl7-unknown-member.hl7` | HL7 ADT, member `MEM000000` not in the payer data | `NEEDS_REVIEW` (tool error path) |
| `05-hl7-no-prior-auth-needed.hl7` | HL7 ADT, office visit `99213` | `NO_PRIOR_AUTH_NEEDED` |

The HL7 files use newline-separated segments (the parser also accepts the
standard carriage-return form). Fields used by the parser:

- `MSH-7` timestamp, `MSH-9` message type, `MSH-10` control ID
- `PID-3` MRN, `PID-5` name, `PID-7` DOB, `PID-8` sex
- `PV1-7` attending provider (XCN: NPI^family^given)
- `IN1-2` plan, `IN1-3` payer, `IN1-4` payer name, `IN1-12/13` plan dates,
  `IN1-15` plan type, `IN1-36` policy number, `IN1-49` insured's ID number (member ID)
- `PR1-2` coding method, `PR1-3` procedure code (code^description^system), `PR1-5` procedure date

The X12 278 fixture is adapted from the MIT-licensed
[EdiPrism CMS-0057-F X12 278 samples](https://github.com/EdiPrism/cms-0057-f-x12-278-fhir-pas-samples)
(`cms-0057-f-prior-auth/01_x12_278_request_submit.x12`). We moved its dates
to 2027 and use it with our own synthetic member/provider/payer data. See
`THIRD_PARTY_NOTICES.md`.

You can load these from the extension's **Load example** menu; the server
serves them from `/api/examples`.
