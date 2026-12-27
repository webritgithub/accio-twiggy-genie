# Render deployment

This guide uses GitHub as the source and Render for the frontend and backend. It describes the current code. No deployment has been performed.

## Service architecture

Create two Render services from the same GitHub repository.

| Service | Render type | Role |
| --- | --- | --- |
| Twiggy backend | Web Service, Python | FastAPI on Render's public port, plus the MCP process on port 8001 inside the same service |
| Twiggy frontend | Static Site | Vite build served as static files |

The current MCP entry point binds to 127.0.0.1:8001. Genie connects to it using Streamable HTTP. Running the two Python processes together preserves that connection and their access to the same local application data. A separate Render service would not share loopback or the backend's disk.

Render forwards inbound traffic to one HTTP port per web service. With the setup below, the public URL serves FastAPI only. The MCP endpoint is available to Genie inside the service. Public access to /mcp for external MCP clients requires an additional application routing or service change. The current entry point does not expose it through the public FastAPI port.

## Repository and runtime

The service root should contain `requirements.txt`, `commerce_api/`, `agent/`, `mcp_server/` and `data/`. If the GitHub repository contains a parent directory, set Render's Root Directory to the relative path of this project. The frontend service can use `frontend` relative to the repository root, or the corresponding nested path.

Use Python 3.10 or newer. The checked-in Vite lockfile requires Node.js 20.19.x or 22.12+. Choose a compatible Node runtime for the static site.

## Backend and MCP

The FastAPI application is `commerce_api.main:app`. Render supplies `PORT`. Uvicorn listens on `0.0.0.0` at that port.

### Persistent disk

SQLite is fixed in `commerce_api/database.py` at `data/twiggy.db` under the project root. There is no database-path environment variable in the current implementation. The JSON catalogue is loaded from `data/restaurants.json` and `data/dishes.json`, and evaluation intents are in `data/intents.json`.

Attach a Render Persistent Disk to the backend web service. A disk requires an eligible paid instance type. For a project at the repository root, use this mount path:

```text
/opt/render/project/src/data
```

If the project is nested, include its relative directory before `/data`. The mount must match the actual project path on Render.

The disk mount hides the source directory at runtime. The build command below stages the three JSON files outside the mount. The start command copies the versioned JSON files back into the mounted data directory. It leaves `twiggy.db` intact. Keep the staged files in the build output, and do not put a local database in GitHub.

### Build command

Run from the project root.

```bash
mkdir -p .catalogue-seed && cp data/restaurants.json data/dishes.json data/intents.json .catalogue-seed/ && pip install -r requirements.txt
```

### Start command

Set the backend Start Command to:

```bash
bash scripts/start-render.sh
```

The script copies the staged JSON files into the mounted data directory, exports the internal URLs, and starts MCP and Uvicorn. Uvicorn uses Render's PORT on 0.0.0.0. MCP uses its configured 127.0.0.1:8001 binding. If either process exits, the script stops the other and exits. On termination it also waits for both children. Keep PORT distinct from 8001.


Set the web service health check path to `/health`. The route reports API health, catalogue counts and database connectivity. It does not check the MCP process directly. Check backend logs and a chat request after startup.

### Backend environment variables

| Variable | Value or purpose |
| --- | --- |
| `PORT` | Supplied by Render. The start command uses it for Uvicorn and the internal commerce URL. |
| `MCP_URL` | `http://127.0.0.1:8001/mcp` Set by the startup script for the co-located MCP process |
| `COMMERCE_API_URL` | Set by the startup script to `http://127.0.0.1:$PORT`. Do not enter the literal dollar expression as a dashboard value. |
| `MCP_SERVER_URL` | `http://127.0.0.1:8001`, set by the startup script to the current MCP server's internal base URL |
| `GROQ_API_KEY` | Secret Groq API key. The chat configuration requires it. |
| `GROQ_MODEL` | Optional model selection, using the application default if omitted |
| `GROQ_TPM_LIMIT` | Optional local token-budget setting, default 8000 |
| `AUTH_TOKEN_SECRET` | Secret value read by the authentication configuration |
| `ACCESS_TOKEN_EXPIRE_HOURS` | Optional token lifetime in hours, default 168 |

Enter secret values in Render's environment settings. Never commit the local `.env` or real secret values to GitHub. The source also reads `MCP_API_SECRET` in its configuration, but no application use beyond that definition was found. The current co-located setup does not require a separate MCP service environment.

## Frontend Static Site

Set the Static Site root directory to `frontend` if the project is at the repository root. For a nested project, use its relative path followed by `/frontend`.

| Setting | Value |
| --- | --- |
| Build command | `npm ci && npm run build` |
| Publish directory | `dist` |
| Environment variable | `VITE_API_BASE_URL` |

Set `VITE_API_BASE_URL` to the deployed backend's HTTPS origin, for example `https://YOUR-BACKEND.onrender.com`. Vite reads it at build time. Rebuild the site after changing it. This value is public and must not contain credentials.

### Browser origin

The current API accepts only `http://localhost:5173` and `http://127.0.0.1:5173` as browser origins. A deployed Render Static Site has a different origin. The backend must be updated to accept that exact deployed frontend origin before browser requests can work. There is no existing environment variable for this setting. The API and frontend URLs alone do not resolve this blocker.

## GitHub to Render

1. In the project root, check the files to be committed with `git status`. Ensure the local `.env`, SQLite database and local virtual environment are not included. The supplied `.gitignore` excludes `.env` and `data/twiggy.db`.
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
4. Set the backend root directory, Python build and start commands, and `/health` health check as described above. Attach the persistent disk and enter the backend environment settings.
5. Deploy the backend. Check the deploy logs and open `https://YOUR-BACKEND.onrender.com/health`. Confirm the catalogue counts and database connectivity.
6. Create **New > Static Site** from the same repository. Set its root directory, build command, publish directory and `VITE_API_BASE_URL`. Deploy it and copy its URL.
7. Resolve the browser-origin requirement above and redeploy the backend. Open the frontend and use a synthetic account for the checks below.

## Verification

Use the deployed frontend and a test account. Do not place an order during verification.

- Open `/health` and check the API response.
- Register and log in, then check the profile.
- Search restaurants and retrieve a menu. Compare displayed names and prices to the catalogue.
- Ask Genie a chat question and check the tool activity. Model-dependent chat may call Groq.
- Add a test item, view the cart and check its total.
- Prepare an order preview and check the address. Cancel or dismiss the preview without confirming or placing an order.
- After a restart, verify that the test profile and cart persist.

## Render references

- [FastAPI deployment](https://render.com/docs/deploy-fastapi)
- [Web services and port binding](https://render.com/docs/web-services)
- [Persistent disks and mount paths](https://render.com/docs/disks)
- [Static Sites](https://render.com/docs/static-sites)
- [Environment variables](https://render.com/docs/configure-environment-variables)

