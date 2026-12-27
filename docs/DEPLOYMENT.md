# Render deployment

This guide uses GitHub as the source and Render for the frontend and backend. It describes the current code and the reported Render deployment. The production frontend and backend links are listed in the [README](../README.md#deployment).

## Service architecture

Create two Render services from the same GitHub repository.

| Service | Render type | Role |
| --- | --- | --- |
| Twiggy backend | Web Service, Python | FastAPI on Render's public port, plus the MCP process on port 8001 inside the same service |
| Twiggy frontend | Static Site | Vite build served as static files |

The current MCP entry point binds to 127.0.0.1:8001. Genie connects to it using Streamable HTTP. Running the two Python processes together preserves that connection. Both processes use the same PostgreSQL database through DATABASE_URL.

Render forwards inbound traffic to one HTTP port per web service. With the setup below, the public URL serves FastAPI only. The MCP endpoint is available to Genie inside the service. Public access to /mcp for external MCP clients requires an additional application routing or service change. The current entry point does not expose it through the public FastAPI port.

The current production deployment uses:
- Frontend: https://accio-twiggy-frontend.onrender.com
- Backend: https://accio-twiggy-genie.onrender.com
- API health: https://accio-twiggy-genie.onrender.com/health

The backend is deployed with Neon PostgreSQL configured through
DATABASE_URL. Production smoke tests confirmed login, conversation
history, menu discovery and cart persistence.

## Repository and runtime

The service root should contain `requirements.txt`, `commerce_api/`, `agent/`, `mcp_server/` and `data/`. If the GitHub repository contains a parent directory, set Render's Root Directory to the relative path of this project. The frontend service can use `frontend` relative to the repository root, or the corresponding nested path.

Use Python 3.10 or newer. The checked-in Vite lockfile requires Node.js 20.19.x or 22.12+. Choose a compatible Node runtime for the static site.

## Backend and MCP

The FastAPI application is `commerce_api.main:app`. Render supplies `PORT`. Uvicorn listens on `0.0.0.0` at that port.

### PostgreSQL and catalogue files

Set DATABASE_URL in the backend service's environment to the Neon PostgreSQL connection string. Both FastAPI and MCP inherit it from the startup process. The application no longer uses a local SQLite disk. Keep data/restaurants.json, data/dishes.json and data/intents.json in the repository and available at runtime.

Before starting the new application against an existing installation, complete the data transfer described below. The API initializes the PostgreSQL schema at startup, but it does not automatically copy SQLite records.

### Build command

Run from the project root.

```bash
pip install -r requirements.txt
```

### Start command

Set the backend Start Command to:

```bash
bash scripts/start-render.sh
```

The script exports the internal URLs and starts MCP and Uvicorn. The inherited DATABASE_URL is used by both processes. Uvicorn uses Render's PORT on 0.0.0.0. MCP uses its configured 127.0.0.1:8001 binding. If either process exits, the script stops the other and exits. On termination it also waits for both children. Keep PORT distinct from 8001.


Set the web service health check path to `/health`. The route reports API health, catalogue counts and database connectivity. It does not check the MCP process directly. Check backend logs and a chat request after startup.

### Backend environment variables

| Variable | Value or purpose |
| --- | --- |
| `DATABASE_URL` | Neon PostgreSQL connection string for FastAPI and MCP. |
| `PORT` | Supplied by Render. The start command uses it for Uvicorn and the internal commerce URL. |
| `MCP_URL` | `http://127.0.0.1:8001/mcp` Set by the startup script for the co-located MCP process |
| `COMMERCE_API_URL` | Set by the startup script to `http://127.0.0.1:$PORT`. Do not enter the literal dollar expression as a dashboard value. |
| `MCP_SERVER_URL` | `http://127.0.0.1:8001`, set by the startup script to the current MCP server's internal base URL |
| `GROQ_API_KEY` | Secret Groq API key. The chat configuration requires it. |
| `GROQ_MODEL` | Optional model selection, using the application default if omitted |
| `GROQ_TPM_LIMIT` | Optional local token-budget setting, default 8000 |
| `FRONTEND_ORIGIN` | Exact frontend origin for browser requests, for example `https://accio-twiggy-frontend.onrender.com`. |
| `AUTH_TOKEN_SECRET` | Secret value read by the authentication configuration |
| `ACCESS_TOKEN_EXPIRE_HOURS` | Optional token lifetime in hours, default 168 |

Enter secret values in Render's environment settings. Never commit the local `.env` or real secret values to GitHub. The current co-located setup does not require a separate MCP service environment.

## Frontend Static Site

Set the Static Site root directory to `frontend` if the project is at the repository root. For a nested project, use its relative path followed by `/frontend`.

| Setting | Value |
| --- | --- |
| Build command | `npm ci && npm run build` |
| Publish directory | `dist` |
| Environment variable | `VITE_API_BASE_URL` |

Set `VITE_API_BASE_URL` to the deployed backend's HTTPS origin, for example `https://YOUR-BACKEND.onrender.com`. Vite reads it at build time. Rebuild the site after changing it. This value is public and must not contain credentials.

### Browser origin

The API includes the local Vite origins and the value of `FRONTEND_ORIGIN` when configured. Set it in the backend environment to the deployed Static Site origin, such as `https://accio-twiggy-frontend.onrender.com`. The application removes a trailing slash from this value. Restart the backend after changing it.

## Transfer an existing SQLite installation

The reported migration copied and verified 206 records. Do not rerun the transfer against the populated production database.

For a separate installation, stop writes to the SQLite application before the final transfer. The dry run reads source counts without contacting PostgreSQL.

```powershell
.\venv\Scripts\python.exe -B scripts\migrate_sqlite_to_postgres.py
```

With an empty PostgreSQL destination configured locally, the following command creates a SQLite backup and transfers the snapshot. The script compares rows before committing and refuses a nonempty destination.

```powershell
.\venv\Scripts\python.exe -B scripts\migrate_sqlite_to_postgres.py --apply
```

The backup is written under `backups/` by default. Keep the original and backup until the transfer is verified. The script supports `--source` and `--backup` for alternate paths. It does not resume a completed transfer.

## Local tests and evaluation

Set `TEST_DATABASE_URL` to a separate PostgreSQL test database. The test helper creates and removes a temporary schema. Do not use a database containing production data for tests.

```powershell
.\venv\Scripts\python.exe -m pytest tests/test_postgres_persistence.py tests/test_postgres_migration.py -p no:cacheprovider -q
.\venv\Scripts\python.exe evals/run_intents.py --output evals/local-results.json
```

The evaluation uses local MCP processes and disables paid model fallback.

## GitHub to Render

1. In the project root, check the files to be committed with `git status`. Ensure the local `.env`, SQLite database and local virtual environment are not included. The supplied `.gitignore` excludes local environment files, SQLite files and migration backups.
2. Commit the project to your GitHub repository. If it already has a remote, push to the intended branch. For a new repository, create it on GitHub and connect the local repository to it before pushing.
For a new GitHub repository, the following commands illustrate the initial push from the project root. Replace the repository URL with your own. If Git is already initialized or an origin already exists, use the existing configuration.

```powershell
git init
git add agent commerce_api mcp_server data evals frontend tests docs scripts README.md requirements.txt .gitignore .env.example
git status
git commit -m "Prepare Twiggy Genie for submission"
git remote add origin https://github.com/OWNER/REPOSITORY.git
git push -u origin HEAD
```

Review the staged file list before committing. The virtual environment and generated build files should also be excluded from the repository.

3. In Render, choose **New > Web Service**, connect GitHub and select the repository and branch.
4. Set the backend root directory, Python build and start commands, and `/health` health check as described above. Enter the backend environment settings, including DATABASE_URL.
5. Deploy the backend. Check the deploy logs and open `https://YOUR-BACKEND.onrender.com/health`. Confirm the catalogue counts and database connectivity.
6. Create **New > Static Site** from the same repository. Set its root directory, build command, publish directory and `VITE_API_BASE_URL`. Deploy it and copy its URL.
7. Set `FRONTEND_ORIGIN` to the Static Site URL, redeploy the backend and open the frontend with a synthetic account for the checks below.

## Verification

Use the deployed frontend and a test account. Do not place an order during verification.

- Open `/health` and check the API response.
- Register and log in, then check the profile.
- Search restaurants and retrieve a menu. Compare displayed names and prices to the catalogue.
- Ask Genie a chat question and check the tool activity. Model-dependent chat may call Groq.
- Add a test item, view the cart and check its total.
- Prepare an order preview and check the address. Cancel or dismiss the preview without confirming or placing an order.
- After a restart, verify that the test profile and cart persist in PostgreSQL.

## Render references

- [FastAPI deployment](https://render.com/docs/deploy-fastapi)
- [Web services and port binding](https://render.com/docs/web-services)
- [Static Sites](https://render.com/docs/static-sites)
- [Environment variables](https://render.com/docs/configure-environment-variables)

