# Round 2 submission checklist

This is a progress record. Local test results do not establish live deployment or complete compliance.

| Requirement | Implementation and evidence | Status / pending |
|---|---|---|
| M1 accounts and profile | Auth and profile routes in commerce_api/main.py; existing cart isolation and profile tests in tests/ | Partial. Live account flow and isolation require independent verification. |
| M2 commerce | Search, menu, cart and order routes in commerce_api/main.py; services in commerce_api/; catalogue JSON in data/ | Partial. Functional status progression has local regression coverage. Verify live filters and lifecycle. |
| M3 MCP | mcp_server/server.py exposes Streamable HTTP /mcp and typed tools; local evaluation exercises MCP | Partial. External MCP client acceptance and authentication checks remain pending. |
| M4 Genie | agent/genie.py and agent/grounded.py implement chat and grounded follow-ups | Partial. Five focused intent and cuisine tests passed locally. Live model walkthrough remains pending. |
| M5 guardrails | commerce_api/safety.py and order and cart services contain checks | Partial. No independent security validation is claimed. |
| M6 evaluations | evals/run_intents.py and evals/results.json | Partial. 36/39 successful, zero recorded violations, zero paid model calls. One adversarial intent excluded; strict matches remain unavailable for some requests. |
| Engineering | README, architecture and deployment notes; frontend build | Partial. Local production build passed. Deployment and public repository checks pending. |
| Evaluation token contract | POST /api/eval/token | Missing and not verified. Required before claiming full compliance. |
| G1 streaming and tool trace | Frontend chat and tool activity | Partial. Verify streaming on the deployed link. |
| G2 preference memory | Food profiles and order records exist | Not verified as preference memory. |
| G3 tracking | Order tracking and simulated statuses | Partial. Live push updates not verified. |
| Bonus | No bonus feature claimed | Not verified. |

## Evidence

- tests/test_intent_cuisine_followups.py: 5 passed.
- Frontend production build: passed.
- evals/results.json: 36/39, 2.67 average tool calls, approximately 494 ms average latency in the recorded local run. The runner excludes one adversarial intent and disables paid model fallback.
- Previous functional regression work covered simulated status persistence. This does not verify external delivery updates.

## Before submission

- Implement and verify the required evaluation-token contract.
- Resolve or clearly explain remaining evaluation failures and missing catalogue metadata.
- Verify the live frontend, API and MCP endpoints with synthetic data.
- Complete independent authentication, confirmation and guardrail validation.
- Confirm the public GitHub repository and submission link.
- Record the actual live results and walkthrough limitations.

