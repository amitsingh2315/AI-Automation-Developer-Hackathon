"""FastAPI wrapper for the prospect research pipeline."""

from __future__ import annotations

import csv
import io
import ipaddress
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Literal
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from backend.pipeline import enrich_company
from backend.storage import RESULTS_FILE, append_result, initialize_results_file, read_results

MAX_URLS_PER_JOB = int(os.environ.get("MAX_URLS_PER_JOB", "20"))
MAX_WORKERS = int(os.environ.get("MAX_WORKERS", "3"))
BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
EXPORT_FIELDS = [
    "url",
    "website_name",
    "company_name",
    "address",
    "mobile_number",
    "mail",
    "core_service",
    "target_customer",
    "probable_pain_point",
    "outreach_opener",
]

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_results_file()
    logger.info("ProspectOS started with results storage at %s", RESULTS_FILE)
    yield
    logger.info("ProspectOS stopped.")


app = FastAPI(
    title="Prospect Research Agent",
    version="1.0.0",
    description="Scrape and enrich company websites with Groq AI.",
    lifespan=lifespan,
)

allowed_origins = [
    origin.strip()
    for origin in os.environ.get("ALLOWED_ORIGINS", "*").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins or ["*"],
    allow_credentials=allowed_origins != ["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class ResearchRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=MAX_URLS_PER_JOB)

    @field_validator("urls")
    @classmethod
    def validate_urls(cls, urls: list[str]) -> list[str]:
        normalized_urls = []
        seen = set()
        for raw_url in urls:
            url = raw_url.strip()
            if not url:
                raise ValueError("URLs cannot be blank.")
            if "://" not in url:
                url = f"https://{url}"
            parsed = urlparse(url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError(f"Invalid website URL: {raw_url}")
            hostname = parsed.hostname or ""
            if hostname == "localhost" or hostname.endswith(".localhost"):
                raise ValueError(f"Local website URLs are not allowed: {raw_url}")
            try:
                address = ipaddress.ip_address(hostname)
                if not address.is_global:
                    raise ValueError(f"Private network URLs are not allowed: {raw_url}")
            except ValueError as exc:
                if "not allowed" in str(exc):
                    raise
            normalized = url.rstrip("/")
            if normalized not in seen:
                normalized_urls.append(normalized)
                seen.add(normalized)
        if not normalized_urls:
            raise ValueError("Provide at least one unique URL.")
        return normalized_urls


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, dict] = {}
        self._lock = Lock()

    def create(self, urls: list[str]) -> dict:
        now = datetime.now(timezone.utc).isoformat()
        job = {
            "id": uuid4().hex,
            "status": "queued",
            "total": len(urls),
            "completed": 0,
            "created_at": now,
            "updated_at": now,
            "records": [
                {"url": url, "status": "queued", "profile": None, "error": None}
                for url in urls
            ],
        }
        with self._lock:
            self._jobs[job["id"]] = job
        return deepcopy(job)

    def get(self, job_id: str) -> dict | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return deepcopy(job) if job else None

    def update_job(self, job_id: str, **changes: object) -> None:
        with self._lock:
            self._jobs[job_id].update(changes)
            self._jobs[job_id]["updated_at"] = datetime.now(timezone.utc).isoformat()

    def update_record(self, job_id: str, index: int, **changes: object) -> None:
        with self._lock:
            self._jobs[job_id]["records"][index].update(changes)
            self._jobs[job_id]["updated_at"] = datetime.now(timezone.utc).isoformat()


store = JobStore()
executor = ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="research-job")


def groq_configured() -> bool:
    return bool(
        os.environ.get("GROQ_API_KEY")
        and os.environ["GROQ_API_KEY"] != "YOUR_API_KEY"
    )


def run_job(job_id: str) -> None:
    job = store.get(job_id)
    if not job:
        logger.warning("Research job %s was not found.", job_id)
        return
    logger.info("Starting research job %s with %s URL(s).", job_id, job["total"])
    store.update_job(job_id, status="running")
    completed = 0
    for index, record in enumerate(job["records"]):
        store.update_record(job_id, index, status="running")
        try:
            profile = enrich_company(record["url"])
            store.update_record(job_id, index, status="complete", profile=profile)
            try:
                append_result({"url": record["url"], **profile})
            except Exception:
                logger.exception("Could not persist completed profile for %s.", record["url"])
        except Exception as exc:
            logger.exception("Research failed for %s.", record["url"])
            store.update_record(job_id, index, status="failed", error=str(exc))
        completed += 1
        store.update_job(job_id, completed=completed)
    store.update_job(job_id, status="complete")
    logger.info("Completed research job %s.", job_id)


def get_job_or_404(job_id: str) -> dict:
    job = store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Research job not found.")
    return job


@app.get("/health")
def render_health() -> dict:
    return {"status": "ok"}


@app.get("/api/health")
def api_health() -> dict:
    return {
        "status": "ok",
        "groq_configured": groq_configured(),
    }


@app.post("/api/research", status_code=202)
def create_research_job(request: ResearchRequest) -> dict:
    if not groq_configured():
        raise HTTPException(
            status_code=503,
            detail="Groq API key is not configured. Set GROQ_API_KEY and restart the server.",
        )
    job = store.create(request.urls)
    executor.submit(run_job, job["id"])
    logger.info("Queued research job %s.", job["id"])
    return job


@app.get("/api/results")
def get_saved_results() -> list[dict]:
    try:
        return read_results()
    except Exception as exc:
        logger.exception("Could not load saved research results.")
        raise HTTPException(status_code=500, detail="Could not load saved results.") from exc


@app.get("/api/research/{job_id}")
def get_research_job(job_id: str) -> dict:
    return get_job_or_404(job_id)


@app.get("/api/research/{job_id}/export/{file_type}")
def export_research_job(
    job_id: str,
    file_type: Literal["json", "csv"],
) -> StreamingResponse:
    job = get_job_or_404(job_id)
    profiles = [
        {"url": record["url"], **(record["profile"] or {})}
        for record in job["records"]
        if record["status"] == "complete"
    ]
    if not profiles:
        raise HTTPException(status_code=409, detail="No completed profiles to export.")

    if file_type == "json":
        import json

        payload = json.dumps(profiles, indent=2, ensure_ascii=False)
        media_type = "application/json"
    else:
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=EXPORT_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for profile in profiles:
            row = profile.copy()
            row["mail"] = ", ".join(row.get("mail", []))
            writer.writerow(row)
        payload = output.getvalue()
        media_type = "text/csv"

    headers = {"Content-Disposition": f'attachment; filename="prospect-research.{file_type}"'}
    return StreamingResponse(iter([payload]), media_type=media_type, headers=headers)


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
