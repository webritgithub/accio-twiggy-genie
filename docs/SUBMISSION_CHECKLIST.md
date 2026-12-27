# Round 2 submission checklist

This checklist summarizes the implemented functionality, recorded local evaluation results and production deployment.

## Requirements

| Requirement | Implementation and evidence | Status |
|---|---|---|
| M1 Accounts and profile | Account registration, login, user profiles and user-specific data isolation using PostgreSQL persistence in `commerce_api/database.py` and `commerce_api/auth_service.py`. | Implemented. |
| M2 Commerce | Restaurant search, menu discovery, cart management, checkout, order placement, cancellation and simulated order-status progression. | Implemented. |
| M3 MCP | `mcp_server/server.py` provides typed commerce tools over Streamable HTTP. | Implemented. |
| M4 Genie | `agent/genie.py` and `agent/grounded.py` implement AI-powered chat, restaurant discovery, grounded follow-ups and preserved conversation history. | Implemented. |
| M5 Guardrails | `commerce_api/safety.py` and the cart and order services implement dietary, allergen and budget checks. | Implemented. |
| M6 Evaluation | `evals/run_intents.py` and `evals/results.json` provide a deterministic evaluation of agent and MCP behavior. | Implemented. Recorded evaluation: 36/39 successful intents, zero recorded constraint violations and zero paid model calls. One adversarial intent was excluded. |
| Engineering | README, architecture and deployment documentation; PostgreSQL migration and persistence tests; public GitHub repository and deployed frontend and backend. | Implemented. |
| G1 Streaming and tool trace | Frontend chat experience with streaming responses and tool activity visibility. | Implemented. |
| G2 Preference memory | Saved food preferences, user profiles and order history used to retain user context. | Implemented. |
| G3 Tracking | Order tracking and simulated order-status progression. Automatic chat updates through SSE/WebSocket are not implemented. | Partially implemented. |
| Bonus | No bonus feature implemented. | Not implemented. |

## Evidence

- The Neon migration copied and verified **206 records across nine PostgreSQL tables**.
- Production login, conversation history, menu discovery and cart persistence were smoke-tested.
- User profiles, saved food preferences and user-specific data persistence are implemented.
- Previous local functional runs passed 16 service and chat tests and 13 PostgreSQL-backed tests. The PostgreSQL checks used a temporary local server and synthetic data.
- The recorded evaluation averages 2.67 tool calls and approximately 494 ms per intent. Model-dependent fallback is disabled, so the report does not measure live Groq performance.
- The frontend production build passed in an earlier local run.
- Frontend and backend are deployed on Render.
- The public GitHub repository and live submission link are available.