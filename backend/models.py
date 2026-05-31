from pydantic import BaseModel
from typing import List


class RawEmail(BaseModel):
    id: str
    subject: str
    sender: str
    date: str
    body: str


class BasicEmail(BaseModel):
    id: str
    subject: str
    sender: str
    date: str
    snippet: str


class EmailPageResponse(BaseModel):
    emails: List[BasicEmail]
    page: int
    per_page: int
    total_pages: int
    total: int


class EmailEnrichment(BaseModel):
    id: str
    summary: str
    category: str
    priority: str
    action_item: str = ""
    deadline_hint: str = ""


class EnrichmentResponse(BaseModel):
    enrichments: List[EmailEnrichment]
    page: int


class AtAGlanceResponse(BaseModel):
    items: List[str]
    total_scanned: int
    fetched_at: str