# LinkedIn post draft

Use the YouTube thumbnail for the link preview, and put the demo link in the post.

---

Prior authorization starts with a short checklist — and a lot of manual lookups.

Is the member's coverage active on the date of service? Does this code need prior authorization, and what documents does the payer want? Is the provider in-network? Is there already an authorization on file?

PreAuth Pilot is a small Chrome side-panel agent I built that answers those questions from an HL7 v2 or X12 278 message — and shows every step of the evidence.

Paste a message. The agent calls five custom tools in a loop: parse_message, check_eligibility, get_prior_auth_policy, check_provider_network and find_existing_authorization. Every turn receives the full transcript so far. Every reply is a thought plus a tool call, or a final verdict. The panel shows the arguments, the results and the errors — not just the answer.

▶️ 2:42 demo: https://youtu.be/U5tinfvR7lM
🔗 Code, tests and recorded traces: https://github.com/vinodkakumani/preauth-copilot

An agentic tool demo: take a messy message, use real tools to get the facts, then make the decision explainable.

#THESCHOOLOFAI #EAG4 #AgenticAI #AIAgents #HealthcareAI #ChromeExtension #OpenSource

---

Optional first comment: “The repo includes five live recorded runs — including an expired authorization, a two-service-line X12 278, and the unknown-member error path. Every call and result is in the trace.”
