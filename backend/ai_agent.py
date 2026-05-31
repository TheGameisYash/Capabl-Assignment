"""
AI agent — email enrichment and priority extraction via Groq.
"""

import json
import time
import logging
import threading
from groq import Groq
from config import settings
from models import RawEmail, EmailEnrichment

logger = logging.getLogger(__name__)

client = Groq(api_key=settings.GROQ_API_KEY)

MAX_RETRIES = 3
INITIAL_BACKOFF = 4
_llm_lock = threading.Lock()


def _call_llm(messages: list[dict], max_tokens: int = 2200) -> str:
    last_error = None
    for attempt in range(MAX_RETRIES):
        try:
            with _llm_lock:
                response = client.chat.completions.create(
                    model=settings.GROQ_MODEL,
                    messages=messages,
                    temperature=0.05,
                    max_tokens=max_tokens,
                    response_format={"type": "json_object"},
                )
            return response.choices[0].message.content
        except Exception as e:
            last_error = e
            msg = str(e).lower()
            if "429" in msg or "rate_limit" in msg or "413" in msg:
                wait = INITIAL_BACKOFF * (2 ** attempt)
                logger.warning(f"Rate limited, waiting {wait}s...")
                time.sleep(wait)
                continue
            raise
    raise Exception(f"Rate limit exceeded after retries: {last_error}")


def enrich_emails(emails: list[RawEmail]) -> list[EmailEnrichment]:
    """
    Summarize + classify 10 emails in ONE Groq call.
    """
    if not emails:
        return []

    lines = []
    for e in emails:
        body = (e.body[:450] if e.body else "").replace("\n", " ").strip()
        lines.append(
            f"[{e.id}] "
            f"From:{e.sender} "
            f"Sub:{e.subject} "
            f"Date:{e.date} "
            f"Body:{body}"
        )

    raw = _call_llm([
        {
            "role": "system",
            "content": "You are an expert email classifier. Return ONLY valid JSON.",
        },
        {
            "role": "user",
            "content": f"""Analyze these {len(emails)} emails. For each email, return:

1. summary: concise 1-2 sentence summary, max 24 words
2. category: EXACTLY one of:
   Action Required | Invoices/Billing | Newsletters | Social | Personal | Other
3. priority: EXACTLY one of:
   high | medium | low
4. action_item: very short action phrase if action is needed, else empty string
5. deadline_hint: short deadline phrase only if clearly present, else empty string

CATEGORY RULES:
- Action Required: reply, approve, sign, schedule, confirm, submit, review, reset, verify, complete
- Invoices/Billing: invoice, payment, charge, receipt, subscription, refund, transaction
- Newsletters: promotions, blogs, digests, mass updates
- Social: Reddit, LinkedIn, Discord, Slack, Twitter/X, Instagram, Facebook notifications
- Personal: direct human conversational email
- Other: everything else

PRIORITY RULES:
- high = urgent, time-sensitive, money/security/action today
- medium = useful follow-up or action this week
- low = informational only

Return JSON:
{{
  "emails": [
    {{
      "id": "EMAIL_ID",
      "summary": "short summary",
      "category": "Action Required",
      "priority": "high",
      "action_item": "Reply to recruiter",
      "deadline_hint": "Tomorrow"
    }}
  ]
}}

Emails:
{chr(10).join(lines)}
""",
        },
    ], max_tokens=2400)

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        logger.error(f"Invalid JSON from enrichment model: {raw[:300]}")
        return _fallback_enrichments(emails)

    results_map = {
        item["id"]: item
        for item in data.get("emails", [])
        if isinstance(item, dict) and item.get("id")
    }

    enrichments = []
    for email in emails:
        r = results_map.get(email.id, {})
        enrichments.append(
            EmailEnrichment(
                id=email.id,
                summary=r.get("summary", "No summary available"),
                category=r.get("category", "Other"),
                priority=r.get("priority", "low"),
                action_item=r.get("action_item", "") or "",
                deadline_hint=r.get("deadline_hint", "") or "",
            )
        )

    logger.info(f"Enriched {len(enrichments)} emails")
    return enrichments


def extract_priorities(headers: list[dict]) -> list[str]:
    """
    Extract top 5 priorities from lightweight headers.
    Expects list of dicts with 'subject', 'sender', 'snippet'.
    ONE Groq call, ~1000 tokens.
    """
    if not headers:
        return []

    lines = []
    for i, h in enumerate(headers, start=1):
        lines.append(
            f"{i}. From:{h.get('sender', '')} "
            f"Sub:{h.get('subject', '')} "
            f"Preview:{h.get('snippet', '')}"
        )

    raw = _call_llm([
        {
            "role": "system",
            "content": "You are an executive inbox triage assistant. Return ONLY valid JSON.",
        },
        {
            "role": "user",
            "content": f"""From these {len(headers)} email headers, extract the top 5 most important actions the user should address first.

Rules:
- Prefer urgent tasks, payment issues, deadlines, required responses, security alerts
- Ignore newsletters/social unless truly important
- Merge duplicates into one item
- Each item: short, concrete, action-oriented
- No vague items like "Check your inbox"

Return JSON:
{{"items":["priority 1","priority 2","priority 3","priority 4","priority 5"]}}

Emails:
{chr(10).join(lines)}
""",
        },
    ], max_tokens=900)

    try:
        data = json.loads(raw)
        items = data.get("items", [])
        if isinstance(items, list):
            return [str(item).strip() for item in items if str(item).strip()][:5]
        return []
    except json.JSONDecodeError:
        logger.error(f"Invalid JSON from priority model: {raw[:300]}")
        return []


def _fallback_enrichments(emails: list[RawEmail]) -> list[EmailEnrichment]:
    return [
        EmailEnrichment(
            id=e.id,
            summary="AI unavailable — try refreshing",
            category="Other",
            priority="low",
            action_item="",
            deadline_hint="",
        )
        for e in emails
    ]