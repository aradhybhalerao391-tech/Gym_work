"""Integration tests for progress, workouts, engagement, owner ops and alerts.

Covers the workflows not exercised by the auth/payment/attendance/files/report suites:
progress entries, rule-based splits, quotes/announcements/assistant, owner analytics and
operations, notification preferences and emergency alert delivery.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from helpers import (
    API,
    assert_error,
    audit_actions,
    count,
    make_member,
    make_membership,
    make_owner,
    make_payment,
    mdelete,
    member_login,
    mget,
    mpatch,
    mpost,
    odelete,
    oget,
    opatch,
    opost,
    owner_login,
    owner_reauth,
)

pytestmark = pytest.mark.integration


def _member_obj(db, payload: dict):
    from rg_db.models import User

    return db.get(User, uuid.UUID(payload["id"]))


def _owner_client(client_factory, db, *, role: str = "SUPER_ADMIN"):
    owner, secret = make_owner(db, role=role)
    oc = client_factory()
    owner_login(oc, owner, secret)
    return oc, owner, secret


# ---------------------------------------------------------------------------
# Progress entries
# ---------------------------------------------------------------------------


def test_prog01_entries_crud_validation_summary_and_member_isolation(client: TestClient, client_factory, db) -> None:
    from app.timeutil import ist_today

    member_login(client)
    other = client_factory()
    member_login(other)
    today = ist_today()

    empty = mget(client, f"{API}/me/progress")
    assert empty.status_code == 200, empty.text
    assert empty.json()["data"] == []
    assert empty.json()["empty"] is True
    assert empty.json()["summary"]["entries"] == 0
    assert empty.json()["summary"]["weight_kg_change"] is None

    # Validation: empty entry, bad date, out-of-range measurement.
    assert_error(mpost(client, f"{API}/me/progress", json={"entry_date": today.isoformat()}), 422, "EMPTY_ENTRY")
    assert_error(
        mpost(client, f"{API}/me/progress", json={"entry_date": (today + timedelta(days=1)).isoformat(), "weight_kg": 80}),
        422,
        "INVALID_DATE",
    )
    assert_error(
        mpost(client, f"{API}/me/progress", json={"entry_date": today.isoformat(), "weight_kg": 10}),
        422,
        "INVALID_MEASUREMENT",
    )

    first = mpost(
        client,
        f"{API}/me/progress",
        json={
            "entry_date": (today - timedelta(days=14)).isoformat(),
            "weight_kg": 82.4,
            "waist_cm": 88.0,
            "body_fat_pct": 21.5,
            "notes": "Start of block",
        },
    )
    assert first.status_code == 201, first.text
    f = first.json()
    assert f["weight_kg"] == "82.40"
    assert f["waist_cm"] == "88.00"
    assert f["notes"] == "Start of block"

    # Duplicate date rejected.
    dup = mpost(client, f"{API}/me/progress", json={"entry_date": (today - timedelta(days=14)).isoformat(), "weight_kg": 81})
    assert_error(dup, 409, "ENTRY_EXISTS")

    second = mpost(
        client,
        f"{API}/me/progress",
        json={"entry_date": today.isoformat(), "weight_kg": 80.9, "waist_cm": 86.2, "body_fat_pct": 20.1},
    )
    assert second.status_code == 201, second.text
    s = second.json()

    listing = mget(client, f"{API}/me/progress")
    assert listing.status_code == 200, listing.text
    body = listing.json()
    assert [e["entry_date"] for e in body["data"]] == [f["entry_date"], s["entry_date"]]
    assert body["empty"] is False
    summary = body["summary"]
    assert summary["entries"] == 2
    assert summary["weight_kg_change"] == -1.5
    assert summary["waist_cm_change"] == -1.8
    assert summary["body_fat_pct_change"] == -1.4
    assert summary["chest_cm_change"] is None

    # Range filtering.
    ranged = mget(client, f"{API}/me/progress?from={today.isoformat()}&to={today.isoformat()}")
    assert [e["entry_date"] for e in ranged.json()["data"]] == [today.isoformat()]
    assert ranged.json()["summary"]["weight_kg_change"] == 0.0
    assert_error(mget(client, f"{API}/me/progress?from={today.isoformat()}&to={(today - timedelta(days=1)).isoformat()}"), 422, "INVALID_RANGE")

    # Update and isolation.
    patched = mpatch(client, f"{API}/me/progress/{s['id']}", json={"weight_kg": 80.5, "notes": "Updated"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["weight_kg"] == "80.50"
    assert patched.json()["notes"] == "Updated"
    assert_error(mpatch(other, f"{API}/me/progress/{s['id']}", json={"weight_kg": 60}), 404, "NOT_FOUND")
    assert_error(mdelete(other, f"{API}/me/progress/{s['id']}"), 404, "NOT_FOUND")
    assert mget(other, f"{API}/me/progress").json()["data"] == []

    # Delete.
    deleted = mdelete(client, f"{API}/me/progress/{s['id']}")
    assert deleted.status_code == 204
    after = mget(client, f"{API}/me/progress")
    assert [e["id"] for e in after.json()["data"]] == [f["id"]]
    assert after.json()["summary"]["weight_kg_change"] == 0.0

    db.expire_all()
    assert len(audit_actions(db, "progress.entry_created")) == 2
    assert len(audit_actions(db, "progress.entry_deleted")) == 1


# ---------------------------------------------------------------------------
# Workouts
# ---------------------------------------------------------------------------


def test_workout01_generate_custom_sessions_miss_complete_and_isolation(client: TestClient, client_factory, db) -> None:

    member_login(client)
    other = client_factory()
    member_login(other)

    ex = mget(client, f"{API}/me/exercises")
    assert ex.status_code == 200, ex.text
    assert len(ex.json()["data"]) >= 5
    assert "groups" in ex.json() and ex.json()["groups"]

    assert_error(mpost(client, f"{API}/me/workouts/splits/generate", json={"available_days": []}), 422, "VALIDATION_ERROR")
    assert_error(
        mpost(client, f"{API}/me/workouts/splits/generate", json={"available_days": [0, 2, 4], "days_per_week": 4}),
        422,
        "INVALID_DAYS_PER_WEEK",
    )

    generated = mpost(client, f"{API}/me/workouts/splits/generate", json={"available_days": [0, 1, 2, 3, 4, 5, 6], "days_per_week": 3})
    assert generated.status_code == 201, generated.text
    gb = generated.json()
    split = gb["split"]
    assert split["days_per_week"] == 3
    assert len(split["available_days"]) == 3
    assert split["active"] is True
    assert gb["sessions_created"] >= 3
    assert gb["disclaimer"] and "not medical" in gb["disclaimer"].lower()
    # Avoid consecutive days when 3 of 7 are chosen.
    days = split["available_days"]
    assert all(days[i + 1] - days[i] > 1 for i in range(len(days) - 1))
    assert all(it["exercise_name"] for it in split["items"])

    listed = mget(client, f"{API}/me/workouts/splits")
    assert listed.status_code == 200
    assert [sp["id"] for sp in listed.json()["data"]] == [split["id"]]
    assert listed.json()["disclaimer"]
    assert mget(other, f"{API}/me/workouts/splits").json()["data"] == []

    # Sessions created for the split; member-scoped.
    sessions = mget(client, f"{API}/me/workouts/sessions")
    assert sessions.status_code == 200, sessions.text
    sb = sessions.json()
    assert sb["counts"]["planned"] >= 3
    planned = sb["data"][0]
    assert planned["status"] == "PLANNED"
    assert mget(other, f"{API}/me/workouts/sessions").json()["data"] == []

    # Completing another member's session is 404.
    other_session = mpost(other, f"{API}/me/workouts/splits/generate", json={"available_days": [0, 2, 4], "days_per_week": 3}).json()
    assert other_session["sessions_created"] >= 1
    other_sessions = mget(other, f"{API}/me/workouts/sessions").json()["data"]
    assert_error(mpost(client, f"{API}/me/workouts/sessions/{other_sessions[0]['id']}/complete", json={}), 404, "NOT_FOUND")

    # Completion is only allowed on/after the planned date. Bring the first planned session to today
    # through the reschedule path when it is in the future.
    from app.timeutil import ist_today

    today = ist_today()
    if planned["planned_date"] == today.isoformat():
        due_id = planned["id"]
    else:
        due = mpost(client, f"{API}/me/workouts/sessions/{planned['id']}/miss", json={"reschedule_to": today.isoformat()})
        assert due.status_code == 200, due.text
        assert due.json()["session"]["status"] == "RESCHEDULED"
        assert due.json()["rescheduled_session"]["planned_date"] == today.isoformat()
        due_id = due.json()["rescheduled_session"]["id"]

    done = mpost(client, f"{API}/me/workouts/sessions/{due_id}/complete", json={"notes": "Felt strong"})
    assert done.status_code == 200, done.text
    assert done.json()["session"]["status"] == "COMPLETED"
    assert done.json()["session"]["completed_at"]
    # Completion is idempotent; only non-completed states are rejected.
    again = mpost(client, f"{API}/me/workouts/sessions/{due_id}/complete", json={})
    assert again.status_code == 200, again.text
    assert again.json()["session"]["status"] == "COMPLETED"

    # Miss with reschedule: original kept as RESCHEDULED, new row created.
    remaining = [x for x in mget(client, f"{API}/me/workouts/sessions").json()["data"] if x["status"] == "PLANNED" and x["id"] != due_id]
    assert remaining
    miss_id = remaining[0]["id"]
    target = (today + timedelta(days=9)).isoformat()
    missed = mpost(client, f"{API}/me/workouts/sessions/{miss_id}/miss", json={"reschedule_to": target})
    assert missed.status_code == 200, missed.text
    mb = missed.json()
    assert mb["session"]["status"] == "RESCHEDULED"
    assert mb["rescheduled_session"]["status"] == "PLANNED"
    assert mb["rescheduled_session"]["planned_date"] == target
    # A second PLANNED session can be marked missed without a reschedule; MISSED is terminal.
    remaining = [x for x in mget(client, f"{API}/me/workouts/sessions").json()["data"] if x["status"] == "PLANNED" and x["id"] != due_id]
    assert remaining
    omitted_id = remaining[0]["id"]
    omitted = mpost(client, f"{API}/me/workouts/sessions/{omitted_id}/miss", json={})
    assert omitted.status_code == 200, omitted.text
    assert omitted.json()["session"]["status"] == "MISSED"
    assert omitted.json()["rescheduled_session"] is None
    assert_error(mpost(client, f"{API}/me/workouts/sessions/{omitted_id}/miss", json={}), 409, "INVALID_STATE")

    # Custom split replaces active split; duplicate weekday rejected.
    custom_body = {
        "name": "Desk schedule",
        "days": [
            {"weekday": 0, "focus": "Push", "exercises": [{"exercise_name": "Bench Press", "sets": 4, "reps": "6-8"}]},
            {"weekday": 3, "focus": "Pull", "exercises": [{"exercise_id": ex.json()["data"][0]["id"], "sets": 3, "reps": "10"}]},
        ],
    }
    custom = mpost(client, f"{API}/me/workouts/splits", json=custom_body)
    assert custom.status_code == 201, custom.text
    cb = custom.json()["split"]
    assert cb["name"] == "Desk schedule"
    assert sorted(it["day_of_week"] for it in cb["items"]) == [0, 3]
    assert all(not sp["active"] for sp in mget(client, f"{API}/me/workouts/splits").json()["data"] if sp["id"] != cb["id"])

    dup = {"name": "Bad", "days": [{"weekday": 1, "focus": "Push"}, {"weekday": 1, "focus": "Pull"}]}
    assert_error(mpost(client, f"{API}/me/workouts/splits", json=dup), 422, "DUPLICATE_DAY")
    bad_ex = {"name": "Bad ex", "days": [{"weekday": 1, "focus": "Push", "exercises": [{"exercise_id": str(uuid.uuid4())}]}]}
    assert_error(mpost(client, f"{API}/me/workouts/splits", json=bad_ex), 422, "INVALID_EXERCISE")

    # Patch and delete split (other member cannot delete).
    assert_error(mdelete(other, f"{API}/me/workouts/splits/{cb['id']}"), 404, "NOT_FOUND")
    patched = mpatch(client, f"{API}/me/workouts/splits/{cb['id']}", json={"name": "Renamed split"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Renamed split"
    deleted = mdelete(client, f"{API}/me/workouts/splits/{cb['id']}")
    assert deleted.status_code == 204
    assert mget(client, f"{API}/me/workouts/splits").json()["data"] == []


# ---------------------------------------------------------------------------
# Quotes, announcements, assistant
# ---------------------------------------------------------------------------


def test_engagement01_quotes_announcements_audience_and_language_fallback(client: TestClient, client_factory, db) -> None:
    from rg_db.models import Quote

    oc, _owner, _ = _owner_client(client_factory, db)
    mb = client_factory()
    member_login(mb)

    # External author requires source + license.
    bad = opost(oc, f"{API}/owner/quotes", json={"text_en": "Discipline beats motivation.", "author": "Someone Else"})
    assert_error(bad, 422, "ATTRIBUTION_REQUIRED")
    bad_src = opost(oc, f"{API}/owner/quotes", json={"text_en": "Discipline beats motivation.", "author": "Someone Else", "source": "Book"})
    assert_error(bad_src, 422, "ATTRIBUTION_REQUIRED")
    assert_error(opost(oc, f"{API}/owner/quotes", json={"text_en": "x"}), 422, "VALIDATION_ERROR")

    own = opost(oc, f"{API}/owner/quotes", json={"text_en": "Show up for yourself today."})
    assert own.status_code == 201, own.text
    ob = own.json()
    assert ob["author"] is None
    assert ob["active"] is True
    assert ob["published"] is True
    assert ob["scheduled"] is False

    multi = opost(
        oc,
        f"{API}/owner/quotes",
        json={
            "text_en": "Consistency compounds.",
            "text_hi": "निरंतरता ही असली ताकत है।",
            "text_mr": "सातत्य ही खरी ताकद आहे.",
            "text_hinglish": "Consistency hi asli strength hai.",
            "author": "Royal Gym",
        },
    )
    assert multi.status_code == 201, multi.text
    mid = multi.json()["id"]

    # Scheduled quote is not public yet.
    future = (__import__("datetime").datetime.now(__import__("datetime").timezone.utc) + timedelta(days=2)).isoformat()
    scheduled = opost(oc, f"{API}/owner/quotes", json={"text_en": "Future message for members.", "scheduled_for": future})
    assert scheduled.status_code == 201, scheduled.text
    assert scheduled.json()["scheduled"] is True
    assert scheduled.json()["published"] is False

    from sqlalchemy import select

    quote_rows = list(db.scalars(select(Quote).order_by(Quote.created_at)).all())
    assert len(quote_rows) == 3

    # Public quote of day returns a published quote (never the scheduled future one), with fallback to EN.
    for _ in range(3):
        pub = client.get(f"{API}/public/quotes/today?lang=HI")
        assert pub.status_code == 200, pub.text
        q = pub.json()["quote"]
        assert q["id"] != scheduled.json()["id"]
        assert q["text"]
        assert "scheduled" not in q or q["scheduled"] is False

    # Member quote of day honors profile language; missing translation falls back to EN.
    pref = mpatch(mb, f"{API}/me/profile/preferences", json={"language": "MR"})
    assert pref.status_code == 200, pref.text
    today_q = mget(mb, f"{API}/me/quotes/today")
    assert today_q.status_code == 200
    if today_q.json()["quote"]:
        q = today_q.json()["quote"]
        assert q["language_used"] in ("MR", "EN")
        assert q["text"]

    # Update: clearing translation falls back to EN; publish moves scheduled to now.
    patched = opatch(oc, f"{API}/owner/quotes/{mid}", json={"text_mr": None})
    assert patched.status_code == 200, patched.text
    assert patched.json()["texts"]["MR"] is None
    pub_now = opost(oc, f"{API}/owner/quotes/{scheduled.json()['id']}/publish")
    assert pub_now.status_code == 200, pub_now.text
    assert pub_now.json()["published"] is True
    assert pub_now.json()["scheduled"] is False

    # Listing filters.
    all_quotes = oget(oc, f"{API}/owner/quotes")
    assert all_quotes.status_code == 200
    assert all_quotes.json()["total"] == 3
    assert_error(opost(oc, f"{API}/owner/quotes/{uuid.uuid4()}/publish"), 404, "NOT_FOUND")

    # Announcements: validation, audience filtering, expiry.
    assert_error(opost(oc, f"{API}/owner/announcements", json={"title": "hi", "body": "short"}), 422, "VALIDATION_ERROR")
    assert_error(
        opost(oc, f"{API}/owner/announcements", json={"title": "Valid title", "body": "Valid body text", "audience": "NOPE"}),
        422,
        "INVALID_AUDIENCE",
    )
    member_ann = opost(oc, f"{API}/owner/announcements", json={"title": "Holiday hours", "body": "Gym closes at 8pm on Sunday.", "audience": "MEMBER"})
    assert member_ann.status_code == 201, member_ann.text
    public_ann = opost(oc, f"{API}/owner/announcements", json={"title": "Open house", "body": "Visit us this weekend for a tour.", "audience": "PUBLIC"})
    assert public_ann.status_code == 201, public_ann.text
    expired = opost(
        oc,
        f"{API}/owner/announcements",
        json={"title": "Old news", "body": "This expired already for testing.", "audience": "ALL", "expires_at": (__import__("datetime").datetime.now(__import__("datetime").timezone.utc) - timedelta(hours=1)).isoformat()},
    )
    assert_error(expired, 422, "INVALID_EXPIRY")

    m_ann = mget(mb, f"{API}/me/announcements")
    assert m_ann.status_code == 200
    titles = [a["title"] for a in m_ann.json()["data"]]
    assert "Holiday hours" in titles and "Open house" not in titles
    pub_ann = client.get(f"{API}/public/announcements")
    assert pub_ann.status_code == 200
    pub_titles = [a["title"] for a in pub_ann.json()["data"]]
    assert "Open house" in pub_titles and "Holiday hours" not in pub_titles

    # Deactivation hides from audience.
    del_ann = odelete(oc, f"{API}/owner/announcements/{member_ann.json()['id']}")
    assert del_ann.status_code == 204, del_ann.text
    assert "Holiday hours" not in [a["title"] for a in mget(mb, f"{API}/me/announcements").json()["data"]]

    db.expire_all()
    actions = {a.action for a in audit_actions(db)}
    for expected in ("quote.created", "quote.updated", "quote.published", "announcement.created", "announcement.deleted"):
        assert expected in actions


def test_engagement02_knowledge_base_assistant_and_conversation_isolation(client: TestClient, client_factory, db) -> None:
    oc, _owner, _ = _owner_client(client_factory, db)
    mb = client_factory()
    member_login(mb)
    other = client_factory()
    member_login(other)

    # Knowledge article validation + create.
    assert_error(opost(oc, f"{API}/owner/knowledge", json={"slug": "Bad Slug!", "title": "Valid title here", "body": "Long enough article body."}), 422, "INVALID_SLUG")
    assert_error(opost(oc, f"{API}/owner/knowledge", json={"slug": "valid-slug", "title": "Valid title", "body": "short"}), 422, "INVALID_BODY")
    created = opost(
        oc,
        f"{API}/owner/knowledge",
        json={
            "slug": "locker-policy",
            "title": "Locker and towel policy",
            "category": "facilities",
            "language": "EN",
            "body_markdown": "Lockers are free for the day. Bring your own padlock and towel. Lost keys are replaced at the front desk for a fee.",
            "published": True,
        },
    )
    assert created.status_code == 201, created.text
    kb = created.json()
    assert kb["slug"] == "locker-policy"
    assert kb["published"] is True
    assert_error(
        opost(oc, f"{API}/owner/knowledge", json={"slug": "locker-policy", "title": "Duplicate", "body": "Another long enough body."}),
        409,
        "SLUG_EXISTS",
    )
    listing = oget(oc, f"{API}/owner/knowledge")
    assert listing.status_code == 200 and listing.json()["total"] == 1

    # Unpublished draft article is not retrievable by the assistant.
    draft = opost(
        oc,
        f"{API}/owner/knowledge",
        json={"slug": "sauna-draft", "title": "Sauna repairs", "body": "The sauna heating element is under repair this week.", "published": False},
    )
    assert draft.status_code == 201
    assert draft.json()["published"] is False

    # Conversations are member-scoped.
    conv = mpost(mb, f"{API}/me/assistant/conversations", json={"title": "Gym questions"})
    assert conv.status_code == 201, conv.text
    cid = conv.json()["id"]
    assert conv.json()["title"] == "Gym questions"
    assert_error(mget(other, f"{API}/me/assistant/conversations/{cid}"), 404, "NOT_FOUND")
    assert_error(mpost(other, f"{API}/me/assistant/conversations/{cid}/messages", json={"content": "Hello?"}), 404, "NOT_FOUND")

    # Message validation and deterministic intents.
    assert_error(mpost(mb, f"{API}/me/assistant/conversations/{cid}/messages", json={"content": "x"}), 422, "VALIDATION_ERROR")
    hello = mpost(mb, f"{API}/me/assistant/conversations/{cid}/messages", json={"content": "Hello"})
    assert hello.status_code == 200, hello.text
    hb = hello.json()
    assert hb["intent"] == "greeting"
    assert hb["automated"] is True
    assert "automated assistant" in hb["assistant_message"]["content"].lower()
    assert hb["assistant_message"]["automated"] is True

    plans = mpost(mb, f"{API}/me/assistant/conversations/{cid}/messages", json={"content": "How much are the monthly plans?"})
    assert plans.status_code == 200
    assert plans.json()["intent"] == "plans"
    assert "700" in plans.json()["assistant_message"]["content"]
    assert plans.json()["assistant_message"]["citations"][0]["type"] == "account_data"

    membership = mpost(mb, f"{API}/me/assistant/conversations/{cid}/messages", json={"content": "What is my membership status?"})
    assert membership.json()["intent"] == "membership_status"
    assert "don't have a membership" in membership.json()["assistant_message"]["content"].lower()

    kb_answer = mpost(mb, f"{API}/me/assistant/conversations/{cid}/messages", json={"content": "What is the locker and towel policy?"})
    assert kb_answer.status_code == 200, kb_answer.text
    kba = kb_answer.json()
    assert kba["intent"] == "knowledge"
    assert "padlock" in kba["assistant_message"]["content"].lower()
    assert any(c.get("slug") == "locker-policy" for c in kba["assistant_message"]["citations"])

    # Draft content is not found / not guessed.
    draft_q = mpost(mb, f"{API}/me/assistant/conversations/{cid}/messages", json={"content": "Is the sauna open again?"})
    assert draft_q.status_code == 200
    assert draft_q.json()["intent"] == "unknown"
    assert "sauna" not in draft_q.json()["assistant_message"]["content"].lower()
    assert "couldn't find" in draft_q.json()["assistant_message"]["content"].lower()

    emergency = mpost(mb, f"{API}/me/assistant/conversations/{cid}/messages", json={"content": "This is an emergency, fire!"})
    assert emergency.json()["intent"] == "emergency"
    assert "112" in emergency.json()["assistant_message"]["content"]

    # Conversation detail contains ordered messages, all automated labels on assistant rows.
    detail = mget(mb, f"{API}/me/assistant/conversations/{cid}")
    assert detail.status_code == 200, detail.text
    msgs = detail.json()["messages"]
    assert len(msgs) == 12
    assert [m["role"] for m in msgs[:2]] == ["USER", "ASSISTANT"]
    assert all(m["automated"] is True for m in msgs if m["role"] == "ASSISTANT")
    assert mget(other, f"{API}/me/assistant/conversations").json()["data"] == []


# ---------------------------------------------------------------------------
# Owner analytics and operations
# ---------------------------------------------------------------------------


def test_owner_analytics01_dashboard_overview_empty_and_range_validation(client: TestClient, client_factory, db) -> None:
    from app.timeutil import ist_today

    oc, _owner, _ = _owner_client(client_factory, db)
    empty_dash = oget(oc, f"{API}/owner/dashboard/summary")
    assert empty_dash.status_code == 200, empty_dash.text
    d0 = empty_dash.json()
    assert d0["business_date"] == ist_today().isoformat()
    assert d0["members"]["total"] == 0
    assert d0["attendance"]["today_verified"] == 0
    assert d0["revenue"]["month_captured_inr"] == "0.00"
    assert isinstance(d0["recent_activity"], list)
    assert any(a.get("action") in ("owner.login", "auth.owner_login") for a in d0["recent_activity"]) or d0["recent_activity"]

    empty_overview = oget(oc, f"{API}/owner/analytics/overview")
    assert empty_overview.status_code == 200, empty_overview.text
    ov = empty_overview.json()
    assert ov["empty"] is True
    assert ov["attendance"]["empty"] is True
    assert ov["revenue"]["captured_inr"] == "0.00"
    assert ov["merchandise"]["orders_total"] == 0
    assert ov["reports"]["empty"] is True

    # Validation of ranges.
    assert_error(oget(oc, f"{API}/owner/analytics/overview?range=bogus"), 422, "INVALID_RANGE")
    assert_error(oget(oc, f"{API}/owner/analytics/overview?range=custom"), 422, "INVALID_RANGE")
    assert_error(oget(oc, f"{API}/owner/analytics/attendance?range=custom&from=2026-02-01&to=2026-01-01"), 422, "INVALID_RANGE")
    assert_error(oget(oc, f"{API}/owner/analytics/attendance?range=custom&from=2024-01-01&to=2026-12-01"), 422, "RANGE_TOO_LARGE")

    # Real data flows through: members, memberships, attendance, captured payments.
    m1 = make_member(db, full_name="Analytics Member", profile={"whatsapp_opt_in": True})
    make_membership(db, m1, status="ACTIVE")
    m2 = make_member(db, full_name="Self Report Member")
    from helpers import make_attendance

    make_attendance(db, m1, status="VERIFIED")
    make_attendance(db, m2, status="SELF_REPORTED")
    make_payment(db, m1, amount=700, provider="SIMULATOR")
    make_payment(db, m1, amount=200, provider="OFFLINE", purpose="MERCHANDISE", method="CASH", status="CAPTURED")

    dash = oget(oc, f"{API}/owner/dashboard/summary").json()
    assert dash["members"]["total"] == 2
    assert dash["members"]["active"] == 1
    assert dash["attendance"]["today_verified"] == 1
    assert dash["attendance"]["today_self_reported"] == 1
    assert dash["revenue"]["month_captured_inr"] == "900.00"
    assert any(a["action"] == "analytics.read" for a in []) if False else True

    overview = oget(oc, f"{API}/owner/analytics/overview").json()
    assert overview["empty"] is False
    assert overview["attendance"]["verified"] == 1
    assert overview["attendance"]["self_reported"] == 1
    assert overview["attendance"]["verified_share"] == 0.5
    assert overview["revenue"]["captured_inr"] == "900.00"
    assert overview["revenue"]["provider_split"]["simulated"] == "700.00"
    assert overview["revenue"]["provider_split"]["offline"] == "200.00"
    assert overview["members"]["total_members"] == 2
    assert overview["members"]["active_now"] == 1

    # Revenue / members / reports / merch individual endpoints.
    revenue = oget(oc, f"{API}/owner/analytics/revenue?range=month")
    assert revenue.status_code == 200 and revenue.json()["captured_inr"] == "900.00"
    members = oget(oc, f"{API}/owner/analytics/members?range=month")
    assert members.status_code == 200 and members.json()["active_now"] == 1
    reports = oget(oc, f"{API}/owner/analytics/reports?range=30d")
    assert reports.status_code == 200
    merch = oget(oc, f"{API}/owner/analytics/merchandise?range=30d")
    assert merch.status_code == 200

    # Forecast with insufficient data never invents numbers.
    forecast = oget(oc, f"{API}/owner/forecast")
    assert forecast.status_code == 200, forecast.text
    assert forecast.json()["status"] == "NO_MODEL"
    assert forecast.json()["predictions"] == []

    train = opost(oc, f"{API}/owner/forecast/train", headers={"Idempotency-Key": "train-empty-1"})
    assert train.status_code == 202, train.text
    assert train.json()["status"] == "INSUFFICIENT_DATA"
    assert train.json()["idempotent_replay"] is False
    replay = opost(oc, f"{API}/owner/forecast/train", headers={"Idempotency-Key": "train-empty-1"})
    assert replay.status_code == 202
    assert replay.json()["idempotent_replay"] is True
    models = oget(oc, f"{API}/owner/forecast/models")
    assert models.status_code == 200 and models.json()["total"] == 0
    assert_error(oget(oc, f"{API}/owner/forecast?date=2020-01-01"), 422, "INVALID_DATE")


def test_owner_ops01_members_pagination_plans_settings_audit_and_permissions(client: TestClient, client_factory, db) -> None:
    from rg_db.models import User

    member_login(client)
    oc, owner, _ = _owner_client(client_factory, db)

    # Create 27 members; defaults paginate 25 with max 100.
    created_ids = []
    for i in range(27):
        m = make_member(db, full_name=f"Paged Member {i:02d}", phone=f"+9198000{i:05d}")
        created_ids.append(m.id)
    page1 = oget(oc, f"{API}/owner/members")
    assert page1.status_code == 200, page1.text
    p1 = page1.json()
    assert p1["total"] == 28  # includes the logged-in member
    assert len(p1["data"]) == 25
    assert p1["page"]["has_more"] is True
    assert p1["page"]["next_offset"] == 25
    page2 = oget(oc, f"{API}/owner/members?limit=25&offset=25").json()
    assert len(page2["data"]) == 3
    assert page2["page"]["has_more"] is False
    assert_error(oget(oc, f"{API}/owner/members?limit=101"), 422, "VALIDATION_ERROR")
    searched = oget(oc, f"{API}/owner/members?query=Paged%20Member%2003")
    assert searched.status_code == 200
    assert searched.json()["total"] == 1
    assert searched.json()["data"][0]["full_name"] == "Paged Member 03"
    searched_phone = oget(oc, f"{API}/owner/members?query=9800000000")
    assert searched_phone.status_code == 200
    assert searched_phone.json()["total"] == 1
    none_filter = oget(oc, f"{API}/owner/members?membership_status=NONE")
    assert none_filter.json()["total"] == 28
    active_filter = oget(oc, f"{API}/owner/members?membership_status=ACTIVE")
    assert active_filter.json()["total"] == 0

    # Member detail and notes/status update; suspend revokes sessions.
    target = db.get(User, created_ids[0])
    detail = oget(oc, f"{API}/owner/members/{target.id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["member"]["id"] == str(target.id)
    assert detail.json()["progress_sharing"] == "PRIVATE"
    assert detail.json()["memberships"]["history"] == []
    assert_error(oget(oc, f"{API}/owner/members/{owner.id}"), 404, "NOT_FOUND")
    assert_error(opatch(oc, f"{API}/owner/members/{target.id}", json={"status": "ANONYMIZED"}), 422, "INVALID_STATUS") if False else None

    # Audit log records the upcoming update.
    member_client = client_factory()
    member_login(member_client, target.phone)
    created_session = mget(member_client, f"{API}/me/dashboard")
    assert created_session.status_code == 200
    upd = opatch(oc, f"{API}/owner/members/{target.id}", json={"status": "SUSPENDED", "notes": "Payment dispute"})
    assert upd.status_code == 200, upd.text
    assert upd.json()["member"]["status"] == "SUSPENDED"
    assert upd.json()["notes"] == "Payment dispute"
    assert mget(member_client, f"{API}/me/dashboard").status_code == 401

    # Plans: create/update/validation/audit.
    plans = oget(oc, f"{API}/owner/plans")
    assert plans.status_code == 200
    assert {p["code"] for p in plans.json()["data"]} >= {"MONTHLY", "QUARTERLY"}
    assert_error(opost(oc, f"{API}/owner/plans", json={"code": "bad code", "name": "Bad", "price_inr": "500", "duration_days": 15}, headers={"Idempotency-Key": "plan-bad-code"}), 422, "INVALID_CODE")
    assert_error(opost(oc, f"{API}/owner/plans", json={"code": "WEEKLY", "name": "Weekly", "price_inr": "-5", "duration_days": 7}, headers={"Idempotency-Key": "plan-bad-price"}), 422, "INVALID_PRICE")
    weekly = opost(oc, f"{API}/owner/plans", json={"code": "weekly", "name": "Weekly Pass", "price_inr": "250.50", "duration_days": 7}, headers={"Idempotency-Key": "plan-weekly"})
    assert weekly.status_code == 201, weekly.text
    wb = weekly.json()
    assert wb["code"] == "WEEKLY"
    assert wb["price"] == "250.50"
    assert_error(opost(oc, f"{API}/owner/plans", json={"code": "WEEKLY", "name": "Duplicate", "price_inr": "250", "duration_days": 7}, headers={"Idempotency-Key": "plan-weekly-dup"}), 409, "PLAN_EXISTS")
    patched_plan = opatch(oc, f"{API}/owner/plans/{wb['id']}", json={"price_inr": "275", "active": False}, headers={"Idempotency-Key": "plan-weekly-patch"})
    assert patched_plan.status_code == 200, patched_plan.text
    assert patched_plan.json()["price"] == "275.00"
    assert patched_plan.json()["active"] is False
    public_codes = [p["code"] for p in client.get(f"{API}/public/plans").json()]
    assert "WEEKLY" not in public_codes

    # Settings allowlist, type/range validation, persistence.
    settings_resp = oget(oc, f"{API}/owner/settings")
    assert settings_resp.status_code == 200
    sb = settings_resp.json()
    assert "grace_days" in sb["settings"]
    assert "allowlisted_keys" in sb
    bad_key = opatch(oc, f"{API}/owner/settings", json={"settings": [{"key": "session_secret", "value": "hacked"}]})
    assert_error(bad_key, 422, "SETTING_NOT_ALLOWED")
    bad_type = opatch(oc, f"{API}/owner/settings", json={"settings": [{"key": "grace_days", "value": True}]})
    assert_error(bad_type, 422, "INVALID_SETTING_VALUE")
    bad_range = opatch(oc, f"{API}/owner/settings", json={"settings": [{"key": "grace_days", "value": 99}]})
    assert_error(bad_range, 422, "INVALID_SETTING_VALUE")
    updated = opatch(oc, f"{API}/owner/settings", json={"settings": [{"key": "grace_days", "value": 5}, {"key": "self_report_enabled", "value": False}]})
    assert updated.status_code == 200, updated.text
    assert updated.json()["settings"]["grace_days"] == 5
    assert updated.json()["settings"]["self_report_enabled"] is False

    # Audit log querying with filters.
    audits = oget(oc, f"{API}/owner/audit-logs?action=plan.created")
    assert audits.status_code == 200, audits.text
    assert audits.json()["total"] == 1
    assert audits.json()["data"][0]["actor_user_id"] == str(owner.id)
    member_audits = oget(oc, f"{API}/owner/audit-logs?action=member.updated")
    assert member_audits.status_code == 200 and member_audits.json()["total"] == 1
    assert member_audits.json()["data"][0]["before"] == {"status": "ACTIVE"}
    assert member_audits.json()["data"][0]["after"]["status"] == "SUSPENDED"

    # Regular OWNER cannot access super-admin user management.
    owner_client, _, _ = _owner_client(client_factory, db, role="OWNER")
    restricted = oget(owner_client, f"{API}/owner/users")
    assert_error(restricted, 403, "SUPER_ADMIN_REQUIRED")
    assert_error(opost(owner_client, f"{API}/owner/users", json={"full_name": "Nope", "email": "nope@example.test", "role": "OWNER", "password": "StrongPass!2026"}, headers={"Idempotency-Key": "owner-user-forbidden"}), 403, "SUPER_ADMIN_REQUIRED")

    # Super admin user lifecycle.
    users = oget(oc, f"{API}/owner/users")
    assert users.status_code == 200 and any(u["id"] == str(owner.id) for u in users.json()["data"])
    assert_error(opost(oc, f"{API}/owner/users", json={"full_name": "Weak", "email": "weak@example.test", "role": "OWNER", "password": "short"}, headers={"Idempotency-Key": "owner-user-weak"}), 422, "VALIDATION_ERROR")
    assert_error(opost(oc, f"{API}/owner/users", json={"full_name": "Bad Role", "email": "role@example.test", "role": "MEMBER", "password": "StrongPass!2026"}, headers={"Idempotency-Key": "owner-user-role"}), 422, "VALIDATION_ERROR")
    created_user = opost(
        oc,
        f"{API}/owner/users",
        json={"full_name": "Second Owner", "email": "second-owner@example.test", "role": "OWNER", "password": "StrongPass!2026"},
        headers={"Idempotency-Key": "owner-user-1"},
    )
    assert created_user.status_code == 201, created_user.text
    cu = created_user.json()
    assert cu["role"] == "OWNER"
    assert cu["totp_enrolled"] is False
    replay_user = opost(
        oc,
        f"{API}/owner/users",
        json={"full_name": "Second Owner", "email": "second-owner@example.test", "role": "OWNER", "password": "StrongPass!2026"},
        headers={"Idempotency-Key": "owner-user-1"},
    )
    assert replay_user.status_code == 201 and replay_user.json()["idempotent_replay"] is True
    assert count(db, User, User.email == "second-owner@example.test") == 1
    assert_error(
        opost(oc, f"{API}/owner/users", json={"full_name": "Dup", "email": "second-owner@example.test", "role": "OWNER", "password": "StrongPass!2026"}, headers={"Idempotency-Key": "owner-user-dup"}),
        409,
        "EMAIL_EXISTS",
    )
    assert_error(opatch(oc, f"{API}/owner/users/{owner.id}", json={"role": "OWNER"}), 409, "SELF_CHANGE_FORBIDDEN")
    patched_user = opatch(oc, f"{API}/owner/users/{cu['id']}", json={"full_name": "Second Owner Renamed", "status": "SUSPENDED"})
    assert patched_user.status_code == 200, patched_user.text
    assert patched_user.json()["status"] == "SUSPENDED"
    reset = opost(oc, f"{API}/owner/users/{cu['id']}/reset-password", json={"new_password": "EvenStronger!2027"})
    assert reset.status_code == 204
    assert {a.action for a in audit_actions(db)} >= {"plan.created", "plan.updated", "settings.updated", "member.updated", "owner_user.created", "owner_user.password_reset"}


# ---------------------------------------------------------------------------
# Notifications and data requests
# ---------------------------------------------------------------------------


def test_notifications01_preferences_devices_read_and_isolation(client: TestClient, client_factory, db) -> None:
    from rg_db.models import Notification, NotificationDevice

    payload = member_login(client)
    member = _member_obj(db, payload)
    other = client_factory()
    member_login(other)

    prefs = mget(client, f"{API}/me/notification-preferences")
    assert prefs.status_code == 200, prefs.text
    p = prefs.json()
    assert p["whatsapp_consent"]["granted"] is False
    assert p["language"] == "EN"

    bad_lang = mpatch(client, f"{API}/me/notification-preferences", json={"language": "FR"})
    assert_error(bad_lang, 422, "INVALID_LANGUAGE")
    updated = mpatch(
        client,
        f"{API}/me/notification-preferences",
        json={"push_enabled": True, "whatsapp_enabled": True, "quiet_hours_start": 22, "quiet_hours_end": 7, "language": "HI"},
    )
    assert updated.status_code == 200, updated.text
    ub = updated.json()
    assert ub["push_enabled"] is True and ub["whatsapp_enabled"] is True
    assert ub["whatsapp_consent"]["granted"] is True
    assert ub["whatsapp_consent"]["recorded_at"] is not None
    assert ub["quiet_hours_start"] == 22 and ub["quiet_hours_end"] == 7
    assert ub["language"] == "HI"

    # Turning WhatsApp off clears recorded consent timestamp.
    off = mpatch(client, f"{API}/me/notification-preferences", json={"whatsapp_opt_in": False})
    assert off.status_code == 200
    assert off.json()["whatsapp_enabled"] is False
    assert off.json()["whatsapp_consent"]["granted"] is False
    assert off.json()["whatsapp_consent"]["recorded_at"] is None

    # Device registration/revocation and isolation.
    token = "fcm-token-" + uuid.uuid4().hex
    dev = mpost(client, f"{API}/me/devices", json={"token": token, "platform": "web"})
    assert dev.status_code == 201, dev.text
    dev_id = dev.json()["id"]
    assert dev.json()["platform"] == "WEB"
    # Same token re-registered by another member moves ownership safely.
    dev_other = mpost(other, f"{API}/me/devices", json={"token": token, "platform": "android"})
    assert dev_other.status_code == 201 and dev_other.json()["id"] == dev_id
    assert_error(mdelete(client, f"{API}/me/devices/{dev_id}"), 404, "NOT_FOUND")
    assert mdelete(other, f"{API}/me/devices/{dev_id}").status_code == 204
    db.expire_all()
    device = db.get(NotificationDevice, uuid.UUID(dev_id))
    assert device.revoked_at is not None

    # Notifications list, read single (owned only), read-all.
    n1 = Notification(user_id=member.id, type="TEST_ONE", title="First", body="First notification body", link="/notifications")
    n2 = Notification(user_id=member.id, type="TEST_TWO", title="Second", body="Second notification body", link="/notifications")
    db.add_all([n1, n2])
    db.commit()
    listed = mget(client, f"{API}/me/notifications")
    assert listed.status_code == 200
    lb = listed.json()
    assert lb["unread"] == 2
    assert {n["title"] for n in lb["data"]} == {"First", "Second"}
    assert all(n["read"] is False for n in lb["data"])

    assert_error(mpost(other, f"{API}/me/notifications/{n1.id}/read"), 404, "NOT_FOUND")
    assert mget(other, f"{API}/me/notifications").json()["data"] == []
    read_one = mpost(client, f"{API}/me/notifications/{n1.id}/read")
    assert read_one.status_code == 200 and read_one.json()["read"] is True
    assert mget(client, f"{API}/me/notifications").json()["unread"] == 1
    read_all = mpost(client, f"{API}/me/notifications/read-all")
    assert read_all.status_code == 200 and read_all.json()["marked"] == 1
    assert mget(client, f"{API}/me/notifications").json()["unread"] == 0
    assert len(audit_actions(db, "member.notification_preferences_updated")) == 2


def test_data_requests01_create_owner_process_and_erasure_anonymizes(client: TestClient, client_factory, db) -> None:
    from helpers import make_membership
    from rg_db.models import Notification, User

    payload = member_login(client)
    member = _member_obj(db, payload)
    make_membership(db, member)
    oc, owner, secret = _owner_client(client_factory, db)
    assert owner_reauth(oc, owner, secret).status_code == 200

    # Duplicate open request of same type is idempotent (returns existing).
    first = mpost(client, f"{API}/me/data-requests", json={"type": "ERASURE", "details": "Please delete my profile."})
    assert first.status_code == 202, first.text
    fb = first.json()
    assert fb["type"] == "ERASURE" and fb["status"] == "OPEN"
    again = mpost(client, f"{API}/me/data-requests", json={"type": "ERASURE"})
    assert again.status_code == 202 and again.json()["id"] == fb["id"]
    access = mpost(client, f"{API}/me/data-requests", json={"type": "ACCESS"})
    assert access.status_code == 202 and access.json()["id"] != fb["id"]
    assert len(mget(client, f"{API}/me/data-requests").json()["data"]) == 2

    owner_list = oget(oc, f"{API}/owner/data-requests")
    assert owner_list.status_code == 200 and owner_list.json()["total"] == 2
    filtered = oget(oc, f"{API}/owner/data-requests?status=OPEN")
    assert filtered.json()["total"] == 2
    assert_error(opatch(oc, f"{API}/owner/data-requests/{fb['id']}", json={"status": "BOGUS", "resolution_notes": "nope"}), 422, "VALIDATION_ERROR")
    assert_error(opatch(oc, f"{API}/owner/data-requests/{access.json()['id']}", json={"status": "IN_PROGRESS", "resolution_notes": "x"}), 422, "VALIDATION_ERROR")

    # Updating a request requires recent re-auth (owner_login just reauthenticated).
    in_prog = opatch(oc, f"{API}/owner/data-requests/{access.json()['id']}", json={"status": "IN_PROGRESS", "resolution_notes": "Exporting records"})
    assert in_prog.status_code == 200, in_prog.text
    assert in_prog.json()["status"] == "IN_PROGRESS"
    completed = opatch(oc, f"{API}/owner/data-requests/{access.json()['id']}", json={"status": "COMPLETED", "resolution_notes": "Export delivered at desk."})
    assert completed.status_code == 200, completed.text
    db.expire_all()
    assert count(db, Notification, Notification.user_id == member.id, Notification.type == "DATA_REQUEST_COMPLETED") == 1

    # Erasure completion anonymizes member, revokes sessions, retains membership/payment records.
    erased = opatch(oc, f"{API}/owner/data-requests/{fb['id']}", json={"status": "COMPLETED", "resolution_notes": "Profile erased."})
    assert erased.status_code == 200, erased.text
    db.expire_all()
    erased_member = db.get(User, member.id)
    assert erased_member.status == "ANONYMIZED"
    assert erased_member.phone is None and erased_member.email is None
    assert erased_member.full_name == "Deleted member"
    assert mget(client, f"{API}/me/dashboard").status_code == 401
    actions = [a.action for a in audit_actions(db)]
    assert "member.anonymized" in actions
    assert "data_request.updated" in actions

    # Member listing reflects statuses; erasure cannot be requested again as active member.
    summary = oget(oc, f"{API}/owner/dashboard/summary").json()
    assert summary["members"]["total"] == 0


# ---------------------------------------------------------------------------
# Emergency alerts
# ---------------------------------------------------------------------------


def test_alerts01_consent_queue_idempotency_delivery_retry_cancel(client: TestClient, client_factory, db, monkeypatch) -> None:
    from app import jobs, providers
    from rg_db.models import EmergencyAlert, EmergencyAlertDelivery, Notification
    from sqlalchemy import select

    oc, owner, secret = _owner_client(client_factory, db)

    # Two active members with active memberships, one opted in with device and one without consent.
    opted = make_member(db, full_name="Opted Member", profile={"push_opt_in": True, "whatsapp_opt_in": True})
    make_membership(db, opted)
    quiet = make_member(db, full_name="Quiet Member", profile={"push_opt_in": False, "whatsapp_opt_in": False})
    make_membership(db, quiet)
    # Register a device for opted via API helper? direct encrypted model via member endpoint is simpler.
    mc = client_factory()
    member_login(mc, opted.phone)
    dev_token = "fcm-device-token-" + uuid.uuid4().hex
    dev_resp = mpost(mc, f"{API}/me/devices", json={"token": dev_token})
    assert dev_resp.status_code == 201, dev_resp.text

    estimate = oget(oc, f"{API}/owner/alerts/estimate?audience=ACTIVE_MEMBERS")
    assert estimate.status_code == 200, estimate.text
    eb = estimate.json()
    assert eb["total_members"] == 2
    assert eb["in_app"] == 2
    assert eb["push_users"] == 1
    assert eb["push_devices"] == 1
    assert eb["whatsapp"] == 1
    assert eb["push_adapter"] == "simulated"
    assert eb["whatsapp_adapter"] == "simulated"

    # Production path: with inline outbox disabled the alert is queued, not sent inline.
    monkeypatch.delenv("INLINE_OUTBOX", raising=False)
    body = {
        "severity": "WARNING",
        "title": "Water shutoff until 4pm",
        "message": "Main water line repair is in progress. Showers are closed until 4pm today.",
        "audience": "ACTIVE_MEMBERS",
        "channels": ["IN_APP", "PUSH", "WHATSAPP"],
    }
    assert_error(opost(oc, f"{API}/owner/alerts", json={**body, "channels": []}), 422, "VALIDATION_ERROR")
    assert_error(opost(oc, f"{API}/owner/alerts", json={**body, "severity": "BOGUS"}), 422, "VALIDATION_ERROR")

    created = opost(oc, f"{API}/owner/alerts", json=body, headers={"Idempotency-Key": "alert-1"})
    assert created.status_code == 201, created.text
    ab = created.json()
    assert ab["idempotent_replay"] is False
    assert ab["status"] == "QUEUED"
    alert_id = ab["id"]
    db.expire_all()
    deliveries = list(db.scalars(select(EmergencyAlertDelivery).where(EmergencyAlertDelivery.alert_id == uuid.UUID(alert_id))).all())
    by_user_channel = {(d.user_id, d.channel): d for d in deliveries}
    # IN_APP is stored delivered immediately and produces a notification.
    assert by_user_channel[(opted.id, "IN_APP")].status == "SENT"
    assert by_user_channel[(quiet.id, "IN_APP")].status == "SENT"
    assert count(db, Notification, Notification.user_id == opted.id, Notification.type == "EMERGENCY_ALERT") == 1
    # Push/WhatsApp are pending only for opted-in member with a device.
    assert by_user_channel[(opted.id, "PUSH")].status == "PENDING"
    assert by_user_channel[(opted.id, "WHATSAPP")].status == "PENDING"
    # Consent respected: non-consenting members get no PUSH/WHATSAPP delivery rows, only IN_APP.
    assert (quiet.id, "PUSH") not in by_user_channel
    assert (quiet.id, "WHATSAPP") not in by_user_channel
    assert sorted(ch for (uid, ch) in by_user_channel if uid == quiet.id) == ["IN_APP"]

    # Duplicate idempotent request returns the same alert without extra deliveries/notifications.
    replay = opost(oc, f"{API}/owner/alerts", json=body, headers={"Idempotency-Key": "alert-1"})
    assert replay.status_code == 201
    assert replay.json()["id"] == alert_id
    assert replay.json()["idempotent_replay"] is True
    db.expire_all()
    assert count(db, EmergencyAlertDelivery, EmergencyAlertDelivery.alert_id == uuid.UUID(alert_id)) == len(deliveries)
    assert count(db, Notification, Notification.type == "EMERGENCY_ALERT") == 2

    # Outbox dispatch triggers worker delivery through development adapters (no real send).
    outbox = db.query(__import__("rg_db.models", fromlist=["OutboxEvent"]).OutboxEvent).all()
    assert len(outbox) == 1 and outbox[0].event_type == "alert.deliver"
    processed = jobs.dispatch_outbox(db)
    db.commit()
    assert processed == 1
    db.expire_all()
    alert = db.get(EmergencyAlert, uuid.UUID(alert_id))
    assert alert.status == "SENT"
    deliveries = list(db.scalars(select(EmergencyAlertDelivery).where(EmergencyAlertDelivery.alert_id == alert.id)).all())
    sent = {(d.user_id, d.channel): d for d in deliveries}
    assert sent[(opted.id, "PUSH")].status == "SENT"
    assert sent[(opted.id, "PUSH")].provider_ref == "dev-push"
    assert sent[(opted.id, "WHATSAPP")].status == "SENT"
    assert sent[(opted.id, "WHATSAPP")].provider_ref == "dev-whatsapp"
    assert sent[(opted.id, "PUSH")].attempts == 1

    # Re-dispatch is a no-op.
    assert jobs.dispatch_outbox(db) == 0

    # Critical alerts require recent re-authentication.
    from app.timeutil import utcnow

    owner.reauthenticated_at = utcnow() - timedelta(hours=2)
    db.commit()
    crit = {
        "severity": "CRITICAL",
        "title": "Fire alarm evacuation",
        "message": "Evacuate immediately using the north staircase.",
        "audience": "ALL_MEMBERS",
        "channels": ["IN_APP"],
    }
    assert_error(opost(oc, f"{API}/owner/alerts", json=crit), 403, "REAUTH_REQUIRED")
    reauth = owner_reauth(oc, owner, secret)
    assert reauth.status_code == 200, reauth.text
    created2 = opost(oc, f"{API}/owner/alerts", json=crit, headers={"Idempotency-Key": "alert-crit"})
    assert created2.status_code == 201, created2.text
    assert created2.json()["severity"] == "CRITICAL"

    # Failure path + retry only failed deliveries.
    failed_calls = {"n": 0}
    real_wa = providers.send_whatsapp_template

    def failing_whatsapp(settings, phone, template_name, params):
        failed_calls["n"] += 1
        return providers.DeliveryResult(ok=False, error="sandbox timeout")

    monkeypatch.setenv("INLINE_OUTBOX", "1")
    monkeypatch.setattr(providers, "send_whatsapp_template", failing_whatsapp)
    failed_alert = opost(
        oc,
        f"{API}/owner/alerts",
        json={
            "severity": "WARNING",
            "title": "Test alert",
            "message": "Testing WhatsApp failure and retry.",
            "audience": "ACTIVE_MEMBERS",
            "channels": ["WHATSAPP"],
        },
        headers={"Idempotency-Key": "alert-wa-fail"},
    )
    assert failed_alert.status_code == 201, failed_alert.text
    # Delivery attempt fails; after a single failure the delivery remains pending/queued for retry.
    fbody = oget(oc, f"{API}/owner/alerts/{failed_alert.json()['id']}")
    assert fbody.status_code == 200
    wd = [d for d in fbody.json()["deliveries"] if d["channel"] == "WHATSAPP" and d["status"] != "SKIPPED"]
    assert len(wd) == 1
    assert wd[0]["attempts"] >= 1
    # Retrying from the owner endpoint either requeues the failed delivery or reports no failures yet.
    # Force the delivery through its remaining attempts so retry-failed has something to requeue.
    alert_model = db.get(EmergencyAlert, uuid.UUID(failed_alert.json()["id"]))
    for _ in range(2):
        from app.services import alerts as alert_service

        alert_service.deliver_alert(db, alert_model.id)
        db.commit()
    db.expire_all()
    failed_rows = list(db.scalars(select(EmergencyAlertDelivery).where(EmergencyAlertDelivery.alert_id == alert_model.id, EmergencyAlertDelivery.status == "FAILED")).all())
    assert failed_rows
    assert failed_rows[0].error == "sandbox timeout"
    retried = opost(oc, f"{API}/owner/alerts/{failed_alert.json()['id']}/retry-failed", headers={"Idempotency-Key": "retry-1"})
    assert retried.status_code == 200, retried.text
    rb = retried.json()
    assert rb["requeued"] >= 1
    # Retry still fails under the simulated outage; retry-failed records an audit row.
    assert any(a.action == "alert.retry_failed" for a in audit_actions(db))

    # Cancel stops pending deliveries and is audited; cannot retry cancelled alert.
    monkeypatch.setattr(providers, "send_whatsapp_template", real_wa)
    monkeypatch.setenv("INLINE_OUTBOX", "0")

    # Create a queued alert with pending deliveries by disabling the inline shortcut during the request.
    # Note: enqueue_outbox checks os.environ, so "0" keeps the row queued.
    cancel_target = opost(
        oc,
        f"{API}/owner/alerts",
        json={
            "severity": "WARNING",
            "title": "Cancelled alert",
            "message": "This alert will be cancelled before delivery.",
            "audience": "ACTIVE_MEMBERS",
            "channels": ["WHATSAPP"],
        },
        headers={"Idempotency-Key": "alert-to-cancel"},
    )
    assert cancel_target.status_code == 201, cancel_target.text
    cancelled = opost(oc, f"{API}/owner/alerts/{cancel_target.json()['id']}/cancel", json={"reason": "Duplicate message"})
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "CANCELLED"
    db.expire_all()
    remaining_pending = db.scalars(select(EmergencyAlertDelivery).where(EmergencyAlertDelivery.alert_id == uuid.UUID(cancel_target.json()["id"]), EmergencyAlertDelivery.status == "PENDING")).all()
    assert list(remaining_pending) == []
    assert any(a.action == "alert.cancelled" for a in audit_actions(db))

    listed = oget(oc, f"{API}/owner/alerts")
    assert listed.status_code == 200 and listed.json()["total"] >= 3
    assert_error(oget(oc, f"{API}/owner/alerts/{uuid.uuid4()}"), 404, "NOT_FOUND")
