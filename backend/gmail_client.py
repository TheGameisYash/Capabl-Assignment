"""
Gmail API client — split into metadata-only (instant) and full (enrichment).
Concurrent fetching with ThreadPoolExecutor.
"""

import os
import re
import json
import base64
import logging
from html import unescape
from concurrent.futures import ThreadPoolExecutor, as_completed

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from config import settings
from models import RawEmail, BasicEmail

logger = logging.getLogger(__name__)

SCOPES = ['https://www.googleapis.com/auth/gmail.readonly']
MAX_WORKERS = int(getattr(settings, 'GMAIL_MAX_WORKERS', 8))


# ── Credentials ──

def _load_credentials() -> Credentials | None:
    if not os.path.exists(settings.TOKEN_PATH):
        return None
    try:
        return Credentials.from_authorized_user_file(settings.TOKEN_PATH, SCOPES)
    except Exception as e:
        logger.warning(f"Could not load {settings.TOKEN_PATH}: {e}")
        return None


def _save_credentials(creds: Credentials) -> None:
    try:
        with open(settings.TOKEN_PATH, 'w') as f:
            f.write(creds.to_json())
    except Exception as e:
        logger.error(f"Failed to save {settings.TOKEN_PATH}: {e}")


def _ensure_valid_creds() -> Credentials:
    creds = _load_credentials()
    if not creds:
        raise Exception("Not authenticated.")
    if creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            _save_credentials(creds)
        except Exception:
            if os.path.exists(settings.TOKEN_PATH):
                os.remove(settings.TOKEN_PATH)
            raise Exception("Session expired.")
    if not creds.valid and not creds.token:
        if os.path.exists(settings.TOKEN_PATH):
            os.remove(settings.TOKEN_PATH)
        raise Exception("Invalid token.")
    return creds


def get_gmail_service():
    return build('gmail', 'v1', credentials=_ensure_valid_creds())


# ── Profile ──

def get_user_profile() -> dict:
    try:
        service = get_gmail_service()
        profile = service.users().getProfile(userId='me').execute()
        return {
            "email": profile.get("emailAddress", ""),
            "total_messages": profile.get("messagesTotal", 0),
        }
    except Exception as e:
        logger.warning(f"Profile fetch failed: {e}")
        return {"email": "", "total_messages": 0}


# ── Message IDs ──

def list_message_ids(count: int = 50) -> list[str]:
    """One cheap API call — returns only IDs."""
    service = get_gmail_service()
    results = service.users().messages().list(
        userId='me', labelIds=['INBOX'], maxResults=count
    ).execute()
    return [m['id'] for m in results.get('messages', [])]


# ── Metadata-only fetch (FAST — for instant page display) ──

def _fetch_single_metadata(msg_id: str) -> BasicEmail | None:
    """format='metadata' — NO body download. Uses snippet. ~100ms per call."""
    try:
        service = get_gmail_service()
        msg_data = service.users().messages().get(
            userId='me', id=msg_id, format='metadata',
            metadataHeaders=['Subject', 'From', 'Date']
        ).execute()

        headers = msg_data.get('payload', {}).get('headers', [])
        header_map = {h['name'].lower(): h['value'] for h in headers}

        return BasicEmail(
            id=msg_id,
            subject=header_map.get('subject', 'No Subject'),
            sender=header_map.get('from', 'Unknown Sender'),
            date=header_map.get('date', 'Unknown Date'),
            snippet=msg_data.get('snippet', ''),
        )
    except Exception as e:
        logger.warning(f"Skipping metadata {msg_id}: {e}")
        return None


def fetch_metadata_by_ids(ids: list[str]) -> list[BasicEmail]:
    """Concurrent metadata fetch — 10 emails in ~200ms (vs 1s sequential)."""
    results: dict[str, BasicEmail] = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {executor.submit(_fetch_single_metadata, mid): mid for mid in ids}
        for future in as_completed(futures):
            email = future.result()
            if email:
                results[email.id] = email
    # Preserve original order
    return [results[mid] for mid in ids if mid in results]


# ── Full fetch (for AI enrichment — includes body) ──

def _decode_base64url(data: str) -> str:
    if not data:
        return ""
    try:
        padding = '=' * (-len(data) % 4)
        return base64.urlsafe_b64decode(data + padding).decode('utf-8', errors='ignore')
    except Exception:
        return ""


def _strip_html(html: str) -> str:
    if not html:
        return ""
    text = re.sub(r'(?is)<(script|style).*?>.*?</\1>', ' ', html)
    text = re.sub(r'(?i)<br\s*/?>', '\n', text)
    text = re.sub(r'(?i)</p>', '\n', text)
    text = re.sub(r'<[^>]+>', ' ', text)
    return unescape(text)


