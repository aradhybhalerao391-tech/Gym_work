"""Assistant, quotes, announcements and knowledge-base endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from rg_db.models import Announcement, AssistantConversation, KnowledgeArticle, MemberProfile, Quote
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import cache, ratelimit
from ..db import get_db
from ..deps import AuthContext, client_ip, request_id, require_member, require_owner
from ..errors import not_found
from ..serializers import announcement_out, article_out, assistant_message_out, dt
from ..services import engagement as svc

router = APIRouter(tags=["engagement"])


# ---------------------------------------------------------------------------
# Member assistant
# ---------------------------------------------------------------------------


def _conversation_out(c: AssistantConversation) -> dict[str, Any]:
    return {"id": str(c.id), "title": c.title, "created_at": dt(c.created_at), "updated_at": dt(c.updated_at)}


@router.get("/me/assistant/conversations")
def my_conversations(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_member),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    rows = db.scalars(
        select(AssistantConversation).where(AssistantConversation.member_user_id == ctx.user.id).order_by(AssistantConversation.updated_at.desc()).offset(offset).limit(limit)
    ).all()
    return {"data": [_conversation_out(c) for c in rows], "automated_notice": "The assistant is automated and answers from gym records and published knowledge."}


class ConversationBody(BaseModel):
    title: str | None = Field(default=None, max_length=120)


@router.post("/me/assistant/conversations", status_code=201)
def create_conversation(body: ConversationBody | None = None, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    c = svc.create_conversation(db, ctx.user, body.title if body else None)
    return _conversation_out(c)


@router.get("/me/assistant/conversations/{conversation_id}")
def get_conversation(conversation_id: uuid.UUID, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    c = svc.get_own_conversation(db, ctx.user.id, conversation_id)
    msgs = svc.conversation_messages(db, c.id)
    return {**_conversation_out(c), "messages": [assistant_message_out(m) for m in msgs], "automated": True}


class MessageBody(BaseModel):
    content: str = Field(min_length=2, max_length=1000)


@router.post("/me/assistant/conversations/{conversation_id}/messages")
def post_message(conversation_id: uuid.UUID, body: MessageBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    ratelimit.rate_limit(f"assistant:{ctx.user.id}", 20, 60)
    c = svc.get_own_conversation(db, ctx.user.id, conversation_id)
    profile = db.get(MemberProfile, ctx.user.id)
    if profile is None:
        profile = MemberProfile(user_id=ctx.user.id)
        db.add(profile)
        db.flush()
    return svc.send_message(db, ctx.user, profile, c, body.content)


# ---------------------------------------------------------------------------
# Owner quotes
# ---------------------------------------------------------------------------


def _owner_quote(db: Session, q: Quote) -> dict[str, Any]:
    out = svc.quote_payload(db, q, "EN")
    return out


@router.get("/owner/quotes")
def owner_quotes(
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    rows = db.scalars(select(Quote).order_by(Quote.created_at.desc())).all()
    data = [_owner_quote(db, q) for q in rows]
    if status and status.lower() != "all":
        key = status.lower()
        if key in ("published", "active"):
            data = [q for q in data if q["published"]]
        elif key == "scheduled":
            data = [q for q in data if q["scheduled"]]
        elif key in ("draft", "unpublished", "inactive"):
            data = [q for q in data if not q["active"] or (not q["published"] and not q["scheduled"])]
    total = len(data)
    return {"data": data[offset : offset + limit], "total": total}


class QuoteBody(BaseModel):
    text_en: str = Field(min_length=3, max_length=800)
    text_hi: str | None = Field(default=None, max_length=800)
    text_mr: str | None = Field(default=None, max_length=800)
    text_hinglish: str | None = Field(default=None, max_length=800)
    author: str | None = Field(default=None, max_length=120)
    source: str | None = Field(default=None, max_length=200)
    license: str | None = Field(default=None, max_length=120)
    image_file_id: uuid.UUID | None = None
    scheduled_for: datetime | None = None


@router.post("/owner/quotes", status_code=201)
def create_quote(body: QuoteBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    q = svc.create_quote(db, ctx.user, body.model_dump(), request_id=request_id(request), ip=client_ip(request))
    return _owner_quote(db, q)


class QuotePatch(BaseModel):
    text_en: str | None = Field(default=None, max_length=800)
    text_hi: str | None = Field(default=None, max_length=800)
    text_mr: str | None = Field(default=None, max_length=800)
    text_hinglish: str | None = Field(default=None, max_length=800)
    author: str | None = Field(default=None, max_length=120)
    source: str | None = Field(default=None, max_length=200)
    license: str | None = Field(default=None, max_length=120)
    image_file_id: uuid.UUID | None = None
    scheduled_for: datetime | None = None
    active: bool | None = None


@router.patch("/owner/quotes/{quote_id}")
def patch_quote(quote_id: uuid.UUID, body: QuotePatch, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    q = db.get(Quote, quote_id)
    if q is None:
        raise not_found("Quote not found.")
    data = {k: v for k, v in body.model_dump(exclude_unset=True).items()}
    q = svc.update_quote(db, ctx.user, q, data, request_id=request_id(request), ip=client_ip(request))
    return _owner_quote(db, q)


@router.post("/owner/quotes/{quote_id}/publish")
def publish_quote(quote_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    q = db.get(Quote, quote_id)
    if q is None:
        raise not_found("Quote not found.")
    q = svc.publish_quote(db, ctx.user, q, request_id=request_id(request), ip=client_ip(request))
    return _owner_quote(db, q)


@router.delete("/owner/quotes/{quote_id}", status_code=204)
def delete_quote(quote_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> Response:
    q = db.get(Quote, quote_id)
    if q is None:
        raise not_found("Quote not found.")
    svc.delete_quote(db, ctx.user, q, request_id=request_id(request), ip=client_ip(request))
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Owner announcements
# ---------------------------------------------------------------------------


@router.get("/owner/announcements")
def owner_announcements(ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    rows = db.scalars(select(Announcement).order_by(Announcement.created_at.desc())).all()
    return {"data": [announcement_out(a) for a in rows]}


class AnnouncementBody(BaseModel):
    title: str = Field(min_length=3, max_length=140)
    body: str = Field(min_length=5, max_length=2000)
    audience: str = Field(default="MEMBER", max_length=16)
    published_at: datetime | None = None
    expires_at: datetime | None = None


@router.post("/owner/announcements", status_code=201)
def create_announcement(body: AnnouncementBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    a = svc.create_announcement(db, ctx.user, title=body.title, body=body.body, audience=body.audience, expires_at=body.expires_at, request_id=request_id(request), ip=client_ip(request))
    cache.invalidate_announcements()
    return announcement_out(a)


class AnnouncementPatch(BaseModel):
    title: str | None = Field(default=None, max_length=140)
    body: str | None = Field(default=None, max_length=2000)
    audience: str | None = Field(default=None, max_length=16)
    active: bool | None = None
    expires_at: datetime | None = None


@router.patch("/owner/announcements/{announcement_id}")
def patch_announcement(announcement_id: uuid.UUID, body: AnnouncementPatch, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    a = db.get(Announcement, announcement_id)
    if a is None:
        raise not_found("Announcement not found.")
    a = svc.update_announcement(db, ctx.user, a, body.model_dump(exclude_unset=True), request_id=request_id(request), ip=client_ip(request))
    cache.invalidate_announcements()
    return announcement_out(a)


@router.delete("/owner/announcements/{announcement_id}", status_code=204)
def delete_announcement(announcement_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> Response:
    a = db.get(Announcement, announcement_id)
    if a is None:
        raise not_found("Announcement not found.")
    svc.delete_announcement(db, ctx.user, a, request_id=request_id(request), ip=client_ip(request))
    cache.invalidate_announcements()
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Owner knowledge base
# ---------------------------------------------------------------------------


@router.get("/owner/knowledge")
def owner_knowledge(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_owner),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    total = int(db.scalar(select(func.count()).select_from(KnowledgeArticle)) or 0)
    rows = db.scalars(select(KnowledgeArticle).order_by(KnowledgeArticle.updated_at.desc()).offset(offset).limit(limit)).all()
    return {"data": [article_out(a) for a in rows], "total": total}


class KnowledgeBody(BaseModel):
    slug: str = Field(min_length=3, max_length=100)
    title: str = Field(min_length=3, max_length=160)
    category: str = Field(default="FAQ", max_length=48)
    language: str = Field(default="EN", max_length=8)
    body: str | None = Field(default=None, max_length=20000)
    body_markdown: str | None = Field(default=None, max_length=20000)
    published: bool = True
    is_published: bool | None = None


@router.post("/owner/knowledge", status_code=201)
def create_article(body: KnowledgeBody, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    text = body.body_markdown if body.body_markdown is not None else (body.body or "")
    published = body.is_published if body.is_published is not None else body.published
    a = svc.create_article(db, ctx.user, slug=body.slug, title=body.title, category=body.category, language=body.language, body=text, published=published, request_id=request_id(request), ip=client_ip(request))
    return article_out(a)


class KnowledgePatch(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    category: str | None = Field(default=None, max_length=48)
    language: str | None = Field(default=None, max_length=8)
    body: str | None = Field(default=None, max_length=20000)
    body_markdown: str | None = Field(default=None, max_length=20000)
    published: bool | None = None
    is_published: bool | None = None


@router.patch("/owner/knowledge/{article_id}")
def patch_article(article_id: uuid.UUID, body: KnowledgePatch, request: Request, ctx: AuthContext = Depends(require_owner), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    a = db.get(KnowledgeArticle, article_id)
    if a is None:
        raise not_found("Article not found.")
    data = body.model_dump(exclude_unset=True)
    if "body_markdown" in data and "body" not in data:
        data["body"] = data.pop("body_markdown")
    if "is_published" in data and "published" not in data:
        data["published"] = data.pop("is_published")
    a = svc.update_article(db, ctx.user, a, data, request_id=request_id(request), ip=client_ip(request))
    return article_out(a)
