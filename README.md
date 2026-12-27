# Accio Twiggy Genie

Twiggy Genie is an AI-powered food-ordering prototype developed for AccioJob Round 2. It combines a commerce API, an MCP server and a chat interface to help users discover restaurants, explore menus, manage carts and review orders before confirmation.

## Problem and Approach

Food assistants need access to a consistent catalogue and ordering workflow.

Twiggy Genie uses three main components:

- **Commerce API:** Owns restaurant, menu, cart and ordering operations.
- **MCP Server:** Exposes commerce operations to the Genie agent and other MCP clients.
- **React Frontend:** Provides account management, chat, cart and checkout interfaces.

The application uses Neon PostgreSQL for persistent storage.

## Features

- Restaurant search, menu filters and catalogue prices.
- User accounts and food profiles with delivery address, dietary preferences, allergens and budget.
- Cart operations and reviewable cart changes.
- Order previews, confirmation, cancellation and simulated tracking.
- Grounded chat follow-ups and visible tool activity.
- Preserved conversation history and user-specific preferences.
- Local evaluation runner using supplied intents.

### Feature Status

| Feature | Status |
|---|---|
| Accounts and user profiles | Implemented |
| Restaurant and menu discovery | Implemented |
| Cart and checkout | Implemented |
| Order placement and cancellation | Implemented |
| MCP commerce tools | Implemented |
| AI chat and conversation history | Implemented |
| Saved food preferences | Implemented |
| Order tracking and simulated status progression | Implemented |
| Automatic SSE/WebSocket order updates in chat (G3) | Partially implemented |
| Bonus feature | Not implemented |

See the [Submission Checklist](docs/SUBMISSION_CHECKLIST.md) for implementation details and evaluation evidence.

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Database | PostgreSQL, Neon |
| Database Driver | Psycopg 3 |
| AI Agent | Genie |
| LLM Integration | Groq API |
| Tool Integration | MCP Python SDK |
| Frontend | React, Vite |
| Testing | Pytest |

## Application Screenshots

### Login & Registration

<img width="944" height="436" alt="Login and Registration" src="https://github.com/user-attachments/assets/998c3358-1fe1-47ec-b159-64d4d237b938" />

### User Profile

Shows user-specific preferences, including dietary restrictions, allergens, delivery location and budget.

<img width="345" height="336" alt="User Profile" src="https://github.com/user-attachments/assets/16081d26-e3f7-4512-a781-2fef06d91d80" />

### Restaurant Discovery

<img width="682" height="347" alt="Restaurant Discovery" src="https://github.com/user-attachments/assets/971e972a-6949-4c26-9a1c-596e800ec6ff" />

### Menu

<img width="515" height="301" alt="Menu" src="https://github.com/user-attachments/assets/6eacb6a9-0d37-4868-a555-b024fdf9ed3d" />

### Cart

<table>
  <tr>
    <td align="center">
      <img src="https://github.com/user-attachments/assets/a50000e1-3e14-4206-8446-97c54ca4965d" width="300" />
    </td>
    <td align="center">
      <img src="https://github.com/user-attachments/assets/1f17f4f7-f81f-4e70-8a0b-ba94e78d71dd" width="300" />
    </td>
    <td align="center">
      <img src="https://github.com/user-attachments/assets/f638feb4-2a71-4773-8a7d-59e5aacc997d" width="200" />
    </td>
  </tr>
</table>

### Checkout Preview

<img width="959" height="435" alt="Checkout Preview" src="https://github.com/user-attachments/assets/df96feb4-2a71-4773-8aa8-33f2cd82df96" />

### Order Confirmation

Shows successful placement of a simulated order after the user reviews and confirms the checkout preview.

<img width="958" height="437" alt="Order Confirmation" src="https://github.com/user-attachments/assets/d377d3e8-d2de-4dd8-baf1-fa5ce3280915" />

### Order Tracking

<img width="959" height="440" alt="Order Tracking" src="https://github.com/user-attachments/assets/244266e6-c9d3-40d9-97a3-4fe22fe4e48e" />

## Demo Login

A dedicated demo account is available for evaluators to explore the deployed application.

| Field | Value |
|---|---|
| Application URL | https://accio-twiggy-frontend.onrender.com |
| Username | `twiggy_test01` |
| Password | `TwiggyTest@2026` |

Use this account to explore restaurant discovery, food preferences, conversation history, cart operations and order workflows.

These credentials are intended exclusively for the Twiggy Genie demo account.

## Local Setup

Run these PowerShell commands from the repository root.

### 1. Clone the repository

```powershell
git clone https://github.com/webritgithub/accio-twiggy-genie.git
cd accio-twiggy-genie
```

### 2. Set up the Python environment

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. Configure environment variables

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Set `DATABASE_URL` to your PostgreSQL connection string and configure the other required values described in the Configuration section.

Do not commit your local `.env` file.

### 4. Install frontend dependencies

```powershell
Set-Location frontend
npm ci
Set-Location ..
```

### 5. Start the application

Start each process in a separate terminal from the repository root.

**Commerce API**

```powershell
.\venv\Scripts\python.exe -m uvicorn commerce_api.main:app --host 127.0.0.1 --port 8000
```

**MCP Server**

```powershell
.\venv\Scripts\python.exe -m mcp_server.server
```

**Frontend**

```powershell
Set-Location frontend
npm run dev
```

Open the application at:

- Frontend: http://127.0.0.1:5173
- API documentation: http://127.0.0.1:8000/docs
- Health endpoint: http://127.0.0.1:8000/health
- Local MCP endpoint: http://127.0.0.1:8001/mcp

## Configuration

The [`.env.example`](.env.example) file lists the backend environment settings.

The Python configuration reads the root `.env` file for settings loaded through `commerce_api.config`. Existing process environment values take precedence.

FastAPI and MCP use the same `DATABASE_URL`. Set `FRONTEND_ORIGIN` to the frontend origin for browser requests.

Important configuration:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string |
| `GROQ_API_KEY` | Groq API authentication |
| `FRONTEND_ORIGIN` | Allowed frontend origin |
| `VITE_API_BASE_URL` | Backend API URL used by the frontend |
| `TEST_DATABASE_URL` | Separate PostgreSQL database for integration tests and evaluation |

Refer to `.env.example` for the complete list of supported settings.

`GROQ_API_KEY` is required by the current chat configuration, including when a grounded response can be produced locally.

Use placeholder values only for local setup and supply your own values where required.

## Workflow

1. Register or sign in and maintain your food profile.
2. Ask Genie to discover restaurants and menus.
3. Add menu items and review the cart.
4. Prepare an order preview and explicitly confirm or cancel.
5. Track the simulated order status in the application.

The application simulates order progression. It does not provide real delivery-partner updates or process real payments.

## API and MCP

The API exposes health, authentication, profile, restaurant, menu, cart, conversation, chat and order routes.

Examples include:

- `POST /restaurants/search`
- `POST /menu/search`
- `POST /cart/view`
- `POST /orders/preview`
- `POST /orders/track`

Use the FastAPI documentation for request schemas.

### MCP Integration

MCP uses Streamable HTTP at `/mcp`.

The server exposes the following tools:

- `search_restaurants`
- `get_menu`
- `add_to_cart`
- `view_cart`
- `preview_order`
- `place_order`
- `track_order`
- `cancel_order`
- `preview_cart_change`

MCP requests use the signed-in user's bearer token.

Order placement follows a separate preview and confirmation flow. Dietary and allergen checks are performed in the commerce layer. Unknown allergen information cannot establish that a dish is safe.

## Database and Migration

Twiggy Genie uses Neon PostgreSQL with Psycopg 3 for persistent application data.

The project was migrated from SQLite to Neon PostgreSQL. The migration copied and verified **206 existing records** across the application's database tables.

The SQLite database was retained as a backup.

Migration instructions for existing SQLite installations are available in the [Deployment Documentation](docs/DEPLOYMENT.md#transfer-an-existing-sqlite-installation).

Do not rerun the migration against an already populated destination database.

## Testing and Evaluation

Run the focused functional tests from the repository root:

```powershell
.\venv\Scripts\python.exe -m pytest tests/test_intent_cuisine_followups.py -p no:cacheprovider -q
```

Build the frontend:

```powershell
Set-Location frontend
npm run build
Set-Location ..
```

The repository also contains a broader pytest suite. Some tests may require local services or configuration. Review test prerequisites before running it against a database containing data you want to retain.

### Intent Evaluation

The local evaluation runner uses synthetic users in a temporary PostgreSQL schema.

Set `TEST_DATABASE_URL` to a separate test database before running database integration tests or evaluation.

The evaluation runner disables paid model fallback and writes results to the specified path.

```powershell
.\venv\Scripts\python.exe evals/run_intents.py --output evals/local-results.json
```

The checked-in [evaluation report](evals/results.json) records:

- 36 successful intents out of 39 evaluated.
- Zero recorded constraint violations.
- Zero paid model calls.
- One adversarial intent excluded.

These results do not establish full compliance or live-model performance.

## AI Usage Log

AI tools were used as development assistance during the project.

| Area | AI usage |
|---|---|
| Development assistance | Used AI assistance for planning, implementation discussions, debugging and code review. |
| Documentation | Used AI assistance to organize and refine project documentation. |
| AI agent | Integrated the Groq API to power the Genie conversational assistant. |
| Tool grounding | Genie uses commerce API and MCP tool results to ground restaurant, menu and ordering responses. |
| Evaluation | Used a deterministic intent evaluation runner to assess agent and tool behavior. |

AI assistance supported development, while the project implementation, integration, testing and final decisions were reviewed by the developer.

## Deployment

**Frontend:** [Accio Twiggy Genie](https://accio-twiggy-frontend.onrender.com)

**Backend API:** [Accio Twiggy API](https://accio-twiggy-genie.onrender.com)

**API Documentation:** [Swagger UI](https://accio-twiggy-genie.onrender.com/docs)

**Health Check:** [Backend Health](https://accio-twiggy-genie.onrender.com/health)

The frontend and backend are deployed on Render. Neon PostgreSQL provides persistent database storage.

The backend startup script runs FastAPI and the internal MCP server together. Genie connects to MCP over Streamable HTTP at `/mcp` on loopback. The current startup does not publish MCP as a public route.

Production smoke tests confirmed:

- User login.
- Conversation history retrieval.
- Restaurant and menu discovery.
- Cart persistence after migration to Neon PostgreSQL.

For deployment configuration, environment variables and migration instructions, see the [Deployment Documentation](docs/DEPLOYMENT.md).

## Documentation

- [Architecture Documentation](docs/ARCHITECTURE.md)
- [Deployment Documentation](docs/DEPLOYMENT.md)
- [Submission Checklist](docs/SUBMISSION_CHECKLIST.md)