def _clean_text(text: str) -> str:
    if not text:
        return ""
    text = text.replace('\r', '\n')
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n +', '\n', text)
    return text.strip()


def _extract_text_from_payload(payload: dict) -> str:
    if not payload:
        return ""
    mime_type = payload.get("mimeType", "")
    body_data = payload.get("body", {}).get("data")

    if mime_type == "text/plain" and body_data:
        return _clean_text(_decode_base64url(body_data))
    if mime_type == "text/html" and body_data:
        return _clean_text(_strip_html(_decode_base64url(body_data)))

    parts = payload.get("parts", []) or []
    plain_chunks, html_chunks = [], []
    for part in parts:
        if part.get("parts"):
            nested = _extract_text_from_payload(part)
            if nested:
                plain_chunks.append(nested)
            continue
        part_mime = part.get("mimeType", "")
        part_data = part.get("body", {}).get("data")
        if part_mime == "text/plain" and part_data:
            plain_chunks.append(_clean_text(_decode_base64url(part_data)))
        elif part_mime == "text/html" and part_data:
            html_chunks.append(_clean_text(_strip_html(_decode_base64url(part_data))))

    if plain_chunks:
        return _clean_text("\n\n".join(c for c in plain_chunks if c))
    if html_chunks:
        return _clean_text("\n\n".join(c for c in html_chunks if c))
    return ""


def _fetch_single_full(msg_id: str) -> RawEmail | None:
    """format='full' — downloads body. For AI enrichment only."""
    try:
        service = get_gmail_service()
        msg_data = service.users().messages().get(
            userId='me', id=msg_id, format='full'
        ).execute()

        headers = msg_data.get('payload', {}).get('headers', [])
        header_map = {h['name'].lower(): h['value'] for h in headers}

        snippet = msg_data.get('snippet', '')
        body = _extract_text_from_payload(msg_data.get('payload', {})) or snippet
        # Truncate to save tokens
        body = _clean_text(body)
        if len(body) > 1600:
            body = body[:1600].rsplit(' ', 1)[0] + "..."

        return RawEmail(
            id=msg_id,
            subject=header_map.get('subject', 'No Subject'),
            sender=header_map.get('from', 'Unknown Sender'),
            date=header_map.get('date', 'Unknown Date'),
            body=body,
        )
    except Exception as e:
        logger.warning(f"Skipping full {msg_id}: {e}")
        return None


def fetch_full_by_ids(ids: list[str]) -> list[RawEmail]:
    """Concurrent full fetch — for enrichment."""
    results: dict[str, RawEmail] = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {executor.submit(_fetch_single_full, mid): mid for mid in ids}
        for future in as_completed(futures):
            email = future.result()
            if email:
                results[email.id] = email
    return [results[mid] for mid in ids if mid in results]


# ── Lightweight header fetch (for at-a-glance — NO full body) ──

def fetch_headers_for_glance(ids: list[str]) -> list[dict]:
    """
    Concurrent metadata-only fetch for at-a-glance.
    Returns just subject + sender + snippet. Very fast.
    """
    results: dict[str, dict] = {}

    def _fetch_header(msg_id: str) -> tuple[str, dict | None]:
        try:
            service = get_gmail_service()
            msg_data = service.users().messages().get(
                userId='me', id=msg_id, format='metadata',
                metadataHeaders=['Subject', 'From']
            ).execute()
            headers = msg_data.get('payload', {}).get('headers', [])
            header_map = {h['name'].lower(): h['value'] for h in headers}
            return msg_id, {
                "subject": header_map.get('subject', ''),
                "sender": header_map.get('from', ''),
                "snippet": (msg_data.get('snippet', '') or '')[:150],
            }
        except Exception as e:
            logger.warning(f"Skipping header {msg_id}: {e}")
            return msg_id, None

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [executor.submit(_fetch_header, mid) for mid in ids]
        for future in as_completed(futures):
            mid, header = future.result()
            if header:
                results[mid] = header

    ordered = [results[mid] for mid in ids if mid in results]
    logger.info(f"Fetched {len(ordered)} headers for at-a-glance")
    return ordered


# ── Auth check ──

def is_authenticated() -> bool:
    if not os.path.exists(settings.TOKEN_PATH):
        return False
    try:
        with open(settings.TOKEN_PATH, 'r') as f:
            token_data = json.load(f)
        if not token_data.get('token'):
            return False
        creds = Credentials.from_authorized_user_file(settings.TOKEN_PATH, SCOPES)
        if creds.valid:
            return True
        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                _save_credentials(creds)
                return True
            except Exception:
                os.remove(settings.TOKEN_PATH)
                return False
        if token_data.get('token'):
            return True
        return False
    except Exception:
        return False