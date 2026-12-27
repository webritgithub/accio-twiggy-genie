# Architecture

## Components

The React application calls the FastAPI commerce service. Browser origins include the two local Vite origins and the configured `FRONTEND_ORIGIN` when supplied. The `/chat` route invokes Genie, which connects to the MCP server over Streamable HTTP. MCP tools call the commerce endpoints on the same FastAPI service. The commerce service reads the supplied JSON catalogue and persists application data in PostgreSQL.

```mermaid
flowchart LR
    UI[React frontend] -->|POST /chat| Chat[FastAPI /chat route]
    Chat --> Genie[Genie orchestration]
    Genie -->|Streamable HTTP /mcp| MCP[MCP server]
    MCP -->|Commerce requests| API[FastAPI commerce endpoints]
    UI -->|Account and checkout requests| API
    API --> DB[(PostgreSQL)]
    API --> Data[JSON restaurant and dish catalogue]
    Genie -->|Model-dependent requests| Model[Groq]
```

The local defaults use ports 8000 for FastAPI and 8001 for MCP. The Render startup script runs both processes in the same web service. MCP listens on loopback, and the public FastAPI service does not currently expose a `/mcp` route.

## Deployment Architecture

The application is deployed using Render for the frontend and backend, with Neon PostgreSQL providing persistent database storage.

- **Frontend:** React application hosted on Render.
- **Backend:** FastAPI commerce service hosted on Render.
- **MCP:** Runs as an internal process alongside FastAPI in the backend service.
- **Database:** Neon PostgreSQL, accessed through the configured `DATABASE_URL`.

The backend startup script launches FastAPI and the MCP server together. MCP listens on loopback and communicates with Genie through Streamable HTTP. It is not exposed as a separate public service.

The frontend communicates with the backend using the configured `VITE_API_BASE_URL`. Browser requests are restricted through the configured frontend origin.

## Authentication flow

The frontend submits login credentials to `POST /auth/login`. The API calls `login_user` and returns a token response. The frontend includes the bearer token with protected requests. Genie passes the user's token to MCP, which uses it for commerce requests.

```mermaid
sequenceDiagram
    participant U as User
    participant F as React frontend
    participant A as FastAPI
    participant G as Genie
    participant M as MCP server
    U->>F: Sign in
    F->>A: POST /auth/login
    A->>A: login_user returns token
    A-->>F: Token response
    F->>A: POST /chat with bearer token
    A->>G: Invoke Genie with user token
    G->>M: MCP request with bearer token
    M->>A: Protected commerce request with bearer token
    A-->>M: Commerce result
    M-->>G: Tool result
    G-->>A: Chat response
    A-->>F: Response and tool activity
```

## Data

PostgreSQL stores `auth_users`, `auth_tokens`, `profiles`, `carts`, `conversations`, `messages`, `previews`, `orders` and `cart_change_previews`. Profiles, carts, conversations, previews and orders are associated with individual users.

Each Python process opens its own Psycopg 3 connection pool against the shared `DATABASE_URL`. The API initializes the schema from `commerce_api/sql/001_initial.sql` at startup. User-scoped commerce transactions use PostgreSQL advisory locks to coordinate changes. JSON payloads are stored in text columns, and message sequence numbers preserve ordering.

The restaurant and dish catalogue is loaded from `data/restaurants.json` and `data/dishes.json`. Evaluation intents are in `data/intents.json`. The order simulator advances recorded status as orders are tracked.

## Discovery and menu

Search accepts location, cuisine, diet and other filters. Menu requests return catalogue dishes and their recorded prices. Genie uses tool results to ground recommendations and follow-up references. ETA estimates depend on available preparation and location data. Missing inputs can make ETA unavailable.

## Cart and checkout

```mermaid
sequenceDiagram
    participant U as User
    participant F as React frontend
    participant A as FastAPI / Genie
    participant M as MCP server
    U->>F: Request a dish
    F->>A: POST /chat
    A->>M: Search restaurants and get menu
    M->>A: Commerce search and menu requests
    A-->>M: Catalogue results
    M-->>A: Tool results
    A->>M: Add item and view cart
    M->>A: Commerce cart requests
    A-->>M: Cart result
    M-->>A: Tool result
    A->>M: Preview order
    M->>A: POST /orders/preview
    A-->>M: Order preview
    M-->>A: Preview result
    A-->>F: Preview in chat response
    U->>F: Review and explicitly confirm
    F->>A: POST /orders/confirm
    A-->>F: Confirmation recorded
    F->>A: POST /orders/place
    A-->>F: Order result
```

Cart changes have their own preview flow. Genie can request `preview_cart_change` through MCP. The frontend can confirm or cancel the proposed change through `/cart/confirm-change` or `/cart/cancel-change`.

Order preview creates a preview without placing an order. The frontend displays the preview and delivery address. When the user confirms, the frontend records confirmation through `/orders/confirm` and then requests placement through `/orders/place`. MCP also exposes `place_order` for a confirmed preview.

## Migration

The one-time `scripts/migrate_sqlite_to_postgres.py` utility reads SQLite, creates a backup and copies records into an empty PostgreSQL destination in one transaction. The migration copied and verified 206 existing records across nine PostgreSQL tables. The application uses PostgreSQL for normal operation; the SQLite source is not a runtime dependency.

## Lifecycle and guardrails

Recorded order statuses follow PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY and DELIVERED. These are simulated statuses, with cancellation available for eligible orders.

The commerce layer checks dietary restrictions, including Jain preferences, and checks allergens against the dish metadata. Missing verification cannot establish allergy suitability. Cart safety checks also compare the total with the saved budget. Previews over ₹2,000 require an additional high-value acknowledgement during confirmation.

Restaurant and menu text is catalogue data. Genie uses actual tool results to ground factual recommendations.

