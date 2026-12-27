# Accio Twiggy Genie

Twiggy Genie is a food-ordering prototype for AccioJob Round 2. It combines a commerce API, an MCP server and a chat interface so a user can discover restaurants, inspect menus, manage a cart and review an order before confirming.

## Problem and approach

Food assistants need access to a consistent catalogue and ordering workflow. The commerce API owns the catalogue and ordering operations. The MCP server exposes those operations to the Genie agent and other MCP clients. The React interface provides account, chat, cart and checkout views.

## Features

- Restaurant search, menu filters and catalogue prices
- Accounts and food profiles with address, diet, allergens and budget
- Cart operations and reviewable cart changes
- Order previews, confirmation, cancellation and simulated tracking
- Grounded chat follow-ups and visible tool activity
- Local evaluation runner using supplied intents

The prototype has limitations. See the [submission checklist](docs/SUBMISSION_CHECKLIST.md) for verified results and gaps.

## Stack

Python, FastAPI, PostgreSQL, the MCP Python SDK, React and Vite. Groq handles model-dependent requests in the chat agent.

## Application Screenshots

### Login & Registration
<img width="944" height="436" alt="image" src="https://github.com/user-attachments/assets/998c3358-1fe1-47ec-b159-64d4d237b938" />

### User Profile
Shows user-specific preferences, including dietary restrictions, allergens, delivery location, and budget.
<img width="345" height="336" alt="image" src="https://github.com/user-attachments/assets/16081d26-e3f7-4512-a781-2fef06d91d80" />

### Restaurant Discovery
<img width="682" height="347" alt="image" src="https://github.com/user-attachments/assets/971e972a-6949-4c26-9a1c-596e800ec6ff" />

### Menu
<img width="515" height="301" alt="image" src="https://github.com/user-attachments/assets/6eacb6a9-0d37-4868-a555-b024fdf9ed3d" />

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
<img width="959" height="435" alt="image" src="https://github.com/user-attachments/assets/ad5b0a53-1fe6-4638-9aa8-33f2cd82df96" />

### Order Confirmation
Shows successful placement of a simulated order after the user reviews and confirms the checkout preview.
<img width="958" height="437" alt="twiggyss1" src="https://github.com/user-attachments/assets/d377d3e8-d2de-4dd8-baf1-fa5ce3280915" />

### Order Tracking
<img width="959" height="440" alt="image" src="https://github.com/user-attachments/assets/244266e6-c9d3-40d9-97a3-4fe22fe4e48e" />

## Local setup

Run these PowerShell commands from the repository root.

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
Set-Location frontend
npm ci
Set-Location ..
```

Fill in the local configuration described below. Do not commit the local `.env` file. Start each process in a separate terminal from the repository root.

**Commerce API**

```powershell
.\venv\Scripts\python.exe -m uvicorn commerce_api.main:app --host 127.0.0.1 --port 8000
```

**MCP server**

```powershell
.\venv\Scripts\python.exe -m mcp_server.server
```

**Frontend**

```powershell
Set-Location frontend
npm run dev
```

Open http://127.0.0.1:5173. The API documentation is at http://127.0.0.1:8000/docs and the health endpoint is at http://127.0.0.1:8000/health. The local MCP endpoint is http://127.0.0.1:8001/mcp.

## Configuration

[`.env.example`](.env.example) lists the backend settings. The Python configuration reads the root `.env` file for settings loaded through `commerce_api.config`. Other settings can be supplied through the process environment. Use placeholder values only for local setup and supply your own values where required.

`GROQ_API_KEY` is required by the current chat configuration, including when a grounded response can be produced locally. The frontend reads `VITE_API_BASE_URL` from its environment or frontend `.env` file. See the [deployment notes](docs/DEPLOYMENT.md) for details.

## Workflow

1. Register or sign in and maintain your food profile.
2. Ask Genie for restaurants and menus.
3. Add a menu item and review the cart.
4. Prepare an order preview and explicitly confirm or cancel.
5. Track the simulated order status in the application.

The app simulates order progression. It does not provide real delivery-partner updates.

## API and MCP

The API exposes health, authentication, profile, restaurant, menu, cart, conversation, chat and order routes. Examples include `POST /restaurants/search`, `POST /menu/search`, `POST /cart/view`, `POST /orders/preview` and `POST /orders/track`. Use the FastAPI documentation for request schemas.

MCP uses Streamable HTTP at `/mcp`. The server exposes `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order` and `cancel_order`. It also exposes `preview_cart_change`.

MCP requests use the signed-in user's bearer token. Order placement follows a separate preview and confirmation flow. Dietary and allergen checks are performed in the commerce layer. Unknown allergen information cannot establish that a dish is safe.

## Testing and evaluation

From the repository root, run the focused functional tests and frontend build.

```powershell
.\venv\Scripts\python.exe -m pytest tests/test_intent_cuisine_followups.py -p no:cacheprovider -q
Set-Location frontend
npm run build
Set-Location ..
```

The repository also contains a broader pytest suite. Some tests may require local services or configuration. Review test prerequisites before running it against a database containing data you want to retain.

The local evaluation runner uses synthetic users in a temporary PostgreSQL schema. Set TEST_DATABASE_URL to a separate test database before running it. It disables paid model fallback and writes results to the specified path.

```powershell
.\venv\Scripts\python.exe evals/run_intents.py --output evals/results.json
```

The checked-in [evaluation report](evals/results.json) records 36 successes out of 39 evaluated intents, zero recorded constraint violations and zero paid model calls. One adversarial intent is excluded. These results do not establish full compliance or live-model performance.

For an existing SQLite installation, follow the [data transfer instructions](docs/DEPLOYMENT.md#transfer-an-existing-sqlite-installation) before starting the PostgreSQL-backed application.

## Deployment

**Frontend:** [Accio Twiggy Genie](https://accio-twiggy-frontend.onrender.com)

**Backend API:** https://accio-twiggy-genie.onrender.com

**API Documentation:** [Swagger UI](https://accio-twiggy-genie.onrender.com/docs)

**Health Check:** [Backend Health](https://accio-twiggy-genie.onrender.com/health)

The FastAPI backend and MCP server are deployed together on Render. The MCP server uses Streamable HTTP at `/mcp`.

See the [deployment notes](docs/DEPLOYMENT.md) and [architecture](docs/ARCHITECTURE.md).

