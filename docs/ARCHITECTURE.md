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
    API -->|Psycopg pool| DB[(PostgreSQL)]
    MCP -->|Token lookup via Psycopg pool| DB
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

The frontend submits login credentials to `POST /auth/login`. The API calls `login_user` and returns a token response. The frontend includes the bearer token with protected requests. Genie passes the user's token to MCP. MCP resolves the token through the shared authentication module and forwards it to FastAPI for commerce requests.

```mermaid
sequenceDiagram
    participant U as User
    participant F as React frontend
    participant A as FastAPI
    participant G as Genie
    participant M as MCP server
    participant DB as PostgreSQL
    U->>F: Sign in
    F->>A: POST /auth/login
    A->>A: login_user returns token
    A-->>F: Token response
    F->>A: POST /chat with bearer token
    A->>G: Invoke Genie with user token
    G->>M: MCP request with bearer token
    M->>DB: Look up token via shared auth module
    DB-->>M: Token lookup result
    M->>A: Protected commerce request with bearer token
    A-->>M: Commerce result
    M-->>G: Tool result
    G-->>A: Chat response
    A-->>F: Response and tool activity
```

## Data Model

The schema in `commerce_api/sql/001_initial.sql` defines nine PostgreSQL tables. The diagram shows declared foreign keys. A relationship absent from the diagram has no foreign-key constraint in this schema.

```mermaid
erDiagram
    auth_users ||--o{ auth_tokens : "has (cascade delete)"
    profiles ||--o{ conversations : "has (cascade delete)"
    conversations ||--o{ messages : "contains (cascade delete)"
    profiles ||--o{ previews : "has"
    profiles ||--o{ orders : "has"
    profiles ||--o{ cart_change_previews : "has"

    auth_users {
        text user_id PK
        text password_hash
        text password_salt
        text created_at
    }
    auth_tokens {
        text token_hash PK
        text user_id FK
        text expires_at
        text created_at
    }
    profiles {
        text user_id PK
        text data
        text created_at
        text updated_at
    }
    carts {
        text user_id PK
        text data
        text created_at
        text updated_at
    }
    conversations {
        text conversation_id PK
        text user_id FK
        text title
        text created_at
        text updated_at
    }
    messages {
        bigint sequence_no UK
        text message_id PK
        text conversation_id FK
        text role
        text content
        text tool_calls
        text created_at
    }
    previews {
        text preview_id PK
        text user_id FK
        text status
        text data
        text created_at
    }
    orders {
        text order_id PK
        text user_id FK
        text preview_id UK
        text status
        text data
        text created_at
    }
    cart_change_previews {
        text preview_id PK
        text user_id FK
        text status
        text data
        text created_at
        text expires_at
    }
```

| Table | Purpose |
| --- | --- |
| `auth_users` | Stores account identifiers and password hash and salt fields. |
| `auth_tokens` | Stores token hashes, associated account IDs and expiry times. |
| `profiles` | Stores the user's food profile as a serialized JSON payload. |
| `carts` | Stores one cart payload per user ID. |
| `conversations` | Stores conversation ownership, title and timestamps. |
| `messages` | Stores conversation messages, roles, optional content and tool calls. |
| `previews` | Stores order preview state and payloads. |
| `orders` | Stores order state, preview ID and order payloads. |
| `cart_change_previews` | Stores proposed cart changes, their status and expiry. |

### Relationships and constraints

Primary keys are non-null. The schema also declares required fields with `NOT NULL`. The defaulted `created_at` fields in accounts, tokens, profiles, carts, previews and orders, and the defaulted `updated_at` fields in profiles and carts, are nullable text columns with a UTC text expression as their default. Conversation timestamps and message and cart-change-preview creation times have no SQL default and are required, as is cart-change expiry. Conversation titles default to `New chat`. Message content and tool calls are nullable. Message sequence numbers are generated by default as identity values and are unique.

