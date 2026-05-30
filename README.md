# ProspectOS - AI Prospect Research Agent

ProspectOS is a web-based B2B prospect research tool. Give it one or more
company website URLs and it returns structured company intelligence that can
be used for outreach preparation.

The application combines a multi-strategy website scraper with Groq AI
enrichment. It is wrapped in a FastAPI backend and includes a responsive
browser dashboard with progress tracking and export support.

## Current Architecture

This repository contains one deployable FastAPI web service. FastAPI serves:

- The backend API under `/api`.
- The health check at `/health`.
- The existing HTML, CSS, and JavaScript dashboard at `/`.

There is no Streamlit entry point in this repository. If you have a separate
Streamlit frontend repository, deploy it as a second Render web service using
the instructions in the **Optional Separate Streamlit Service** section.

## Features

- Research up to 20 company websites in one batch.
- Automatically normalize URLs such as `example.com` to `https://example.com`.
- Scrape relevant website pages using sitemap discovery, homepage links, and
  common path fallbacks.
- Extract company information with Groq AI.
- Track long-running jobs through a progress UI.
- Download completed research as JSON or CSV.
- Store completed profiles in `results.json`.
- Reject invalid, localhost, and private-network URLs.
- Return a clear error when `GROQ_API_KEY` is missing.

## Enrichment Output

Each completed profile contains:

| Field | Description |
| --- | --- |
| `website_name` | Short display name of the website |
| `company_name` | Official company or organization name |
| `address` | Physical address when present on the website |
| `mobile_number` | Primary phone number found by the scraper |
| `mail` | Email addresses found by the scraper |
| `core_service` | Main product or service offering |
| `target_customer` | Likely ideal customer |
| `probable_pain_point` | Likely customer challenge |
| `outreach_opener` | Personalized two-sentence outreach message |

## Tech Stack

- **Backend:** Python, FastAPI, Uvicorn
- **AI provider:** Groq Chat Completions API
- **Default AI model:** `llama-3.3-70b-versatile`
- **Scraping:** Requests, BeautifulSoup, lxml, RapidFuzz
- **Frontend:** HTML, CSS, vanilla JavaScript
- **Testing:** Pytest, FastAPI TestClient

## Project Structure

```text
hackthon/
|-- backend/
|   |-- __init__.py
|   |-- app.py          # FastAPI routes, jobs, exports, URL validation
|   |-- pipeline.py     # Scraping and Groq enrichment pipeline
|   `-- storage.py      # Atomic results.json storage and recovery
|-- frontend/
|   |-- index.html      # Dashboard page
|   |-- styles.css      # Responsive styling
|   `-- app.js          # Form handling, polling, result rendering
|-- tests/
|   |-- test_app.py
|   `-- test_pipeline.py
|-- .env.example
|-- .gitignore
|-- Procfile
|-- render.yaml
|-- results.json
|-- requirements.txt
`-- README.md
```

## How It Works

1. The user enters one or more public company website URLs.
2. FastAPI validates and normalizes the URLs.
3. A background research job is created.
4. The scraper attempts three strategies:
   - Relevant pages from `sitemap.xml` or `sitemap_index.xml`
   - Relevant internal links found on the homepage
   - Common paths such as `/about`, `/contact`, and `/services`
5. Cleaned website text, detected email addresses, and phone numbers are sent
   to Groq AI for structured extraction.
6. The dashboard polls the job endpoint and renders each completed profile.
7. Completed profiles are appended to `results.json`.
8. Completed profiles can be exported as JSON or CSV.

## Local Setup

### 1. Create a virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. Set your Groq API key

Create a Groq API key from the Groq Console. Copy `.env.example` to `.env` and
place your key in the local `.env` file:

```text
GROQ_API_KEY=your_groq_api_key
```

Optional runtime settings:

```text
MAX_URLS_PER_JOB=20
MAX_WORKERS=3
```

### 4. Start the application

Run this command from the project root:

```powershell
uvicorn backend.app:app --reload
```

Open the dashboard:

```text
http://127.0.0.1:8000
```

Interactive API documentation:

```text
http://127.0.0.1:8000/docs
```

Health check:

```text
http://127.0.0.1:8000/health
```

## Using the Dashboard

1. Open `http://127.0.0.1:8000`.
2. Enter one public company website URL per line.
3. Click **Research prospects**.
4. Wait for the progress bar to reach 100%.
5. Review the enriched profiles.
6. Use **Export JSON** or **Export CSV** to download the results.

Example input:

```text
https://www.akgec.ac.in/
stripe.com
notion.so
```

## API Endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Render health check returning `{"status": "ok"}` |
| `GET` | `/api/health` | Check server status and Groq configuration |
| `GET` | `/api/results` | Read profiles saved in `results.json` |
| `POST` | `/api/research` | Create a background research job |
| `GET` | `/api/research/{job_id}` | Poll job progress and results |
| `GET` | `/api/research/{job_id}/export/json` | Download completed profiles as JSON |
| `GET` | `/api/research/{job_id}/export/csv` | Download completed profiles as CSV |

Example request:

