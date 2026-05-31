"""
Email Intelligence Hub — FastAPI
- /api/emails → instant metadata (no AI)
- /api/emails/enrich → AI summaries (1 Groq call per page)
- /api/at-a-glance → priorities from 50 headers (1 Groq call, lightweight)
- Background prefetch of page N+1
"""

import datetime
import math
import os
import json
import time
import logging
import threading
from collections import OrderedDict

from fastapi import FastAPI, HTTPException, Request, Query, BackgroundTasks
from fastapi.responses import RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from google_auth_oauthlib.flow import Flow

from config import settings
from models import (
    EmailPageResponse, EnrichmentResponse, AtAGlanceResponse, BasicEmail,
)
import gmail_client
import ai_agent

logging.basicConfig(
    level=logging.INFO if settings.is_production else logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

if not settings.is_production:
    os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"
    os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
PER_PAGE = 10
MAX_EMAILS = 50
MAX_CACHE_ENTRIES = 10

try:
    settings.validate()
    logger.info(f"Config loaded (env={settings.ENVIRONMENT}, model={settings.GROQ_MODEL})")
except ValueError as e:
    logger.warning(f"Config: {e}")

app = FastAPI(
    title="Email Intelligence Hub API",
    docs_url="/api/docs" if not settings.is_production else None,
    redoc_url=None,
)

auth_sessions: dict[str, str | None] = {}


# ════════════════════════════════════════════════
# Cache layer — thread-safe LRU with TTL
# ════════════════════════════════════════════════

_lock = threading.Lock()
_id_cache = {"ids": [], "timestamp": 0.0}
_page_cache: OrderedDict[int, dict] = OrderedDict()
_enrich_cache: OrderedDict[int, dict] = OrderedDict()
_glance_cache = {"data": None, "timestamp": 0.0}
_prefetch_in_progress: set[int] = set()


def _now() -> float:
    return time.time()


def _is_fresh(ts: float) -> bool:
    return (_now() - ts) < settings.CACHE_TTL


def _lru_get(cache: OrderedDict, key):
    with _lock:
        if key not in cache:
            return None
        val = cache.pop(key)
        cache[key] = val
        if not _is_fresh(val["timestamp"]):
            cache.pop(key)
            return None
        return val["data"]


def _lru_put(cache: OrderedDict, key, data):
    with _lock:
        if key in cache:
            cache.pop(key)
        cache[key] = {"data": data, "timestamp": _now()}
        while len(cache) > MAX_CACHE_ENTRIES:
            cache.popitem(last=False)


def _get_message_ids(refresh: bool = False) -> list[str]:
    with _lock:
        if not refresh and _id_cache["ids"] and _is_fresh(_id_cache["timestamp"]):
            return list(_id_cache["ids"])

    ids = gmail_client.list_message_ids(MAX_EMAILS)

    with _lock:
        _id_cache["ids"] = list(ids)
        _id_cache["timestamp"] = _now()
    logger.info(f"Fetched {len(ids)} message IDs")
    return ids


def _clear_all_caches():
    with _lock:
        _id_cache["ids"] = []
        _id_cache["timestamp"] = 0.0
        _page_cache.clear()
        _enrich_cache.clear()
        _glance_cache["data"] = None
        _glance_cache["timestamp"] = 0.0


def _total_pages(n: int) -> int:
    return max(1, math.ceil(n / PER_PAGE))


def _page_ids(all_ids: list[str], page: int) -> list[str]:
    tp = _total_pages(len(all_ids))
    page = min(page, tp)
    start = (page - 1) * PER_PAGE
    return all_ids[start:start + PER_PAGE]


# ════════════════════════════════════════════════
# Background prefetch — fetch & enrich page N+1
# ════════════════════════════════════════════════

def _bg_prefetch(page: int, all_ids: list[str]):
    """Prefetch next page's raw emails + enrichment in background thread."""
    if _lru_get(_enrich_cache, page) is not None:
        return  # already cached

    with _lock:
        if page in _prefetch_in_progress:
            return
        _prefetch_in_progress.add(page)

    try:
        tp = _total_pages(len(all_ids))
        if page > tp:
            return

        ids = _page_ids(all_ids, page)
        if not ids:
            return

        # Phase 1: metadata for instant display
        metadata = gmail_client.fetch_metadata_by_ids(ids)
        page_resp = EmailPageResponse(
            emails=metadata, page=page, per_page=PER_PAGE,
            total_pages=tp, total=len(all_ids),
        )
        _lru_put(_page_cache, page, page_resp)

        # Phase 2: full fetch + enrichment
        raw_emails = gmail_client.fetch_full_by_ids(ids)
        enrichments = ai_agent.enrich_emails(raw_emails)
        enrich_resp = EnrichmentResponse(enrichments=enrichments, page=page)
        _lru_put(_enrich_cache, page, enrich_resp)

        logger.info(f"✓ Prefetched page {page} (metadata + enrichment)")

    except Exception as e:
        logger.warning(f"Prefetch page {page} failed: {e}")
    finally:
        with _lock:
            _prefetch_in_progress.discard(page)


# ════════════════════════════════════════════════
# CORS
# ════════════════════════════════════════════════

allowed_origins = [settings.FRONTEND_URL.rstrip("/")]
if not settings.is_production:
    allowed_origins += ["http://localhost:5173", "http://localhost:3000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


# ════════════════════════════════════════════════
# Health
# ════════════════════════════════════════════════

@app.get("/api/health")
def health_check():
    return {"status": "ok", "model": settings.GROQ_MODEL}


# ════════════════════════════════════════════════
# Auth
# ════════════════════════════════════════════════

@app.get("/api/auth/status")
def auth_status():
    return {"authenticated": gmail_client.is_authenticated()}


@app.get("/api/auth/user")
def get_user():
    if not gmail_client.is_authenticated():
        raise HTTPException(status_code=401, detail="Not authenticated")
    return gmail_client.get_user_profile()


@app.get("/api/auth/login")
def login():
    try:
        flow = Flow.from_client_secrets_file(
            settings.GOOGLE_CREDENTIALS_PATH, scopes=SCOPES,
            redirect_uri=settings.redirect_uri,
        )
        url, state = flow.authorization_url(
            access_type="offline", include_granted_scopes="true", prompt="consent",
        )
        auth_sessions[state] = getattr(flow, "code_verifier", None)
        return {"auth_url": url}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/auth/callback")
def callback(request: Request):
    code = request.query_params.get("code")
    state = request.query_params.get("state")
    if not code:
        raise HTTPException(status_code=400, detail="Missing code")

    try:
        flow = Flow.from_client_secrets_file(
            settings.GOOGLE_CREDENTIALS_PATH, scopes=SCOPES,
            redirect_uri=settings.redirect_uri,
        )
        if state and state in auth_sessions:
            flow.code_verifier = auth_sessions.pop(state)

        flow.fetch_token(code=code)
        creds = flow.credentials
        token_data = {
            "token": creds.token, "refresh_token": creds.refresh_token,
            "token_uri": creds.token_uri, "client_id": creds.client_id,
            "client_secret": creds.client_secret,
            "scopes": list(creds.scopes) if creds.scopes else list(SCOPES),
        }
        if creds.expiry:
            token_data["expiry"] = creds.expiry.isoformat() + "Z"

        with open(settings.TOKEN_PATH, "w") as f:
            json.dump(token_data, f, indent=2)
        return RedirectResponse(settings.FRONTEND_URL)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/auth/logout")
def logout():
    if os.path.exists(settings.TOKEN_PATH):
        os.remove(settings.TOKEN_PATH)
    _clear_all_caches()
    return RedirectResponse(settings.FRONTEND_URL)


# ════════════════════════════════════════════════
# Phase 1: Raw emails (INSTANT — metadata only, no AI)
# ════════════════════════════════════════════════

@app.get("/api/emails", response_model=EmailPageResponse)
def get_emails(
    page: int = Query(1, ge=1),
    refresh: bool = Query(False),
    background_tasks: BackgroundTasks = None,
):
    # Cache hit
    if not refresh:
        cached = _lru_get(_page_cache, page)
        if cached:
            logger.info(f"Cache hit: page {page}")
            return cached

    try:
        all_ids = _get_message_ids(refresh=refresh)
    except Exception:
        raise HTTPException(status_code=401, detail="Gmail fetch failed.")

    total = len(all_ids)
    tp = _total_pages(total)
    page = min(page, tp)
    ids = _page_ids(all_ids, page)

    if not ids:
        return EmailPageResponse(
            emails=[], page=page, per_page=PER_PAGE,
            total_pages=tp, total=total,
        )

    # Metadata-only fetch (~200ms for 10 emails)
    try:
        basic_emails = gmail_client.fetch_metadata_by_ids(ids)
    except Exception:
        raise HTTPException(status_code=401, detail="Gmail fetch failed.")

    response = EmailPageResponse(
        emails=basic_emails, page=page, per_page=PER_PAGE,
        total_pages=tp, total=total,
    )
    _lru_put(_page_cache, page, response)
    logger.info(f"Page {page} served instantly ({len(basic_emails)} emails)")

    # Prefetch next page in background
    if background_tasks and page < tp:
        background_tasks.add_task(_bg_prefetch, page + 1, all_ids)

    return response


# ════════════════════════════════════════════════
# Phase 2: AI enrichment (summaries + categories)
# ════════════════════════════════════════════════

@app.get("/api/emails/enrich", response_model=EnrichmentResponse)
def enrich_emails(
    page: int = Query(1, ge=1),
    refresh: bool = Query(False),
    background_tasks: BackgroundTasks = None,
):
    # Cache hit
    if not refresh:
        cached = _lru_get(_enrich_cache, page)
        if cached:
            logger.info(f"Cache hit: enrichment page {page}")
            # Still kick off prefetch for next page
            if background_tasks:
                try:
                    all_ids = _get_message_ids()
                    tp = _total_pages(len(all_ids))
                    if page < tp:
                        background_tasks.add_task(_bg_prefetch, page + 1, all_ids)
                except Exception:
                    pass
            return cached

    try:
        all_ids = _get_message_ids(refresh=refresh)
    except Exception:
        raise HTTPException(status_code=401, detail="Gmail fetch failed.")

    tp = _total_pages(len(all_ids))
    page = min(page, tp)
    ids = _page_ids(all_ids, page)

    if not ids:
        return EnrichmentResponse(enrichments=[], page=page)

    # Full fetch for AI (needs body text)
    try:
        raw_emails = gmail_client.fetch_full_by_ids(ids)
    except Exception:
        raise HTTPException(status_code=500, detail="Gmail fetch failed.")

    # 1 Groq call for 10 emails
    try:
        enrichments = ai_agent.enrich_emails(raw_emails)
    except Exception as e:
        logger.error(f"AI error: {e}")
        enrichments = ai_agent._fallback_enrichments(raw_emails)

    response = EnrichmentResponse(enrichments=enrichments, page=page)
    _lru_put(_enrich_cache, page, response)
    logger.info(f"Enriched page {page} ({len(enrichments)} emails)")

    # Prefetch next page
    if background_tasks and page < tp:
        background_tasks.add_task(_bg_prefetch, page + 1, all_ids)

    return response


# ════════════════════════════════════════════════
# At a Glance — lightweight headers from all 50
# ════════════════════════════════════════════════

@app.get("/api/at-a-glance", response_model=AtAGlanceResponse)
def get_at_a_glance(refresh: bool = Query(False)):
    # Cache hit
    with _lock:
        if not refresh and _glance_cache["data"] and _is_fresh(_glance_cache["timestamp"]):
            logger.info("Cache hit: at-a-glance")
            return _glance_cache["data"]

    try:
        all_ids = _get_message_ids()
    except Exception:
        raise HTTPException(status_code=401, detail="Gmail fetch failed.")

    # Lightweight header fetch — metadata only, no body (~1s for 50 emails)
    try:
        headers = gmail_client.fetch_headers_for_glance(all_ids)
    except Exception:
        raise HTTPException(status_code=500, detail="Header fetch failed.")

    # 1 Groq call, ~1000 tokens
    try:
        items = ai_agent.extract_priorities(headers)
    except Exception as e:
        logger.error(f"Priority extraction failed: {e}")
        items = ["Could not extract priorities — try refreshing"]

    response = AtAGlanceResponse(
        items=items,
        total_scanned=len(headers),
        fetched_at=datetime.datetime.now().isoformat(),
    )

    with _lock:
        _glance_cache["data"] = response
        _glance_cache["timestamp"] = _now()

    return response


# ════════════════════════════════════════════════
# Static files (production)
# ════════════════════════════════════════════════

frontend_dist = os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")
if os.path.isdir(frontend_dist):
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")