"""Quotes, announcements, knowledge base and the template/retrieval assistant."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any

from rg_db.models import (
    Announcement,
    AssistantConversation,
    AssistantMessage,
    EmergencyAlert,
    FileObject,
    KnowledgeArticle,
    MemberProfile,
    Plan,
    ProblemReport,
    Product,
    ProductVariant,
    Quote,
    User,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import providers
from ..common import get_setting, write_audit
from ..config import get_settings
from ..errors import conflict, not_found, unprocessable
from ..serializers import assistant_message_out, quote_out
from ..timeutil import ensure_utc, ist_today, to_ist, utcnow
from . import attendance as att_service
from . import memberships as ms

LANGUAGES = ("EN", "HI", "MR", "HINGLISH")


# ---------------------------------------------------------------------------
# Quotes & announcements
# ---------------------------------------------------------------------------


def _public_file_url(db: Session, file_id: uuid.UUID | None) -> str | None:
    if file_id is None:
        return None
    f = db.get(FileObject, file_id)
    if f is None or f.status != "READY":
        return None
    return providers.public_file_url(get_settings(), f.object_key)


def quote_payload(db: Session, q: Quote, language: str = "EN") -> dict[str, Any]:
    out = quote_out(q, language=language, image_url=_public_file_url(db, q.image_file_id))
    now = utcnow()
    out["published"] = bool(q.active and (q.publish_at is None or ensure_utc(q.publish_at) <= now))
    out["scheduled"] = bool(q.active and q.publish_at is not None and ensure_utc(q.publish_at) > now)
    return out


def quote_of_day(db: Session, language: str = "EN", today=None) -> dict[str, Any] | None:
    now = utcnow()
    rows = db.scalars(
        select(Quote).where(Quote.active.is_(True), (Quote.publish_at.is_(None)) | (Quote.publish_at <= now)).order_by(Quote.created_at)
    ).all()
    if not rows:
        return None
    day = today or ist_today(now)
    q = rows[day.toordinal() % len(rows)]
    return quote_payload(db, q, language)


def create_quote(db: Session, owner: User, data: dict[str, Any], request_id: str | None = None, ip: str | None = None) -> Quote:
    text_en = (data.get("text_en") or "").strip()
    if len(text_en) < 3 or len(text_en) > 800:
        raise unprocessable("INVALID_TEXT", "English quote text is required (3–800 characters).")
    author = (data.get("author") or "").strip() or None
    source = (data.get("source") or "").strip() or None
    license_ = (data.get("license") or "").strip() or None
    if author and author.lower() not in ("royal gym", "royal gym team", "unknown") and (not source or not license_):
        raise unprocessable("ATTRIBUTION_REQUIRED", "Quotes by an external author need a source and license note.")
    image_file_id = data.get("image_file_id")
    if image_file_id is not None:
        f = db.get(FileObject, image_file_id)
        if f is None or f.status != "READY" or f.purpose != "QUOTE_IMAGE":
            raise unprocessable("INVALID_IMAGE", "Upload a quote image first (purpose QUOTE_IMAGE).")
    scheduled_for = data.get("scheduled_for")
    publish_at = ensure_utc(scheduled_for) if scheduled_for else None
    q = Quote(
        text_en=text_en,
        text_hi=(data.get("text_hi") or "").strip() or None,
        text_mr=(data.get("text_mr") or "").strip() or None,
        text_hinglish=(data.get("text_hinglish") or "").strip() or None,
        author=author,
        source=source,
        license=license_,
        image_file_id=image_file_id,
        active=True,
        publish_at=publish_at,
        created_by=owner.id,
    )
    db.add(q)
    db.flush()
    write_audit(db, owner, "quote.created", entity_type="quote", entity_id=q.id, after={"author": author, "scheduled": publish_at is not None}, request_id=request_id, ip=ip)
    return q


def update_quote(db: Session, owner: User, q: Quote, data: dict[str, Any], request_id: str | None = None, ip: str | None = None) -> Quote:
    before = {"text_en": q.text_en[:80], "active": q.active, "author": q.author}
    for field in ("text_en", "text_hi", "text_mr", "text_hinglish", "author", "source", "license"):
        if field in data:
            value = (data[field] or "").strip() or None
            if field == "text_en" and (not value or len(value) < 3):
                raise unprocessable("INVALID_TEXT", "English quote text is required (3–800 characters).")
            setattr(q, field, value)
    if q.author and q.author.lower() not in ("royal gym", "royal gym team", "unknown") and (not q.source or not q.license):
        raise unprocessable("ATTRIBUTION_REQUIRED", "Quotes by an external author need a source and license note.")
    if "image_file_id" in data:
        fid = data["image_file_id"]
        if fid is not None:
            try:
                fid = uuid.UUID(str(fid))
            except Exception as exc:
                raise unprocessable("INVALID_IMAGE", "Invalid image reference.") from exc
            f = db.get(FileObject, fid)
            if f is None or f.status != "READY" or f.purpose != "QUOTE_IMAGE":
                raise unprocessable("INVALID_IMAGE", "Upload a quote image first (purpose QUOTE_IMAGE).")
        q.image_file_id = fid
    if "scheduled_for" in data:
        q.publish_at = ensure_utc(data["scheduled_for"]) if data["scheduled_for"] else None
    if "active" in data and data["active"] is not None:
        q.active = bool(data["active"])
    q.updated_at = utcnow()
    write_audit(db, owner, "quote.updated", entity_type="quote", entity_id=q.id, before=before, after={"active": q.active, "author": q.author}, request_id=request_id, ip=ip)
    db.flush()
    return q


def publish_quote(db: Session, owner: User, q: Quote, request_id: str | None = None, ip: str | None = None) -> Quote:
    now = utcnow()
    q.active = True
    q.publish_at = now
    q.updated_at = now
    write_audit(db, owner, "quote.published", entity_type="quote", entity_id=q.id, after={"publish_at": now.isoformat()}, request_id=request_id, ip=ip)
    db.flush()
    return q


def delete_quote(db: Session, owner: User, q: Quote, request_id: str | None = None, ip: str | None = None) -> None:
    q.active = False
    q.updated_at = utcnow()
    write_audit(db, owner, "quote.unpublished", entity_type="quote", entity_id=q.id, after={"active": False}, request_id=request_id, ip=ip)
    db.flush()


def create_announcement(db: Session, owner: User, *, title: str, body: str, audience: str, expires_at: datetime | None, request_id: str | None = None, ip: str | None = None) -> Announcement:
    title = (title or "").strip()
    body = (body or "").strip()
    audience = (audience or "MEMBER").upper()
    if audience not in ("MEMBER", "PUBLIC", "ALL"):
        raise unprocessable("INVALID_AUDIENCE", "Audience must be MEMBER, PUBLIC or ALL.")
    if len(title) < 3 or len(title) > 140:
        raise unprocessable("INVALID_TITLE", "Title must be 3–140 characters.")
    if len(body) < 5 or len(body) > 2000:
        raise unprocessable("INVALID_BODY", "Body must be 5–2000 characters.")
    if expires_at is not None and ensure_utc(expires_at) <= utcnow():
        raise unprocessable("INVALID_EXPIRY", "Expiry must be in the future.")
    a = Announcement(title=title, body=body, audience=audience, active=True, expires_at=ensure_utc(expires_at) if expires_at else None, created_by=owner.id)
    db.add(a)
    db.flush()
    write_audit(db, owner, "announcement.created", entity_type="announcement", entity_id=a.id, after={"title": title, "audience": audience}, request_id=request_id, ip=ip)
    return a


def update_announcement(db: Session, owner: User, a: Announcement, data: dict[str, Any], request_id: str | None = None, ip: str | None = None) -> Announcement:
    before = {"title": a.title, "active": a.active}
    if "title" in data and data["title"] is not None:
        title = data["title"].strip()
        if len(title) < 3:
            raise unprocessable("INVALID_TITLE", "Title must be at least 3 characters.")
        a.title = title[:140]
    if "body" in data and data["body"] is not None:
        if len(data["body"].strip()) < 5:
            raise unprocessable("INVALID_BODY", "Body must be at least 5 characters.")
        a.body = data["body"].strip()[:2000]
    if "audience" in data and data["audience"] is not None:
        aud = data["audience"].upper()
        if aud not in ("MEMBER", "PUBLIC", "ALL"):
            raise unprocessable("INVALID_AUDIENCE", "Audience must be MEMBER, PUBLIC or ALL.")
        a.audience = aud
    if "active" in data and data["active"] is not None:
        a.active = bool(data["active"])
    if "expires_at" in data:
        a.expires_at = ensure_utc(data["expires_at"]) if data["expires_at"] else None
    write_audit(db, owner, "announcement.updated", entity_type="announcement", entity_id=a.id, before=before, after={"title": a.title, "active": a.active}, request_id=request_id, ip=ip)
    db.flush()
    return a


def delete_announcement(db: Session, owner: User, a: Announcement, request_id: str | None = None, ip: str | None = None) -> None:
    a.active = False
    write_audit(db, owner, "announcement.deleted", entity_type="announcement", entity_id=a.id, after={"active": False}, request_id=request_id, ip=ip)
    db.flush()


def member_announcements(db: Session) -> list[Announcement]:
    now = utcnow()
    return list(
        db.scalars(
            select(Announcement)
            .where(Announcement.active.is_(True), Announcement.audience.in_(("MEMBER", "ALL")), (Announcement.expires_at.is_(None)) | (Announcement.expires_at > now))
            .order_by(Announcement.created_at.desc())
        ).all()
    )


def public_announcements(db: Session) -> list[Announcement]:
    now = utcnow()
    return list(
        db.scalars(
            select(Announcement)
            .where(Announcement.active.is_(True), Announcement.audience.in_(("PUBLIC", "ALL")), (Announcement.expires_at.is_(None)) | (Announcement.expires_at > now))
            .order_by(Announcement.created_at.desc())
        ).all()
    )


# ---------------------------------------------------------------------------
# Knowledge base
# ---------------------------------------------------------------------------


def _slug_ok(slug: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{1,78}[a-z0-9]", slug or ""))


def create_article(db: Session, owner: User, *, slug: str, title: str, category: str, language: str, body: str, published: bool, request_id: str | None = None, ip: str | None = None) -> KnowledgeArticle:
    slug = (slug or "").strip().lower()
    if not _slug_ok(slug):
        raise unprocessable("INVALID_SLUG", "Slug must be 3–80 lowercase letters, numbers or hyphens.")
    if len((title or "").strip()) < 3:
        raise unprocessable("INVALID_TITLE", "Title must be at least 3 characters.")
    if len((body or "").strip()) < 10:
        raise unprocessable("INVALID_BODY", "Article body must be at least 10 characters.")
    if db.scalar(select(KnowledgeArticle.id).where(KnowledgeArticle.slug == slug)) is not None:
        raise conflict("SLUG_EXISTS", "An article with this slug already exists.")
    a = KnowledgeArticle(
        slug=slug,
        title=title.strip()[:160],
        category=(category or "FAQ").strip().upper()[:48] or "FAQ",
        language=((language or "EN").upper())[:8],
        body=body.strip(),
        published=bool(published),
    )
    db.add(a)
    db.flush()
    write_audit(db, owner, "knowledge.created", entity_type="knowledge_article", entity_id=a.id, after={"slug": slug, "published": a.published}, request_id=request_id, ip=ip)
    return a


def update_article(db: Session, owner: User, a: KnowledgeArticle, data: dict[str, Any], request_id: str | None = None, ip: str | None = None) -> KnowledgeArticle:
    before = {"title": a.title, "published": a.published}
    if "title" in data and data["title"] is not None:
        if len(data["title"].strip()) < 3:
            raise unprocessable("INVALID_TITLE", "Title must be at least 3 characters.")
        a.title = data["title"].strip()[:160]
    if "category" in data and data["category"] is not None:
        a.category = data["category"].strip().upper()[:48] or "FAQ"
    if "language" in data and data["language"] is not None:
        a.language = data["language"].strip().upper()[:8] or "EN"
    if "body" in data and data["body"] is not None:
        if len(data["body"].strip()) < 10:
            raise unprocessable("INVALID_BODY", "Article body must be at least 10 characters.")
        a.body = data["body"].strip()
    if "published" in data and data["published"] is not None:
        a.published = bool(data["published"])
    a.updated_at = utcnow()
    write_audit(db, owner, "knowledge.updated", entity_type="knowledge_article", entity_id=a.id, before=before, after={"title": a.title, "published": a.published}, request_id=request_id, ip=ip)
    db.flush()
    return a


# ---------------------------------------------------------------------------
# Assistant (deterministic intents + keyword retrieval; no generative claims)
# ---------------------------------------------------------------------------

STOPWORDS = {"the", "and", "for", "with", "how", "what", "when", "where", "why", "can", "you", "your", "are", "is", "my", "me", "i", "a", "an", "to", "of", "in", "on", "do", "does", "about", "please", "tell"}


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {w for w in words if len(w) >= 3 and w not in STOPWORDS} or set(words)


def _has(text: str, *words: str) -> bool:
    return any(w in text for w in words)


def _fmt_date(d) -> str:
    return d.strftime("%d %b %Y") if d else "—"


def _answer_membership(db: Session, member: User) -> tuple[str, list[dict[str, Any]]]:
    today = ist_today()
    ms.sync_member_statuses(db, member.id, today)
    summ = ms.summary(db, member.id, today)
    cur, eff, sched = summ["current"], summ["current_status"], summ["scheduled"]
    cite = [{"type": "account_data", "label": "Your membership record"}]
    if eff == "ACTIVE" and cur is not None:
        days = (cur.ends_on - today).days + 1
        msg = f"Your {cur.plan_name} membership is active from {_fmt_date(cur.starts_on)} to {_fmt_date(cur.ends_on)} — {days} day{'s' if days != 1 else ''} remaining."
        if sched is not None:
            msg += f" You also have a scheduled {sched.plan_name} membership starting {_fmt_date(sched.starts_on)} and ending {_fmt_date(sched.ends_on)}."
        msg += " You can renew early from the Membership page; the new period starts after your current one ends."
    elif eff == "SUSPENDED" and cur is not None:
        msg = f"Your {cur.plan_name} membership is currently suspended. Check-in is blocked until the gym team resolves it. Please contact the gym desk."
    elif eff == "SCHEDULED" and cur is not None:
        msg = f"Your {cur.plan_name} membership is scheduled to start on {_fmt_date(cur.starts_on)} and end on {_fmt_date(cur.ends_on)}."
    elif eff == "EXPIRED" and cur is not None:
        msg = f"Your {cur.plan_name} membership expired on {_fmt_date(cur.ends_on)}. Renew from the Membership page to start a new period from today."
    else:
        msg = "You don't have a membership on record yet. Open the Membership page to choose a plan and activate it after payment."
    return msg, cite


def _answer_plans(db: Session) -> tuple[str, list[dict[str, Any]]]:
    plans = list(db.scalars(select(Plan).where(Plan.active.is_(True)).order_by(Plan.sort_order)).all())
    if not plans:
        return "No membership plans are currently published. Please ask the gym desk for current pricing.", []
    parts = [f"{p.name}: ₹{p.price:.0f} for {p.duration_days} days" for p in plans]
    return "Current plans are — " + "; ".join(parts) + ". Prices and dates are confirmed by the server at checkout.", [{"type": "account_data", "label": "Active plans in the gym database"}]


def _answer_attendance(db: Session, member: User) -> tuple[str, list[dict[str, Any]]]:
    state = att_service.today_state(db, member)
    today = state["today"]
    a = state["attendance"]
    cite = [{"type": "account_data", "label": "Your attendance record for today"}]
    if a is None:
        base = "You have no attendance recorded for today."
        if state["prompt"] is not None and state["prompt"].response is None:
            base += " The end-of-day self-report prompt is open on your Attendance page."
        elif not state["eligible"]:
            base += " Check-in needs an active membership."
    elif a.status == "VERIFIED":
        base = f"Today ({_fmt_date(today)}) is recorded as a VERIFIED gym visit at {to_ist(a.checked_in_at).strftime('%I:%M %p IST')}."
    elif a.status == "SELF_REPORTED":
        base = "Today is recorded as SELF-REPORTED. That is not a verified gym visit and does not count toward your verified streak. Scan the desk QR code before leaving to upgrade it to verified."
    else:
        base = f"Today's attendance is marked {a.status}."
    ttl = int(get_setting(db, "qr_ttl_seconds", 60))
    base += f" To verify a visit, ask the desk to display the check-in code (it expires every {ttl} seconds) and enter it on the Attendance page. Self-report prompts open after {int(get_setting(db, 'self_report_cutoff_hour', 20))}:00 IST and are always labelled unverified."
    return base, cite


def _answer_merch(db: Session) -> tuple[str, list[dict[str, Any]]]:
    products = list(db.scalars(select(Product).where(Product.active.is_(True)).order_by(Product.created_at)).all())
    if not products:
        return "No merchandise is published right now. Check the Merchandise page later.", []
    parts = []
    for p in products:
        vs = list(db.scalars(select(ProductVariant).where(ProductVariant.product_id == p.id, ProductVariant.active.is_(True)).order_by(ProductVariant.price)).all())
        if not vs:
            parts.append(f"{p.name}: no sizes published")
        else:
            sizes = ", ".join(f"{v.size} ₹{v.price:.0f} ({max(v.stock_on_hand - v.stock_reserved, 0)} available)" for v in vs)
            parts.append(f"{p.name}: {sizes}")
    return "Merchandise currently listed — " + "; ".join(parts) + ". Orders reserve stock for pickup and are paid at the desk.", [{"type": "account_data", "label": "Published merchandise catalogue"}]


def _answer_reports(db: Session, member: User) -> tuple[str, list[dict[str, Any]]]:
    open_count = db.scalar(select(func.count()).select_from(ProblemReport).where(ProblemReport.member_user_id == member.id, ProblemReport.status.in_(("OPEN", "IN_REVIEW")))) or 0
    return (
        f"You have {int(open_count)} open problem report{'s' if open_count != 1 else ''}. To raise a new one, open Fitness → Report an issue, choose a category, describe the problem and attach a photo if useful. The gym team replies and you get a notification when it is resolved.",
        [{"type": "account_data", "label": "Your reports"}],
    )


def _answer_emergency(db: Session) -> tuple[str, list[dict[str, Any]]]:
    cutoff = utcnow() - timedelta(hours=24)
    alert = db.scalar(select(EmergencyAlert).where(EmergencyAlert.status.in_(("SENT", "PARTIAL", "SENDING")), EmergencyAlert.created_at >= cutoff).order_by(EmergencyAlert.created_at.desc()).limit(1))
    msg = "If you are in immediate danger, contact gym staff and call emergency services (112) right now."
    cite: list[dict[str, Any]] = []
    if alert is not None:
        msg = f"Latest gym alert ({alert.severity}): {alert.title} — {alert.message} " + msg
        cite.append({"type": "account_data", "label": "Latest emergency alert"})
    else:
        msg += " There is no active gym emergency alert in the last 24 hours."
    return msg, cite


def _retrieve_articles(db: Session, query: str) -> tuple[str | None, list[dict[str, Any]]]:
    q_tokens = _tokens(query)
    if not q_tokens:
        return None, []
    articles = list(db.scalars(select(KnowledgeArticle).where(KnowledgeArticle.published.is_(True)).order_by(KnowledgeArticle.updated_at.desc())).all())
    best: tuple[float, KnowledgeArticle | None] = (0.0, None)
    ql = query.lower()
    for a in articles:
        title_tokens = _tokens(a.title)
        body_tokens = _tokens(a.body)
        overlap_title = len(q_tokens & title_tokens)
        overlap_body = len(q_tokens & body_tokens)
        score = overlap_title * 2.5 + overlap_body * 1.0
        if a.title.lower() in ql:
            score += 5
        if score > best[0]:
            best = (score, a)
    score, article = best
    if article is None or score < 2.0:
        return None, []
    body = article.body.strip()
    excerpt = body if len(body) <= 1200 else body[:1197].rsplit(" ", 1)[0] + "…"
    return excerpt, [{"type": "knowledge_article", "id": str(article.id), "slug": article.slug, "title": article.title}]


def answer_question(db: Session, member: User, profile: MemberProfile, content: str) -> dict[str, Any]:
    text = (content or "").strip()
    lower = text.lower()
    citations: list[dict[str, Any]] = []
    intent = "fallback"
    first_name = member.full_name.split(" ")[0]

    if len(text) < 2:
        return {"intent": "unknown", "content": "Please type a question about your membership, attendance, payments or the gym.", "citations": []}

    if _has(lower, "emergency", "fire", "evacuate", "danger", "unsafe", "alert", "emergency alert"):
        intent = "emergency"
        reply, citations = _answer_emergency(db)
    elif re.fullmatch(r"(hi|hii+|hello|hey|namaste|namaskar|hola)[!. ]*", lower.strip()) or _has(lower, "good morning", "good evening", "good afternoon"):
        intent = "greeting"
        reply = f"Hello {first_name}! I'm the ROYAL GYM automated assistant. I can look up your membership, attendance, plans, merchandise and published gym information. What would you like to know?"
    elif _has(lower, "qr", "check in", "check-in", "checkin", "self report", "self-report", "attendance", "streak", "aajaya", "aaya"):
        intent = "attendance"
        reply, citations = _answer_attendance(db, member)
    elif _has(lower, "my membership", "membership status", "membership expire", "membership expiring", "expire", "expiring", "renew", "renewal", "subscription", "meri membership", "plan active", "active plan", "suspended"):
        intent = "membership_status"
        reply, citations = _answer_membership(db, member)
    elif _has(lower, "price", "cost", "fee", "fees", "charges", "how much", "plan", "plans", "monthly", "quarterly", "kitna"):
        intent = "plans"
        reply, citations = _answer_plans(db)
    elif _has(lower, "tshirt", "t-shirt", "tee", "merch", "merchandise", "order", "pickup", "size", "stock"):
        intent = "merchandise"
        reply, citations = _answer_merch(db)
    elif _has(lower, "complaint", "report", "problem", "issue", "broken", "equipment", "hygiene", "clean", "trainer"):
        intent = "reports"
        reply, citations = _answer_reports(db, member)
    elif _has(lower, "privacy", "private", "photo", "photos", "progress", "sharing", "share"):
        intent = "privacy"
        kb, citations = _retrieve_articles(db, text)
        reply = kb or (
            f"Your progress sharing setting is currently {profile.progress_sharing}. PRIVATE means only you can see progress entries and photos; SUMMARY lets gym owners see measurements but not photos; PHOTOS also lets them request short-lived photo links. You can change this and review access in Profile → Privacy."
        )
        if not citations:
            citations = [{"type": "account_data", "label": "Your privacy settings"}]
    else:
        kb, citations = _retrieve_articles(db, text)
        if kb:
            intent = "knowledge"
            reply = kb
        else:
            intent = "unknown"
            reply = "I'm an automated assistant and I couldn't find this in the gym's published information, so I won't guess. Please ask the gym desk, or submit a report from Fitness → Report an issue and the team will reply."

    return {"intent": intent, "content": reply, "citations": citations}


def create_conversation(db: Session, member: User, title: str | None = None) -> AssistantConversation:
    c = AssistantConversation(member_user_id=member.id, title=(title or "New conversation").strip()[:120] or "New conversation")
    db.add(c)
    db.flush()
    return c


def get_own_conversation(db: Session, member_id: uuid.UUID, conversation_id: uuid.UUID) -> AssistantConversation:
    c = db.get(AssistantConversation, conversation_id)
    if c is None or c.member_user_id != member_id:
        raise not_found("Conversation not found.")
    return c


def conversation_messages(db: Session, conversation_id: uuid.UUID) -> list[AssistantMessage]:
    return list(db.scalars(select(AssistantMessage).where(AssistantMessage.conversation_id == conversation_id).order_by(AssistantMessage.created_at, AssistantMessage.id)).all())


def send_message(db: Session, member: User, profile: MemberProfile, conversation: AssistantConversation, content: str) -> dict[str, Any]:
    content = (content or "").strip()
    if len(content) < 2 or len(content) > 1000:
        raise unprocessable("INVALID_MESSAGE", "Message must be 2–1000 characters.")
    now = utcnow()
    # Explicit, strictly increasing timestamps keep USER -> ASSISTANT ordering deterministic
    # (the database default timestamp is the transaction start time for both rows).
    user_msg = AssistantMessage(conversation_id=conversation.id, role="USER", content=content, citations=None, created_at=now)
    db.add(user_msg)
    result = answer_question(db, member, profile, content)
    assistant_msg = AssistantMessage(conversation_id=conversation.id, role="ASSISTANT", content=result["content"], citations=result["citations"], created_at=now + timedelta(microseconds=1))
    db.add(assistant_msg)
    if conversation.title == "New conversation":
        conversation.title = content[:60]
    conversation.updated_at = now
    db.flush()
    return {"conversation_id": str(conversation.id), "intent": result["intent"], "automated": True, "user_message": assistant_message_out(user_msg), "assistant_message": {**assistant_message_out(assistant_msg), "intent": result["intent"]}}