```powershell
$body = @{
  urls = @("https://www.akgec.ac.in/")
} | ConvertTo-Json

Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/research" `
  -ContentType "application/json" `
  -Body $body
```

## Run Tests

```powershell
pytest -q
```

The test suite covers HTML cleanup, contact extraction, fuzzy matching,
result merging, dashboard delivery, API health, batch jobs, exports, URL
validation, and missing Groq configuration.

## Deploy on Render

The repository includes a Render Blueprint at `render.yaml`. It configures a
free Python web service with:

- Dependency installation from `requirements.txt`.
- Dynamic port binding through Render's `PORT` environment variable.
- Public binding on `0.0.0.0`.
- A `/health` health check.
- A secure prompt for `GROQ_API_KEY`.

### Recommended Blueprint Deployment

1. Push this project to GitHub.
2. Sign in to Render.
3. Click **New** and choose **Blueprint**.
4. Connect the GitHub repository.
5. Render detects `render.yaml`.
6. Enter your Groq API key when Render requests `GROQ_API_KEY`.
7. Apply the Blueprint and wait for the deployment to finish.

The deployed dashboard will be available at:

```text
https://prospectos.onrender.com
```

Render may add a suffix if that service name is already taken.

### Manual Render Deployment

If you prefer to create a web service manually:

| Setting | Value |
| --- | --- |
| Service type | Web Service |
| Runtime | Python |
| Plan | Free |
| Build command | `pip install -r requirements.txt` |
| Start command | `uvicorn backend.app:app --host 0.0.0.0 --port $PORT` |
| Health check path | `/health` |

Add these environment variables in the Render dashboard:

| Variable | Required | Value |
| --- | --- | --- |
| `GROQ_API_KEY` | Yes | Your Groq API key |
| `ALLOWED_ORIGINS` | Recommended | `*` for the bundled dashboard |
| `MAX_URLS_PER_JOB` | Optional | `20` |
| `MAX_WORKERS` | Optional | `3` |
| `LOG_LEVEL` | Optional | `INFO` |
| `RESULTS_FILE` | Optional | Custom absolute JSON path |

The included `Procfile` is compatible with platforms that read Procfiles:

```text
web: uvicorn backend.app:app --host 0.0.0.0 --port ${PORT:-10000}
```

Render uses the explicit `startCommand` from `render.yaml`, so the Procfile is
not required for Blueprint deployments.

### Optional Separate Streamlit Service

This repository does not currently include a Streamlit application. If your
Streamlit frontend exists in another repository, deploy it as a separate
Render web service with:

| Setting | Value |
| --- | --- |
| Runtime | Python |
| Build command | `pip install -r requirements.txt` |
| Start command | `streamlit run streamlit_app.py --server.address 0.0.0.0 --server.port $PORT` |

Add the deployed FastAPI URL as an environment variable used by that frontend,
for example:

```text
API_BASE_URL=https://prospectos.onrender.com
```

Set the FastAPI service's `ALLOWED_ORIGINS` variable to the deployed Streamlit
origin instead of `*`, for example:

```text
ALLOWED_ORIGINS=https://your-streamlit-frontend.onrender.com
```

## Common Render Errors

### Port scan timeout or no open ports detected

Use this exact start command:

```text
uvicorn backend.app:app --host 0.0.0.0 --port $PORT
```

Do not bind the deployed service to `127.0.0.1`.

### Groq API key is not configured

Add `GROQ_API_KEY` in the Render service's **Environment** page and redeploy.
Do not put the API key in `render.yaml`, source code, or Git history.

### Import error during startup

Confirm the Render root directory contains `requirements.txt`, `render.yaml`,
and the `backend` folder. Use `pip install -r requirements.txt` as the build
command and `uvicorn backend.app:app --host 0.0.0.0 --port $PORT` as the start
command.

### Browser frontend cannot call a separately deployed backend

Set `ALLOWED_ORIGINS` to the public frontend URL. Multiple origins can be
comma-separated:

```text
ALLOWED_ORIGINS=https://frontend-one.onrender.com,https://frontend-two.example.com
```

### results.json disappears after restart

Render free web services use an ephemeral filesystem. `results.json` is
created automatically and works during the running instance's lifetime, but
free-service restarts, redeploys, and idle spin-downs can erase runtime
changes. For durable production storage, migrate the storage adapter to a
managed database or upgrade to a paid Render service with a persistent disk.

### First request takes time to load

Render free web services spin down after periods of inactivity. The first
request after an idle period can take longer while the service starts again.

## Security Notes

- Never commit your Groq API key.
- Store `GROQ_API_KEY` in the environment or a secret manager.
- Rotate any API key that has been pasted into a public location.
- The backend rejects localhost and private-network URLs to reduce unsafe
  server-side requests.

## Operational Notes

- Active research jobs are stored in memory. Restarting the server clears
  active job progress.
- Completed profiles are appended to `results.json`.
- On Render's free plan, local JSON storage is not durable across restarts,
  redeploys, or idle spin-downs.
- Website scraping depends on the target website allowing HTTP requests.
- Some websites may block automated scraping or provide limited public text.
- Empty fields mean the information could not be confidently extracted from
  the available website content.