- `auth_tokens.user_id` references `auth_users.user_id` with cascading deletion. Conversations reference profiles, and messages reference conversations, also with cascading deletion.
- Order previews, orders and cart-change previews reference profiles. These foreign keys have no cascading delete action in the schema.
- `carts.user_id` is a primary key without a declared foreign key. The schema also has no foreign key between accounts and profiles. Order `preview_id` is unique through an index, but does not reference `previews` through a foreign key.
- The schema indexes token, preview, order and cart-change-preview user IDs. It indexes conversations by user and descending update time, and messages by conversation and creation time.
- Message `sequence_no` is a unique identity column used to preserve ordering when timestamps tie. The unique `idx_orders_preview_id` index permits at most one order per preview ID.
- Timestamps are stored as text. Several creation and update fields default to the current UTC time expressed as text. JSON payloads are serialized into text columns.

FastAPI and MCP each lazily open a process-local Psycopg 3 pool against the same `DATABASE_URL`. MCP uses the shared authentication module for token lookups directly in PostgreSQL. Its commerce tool operations call FastAPI over HTTP. FastAPI initializes the schema from `commerce_api/sql/001_initial.sql` at startup. User-scoped commerce transactions use PostgreSQL advisory locks to coordinate participating changes.

The restaurant and dish catalogue is loaded from `data/restaurants.json` and `data/dishes.json`. Evaluation intents are in `data/intents.json`.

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

Recorded order statuses follow PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY and DELIVERED. The simulator advances and persists status when an order is queried. These are simulated statuses, with cancellation available for eligible orders. The app does not push automatic SSE or WebSocket chat or tracking updates. MCP's Streamable HTTP transport is a separate protocol mechanism.

The commerce layer checks dietary restrictions, including Jain preferences, and checks allergens against the dish metadata. Missing verification cannot establish allergy suitability. Cart safety checks also compare the total with the saved budget. Previews over ₹2,000 require an additional high-value acknowledgement during confirmation.

Restaurant and menu text is catalogue data. Genie uses actual tool results to ground factual recommendations.


## Design Trade-offs

### PostgreSQL on Neon

The production deployment uses Neon PostgreSQL with Psycopg 3 pools. This gives the backend and internal MCP process a shared database independent of the Render service filesystem. SQLite supports concurrent readers, and write-ahead logging can allow readers alongside a writer, but writes to a database file are serialized. PostgreSQL uses MVCC and can process concurrent transactions on different rows, subject to locking and isolation. The application coordinates participating operations for the same user with advisory transaction locks. Neon provides persistence independent of the application filesystem, with a network dependency, connection limits and separate service operations.

### JSON payloads

Profiles, carts, previews and orders retain serialized JSON in text columns. This keeps evolving application payloads compatible with the existing service interfaces and migrated records. The trade-off is that PostgreSQL cannot enforce field-level constraints or efficiently query those fields as ordinary relational columns without additional work.

### Catalogue files

Restaurants and dishes are loaded from version-controlled JSON files. This makes the supplied dataset easy to review, deploy and reproduce alongside evaluation intents. Catalogue updates require changing the files and redeploying, and the catalogue is not a live restaurant inventory.

### Internal MCP process

The Render startup script runs MCP alongside FastAPI on loopback. Genie uses the same tool interface as an MCP client, while MCP calls the commerce API over HTTP and uses its own pool to look up tokens in the shared PostgreSQL database. Co-location simplifies the prototype's process and data setup. Both processes share a deployment lifecycle, and the current setup does not expose a public MCP endpoint to external clients.

### Preview before placement

Order preview and explicit confirmation are separate from placement. The frontend shows the proposed order and address, records confirmation through `/orders/confirm` and then calls `/orders/place`. This gives the user a chance to review the order and lets commerce code validate the workflow. It requires additional requests and the user may need a new preview after changes.

### Genie and deterministic commerce

Genie combines grounded follow-up handling with model-dependent requests to Groq. MCP tool results provide catalogue facts, while commerce services handle cart calculations and ordering rules. This supports natural-language interaction with repeatable operations. Model-dependent turns add latency and provider limits, and deterministic handling cannot resolve every ambiguous request.
