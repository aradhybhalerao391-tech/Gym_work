"""Rule-based workout splits and session scheduling (not medical advice)."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from itertools import combinations, pairwise
from typing import Any

from rg_db.models import Exercise, User, WorkoutPlanItem, WorkoutSession, WorkoutSplit
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..common import write_audit
from ..errors import conflict, not_found, unprocessable
from ..timeutil import ist_today, utcnow

DISCLAIMER = "Rule-based planning aid only. It is not medical or physiotherapy advice. Stop and seek professional guidance if you feel pain or have a medical condition."

TEMPLATES: dict[int, list[str]] = {
    1: ["FULL BODY"],
    2: ["FULL BODY A", "FULL BODY B"],
    3: ["PUSH", "PULL", "LEGS"],
    4: ["UPPER A", "LOWER A", "UPPER B", "LOWER B"],
    5: ["PUSH", "PULL", "LEGS", "UPPER", "LOWER"],
    6: ["PUSH", "PULL", "LEGS", "PUSH", "PULL", "LEGS"],
    7: ["PUSH", "PULL", "LEGS", "UPPER", "LOWER", "FULL BODY", "ACTIVE RECOVERY"],
}

FOCUS_PLAN: dict[str, list[tuple[str, int]]] = {
    "FULL BODY": [("CHEST", 1), ("BACK", 1), ("LEGS", 1), ("SHOULDERS", 1), ("ARMS", 1), ("CORE", 1)],
    "FULL BODY A": [("CHEST", 1), ("BACK", 1), ("LEGS", 1), ("SHOULDERS", 1), ("CORE", 1)],
    "FULL BODY B": [("BACK", 1), ("CHEST", 1), ("LEGS", 1), ("ARMS", 2), ("CORE", 1)],
    "UPPER A": [("CHEST", 2), ("BACK", 2), ("SHOULDERS", 1), ("ARMS", 1)],
    "UPPER B": [("BACK", 2), ("CHEST", 1), ("SHOULDERS", 2), ("ARMS", 1)],
    "UPPER": [("CHEST", 2), ("BACK", 2), ("SHOULDERS", 1), ("ARMS", 1)],
    "LOWER A": [("LEGS", 4), ("CORE", 2)],
    "LOWER B": [("LEGS", 4), ("CORE", 1), ("CARDIO", 1)],
    "LOWER": [("LEGS", 4), ("CORE", 2)],
    "PUSH": [("CHEST", 2), ("SHOULDERS", 2), ("ARMS", 1)],
    "PULL": [("BACK", 3), ("ARMS", 2), ("CORE", 1)],
    "LEGS": [("LEGS", 4), ("CORE", 2)],
    "ACTIVE RECOVERY": [("CARDIO", 2), ("CORE", 1)],
}


def _pick_days(available: list[int], count: int, avoid_consecutive: bool) -> tuple[list[int], list[str]]:
    days = sorted(set(available))
    notes: list[str] = []
    if count == len(days):
        return days, notes
    if avoid_consecutive:
        best: tuple[int, list[int]] | None = None
        for combo in combinations(days, count):
            adjacent = sum(1 for a, b in pairwise(combo) if b - a == 1)
            score = (adjacent, list(combo))
            if best is None or score < best:
                best = score
        chosen = best[1] if best else days[:count]
        if best and best[0] > 0:
            notes.append("Your selection has consecutive training days; recovery spacing could not be fully avoided.")
        else:
            notes.append("Training days were spaced apart on your available days.")
        return chosen, notes
    return days[:count], notes


def _exercises_by_group(db: Session) -> dict[str, list[Exercise]]:
    rows = db.scalars(select(Exercise).where(Exercise.active.is_(True)).order_by(Exercise.name)).all()
    grouped: dict[str, list[Exercise]] = {}
    for ex in rows:
        grouped.setdefault(ex.muscle_group, []).append(ex)
    return grouped


def _schedule_template(db: Session, days: list[int]) -> tuple[list[tuple[int, str]], list[WorkoutPlanItem]]:
    template = TEMPLATES.get(len(days)) or TEMPLATES[3]
    grouped = _exercises_by_group(db)
    used_names: set[str] = set()
    offset = 0
    schedule: list[tuple[int, str]] = []
    items: list[WorkoutPlanItem] = []
    for slot, (weekday, focus) in enumerate(zip(days, template, strict=False)):
        schedule.append((weekday, focus))
        plan = FOCUS_PLAN.get(focus) or FOCUS_PLAN["FULL BODY"]
        sort = 0
        for group, count in plan:
            pool = grouped.get(group) or []
            if not pool:
                continue
            picked: list[Exercise] = []
            # Prefer exercises not yet used in this split; fall back to rotation.
            for step in range(len(pool) * 2):
                if len(picked) >= count:
                    break
                cand = pool[(slot + offset + step) % len(pool)]
                if cand in picked:
                    continue
                if cand.name not in used_names or len(pool) <= count:
                    picked.append(cand)
            for ex in picked:
                used_names.add(ex.name)
                if group == "CARDIO":
                    sets, reps = 1, "15-20 min"
                elif group == "CORE":
                    sets, reps = 3, "30-45 sec"
                else:
                    sets, reps = 3, "8-12"
                items.append(
                    WorkoutPlanItem(
                        day_of_week=weekday,
                        focus=focus,
                        exercise_name=ex.name,
                        muscle_group=ex.muscle_group,
                        sets=sets,
                        reps=reps,
                        sort_order=sort,
                    )
                )
                sort += 1
        offset += 1
    return schedule, items


def generate_split(
    db: Session,
    member: User,
    *,
    available_days: list[int],
    days_per_week: int | None = None,
    avoid_consecutive: bool = True,
    request_id: str | None = None,
    ip: str | None = None,
) -> dict[str, Any]:
    clean = sorted({int(d) for d in (available_days or []) if str(d).lstrip("-").isdigit()})
    if not clean or any(d < 0 or d > 6 for d in clean):
        raise unprocessable("INVALID_DAYS", "Choose between 1 and 7 available weekdays (0=Monday … 6=Sunday).")
    count = int(days_per_week or len(clean))
    if count < 1 or count > len(clean):
        raise unprocessable("INVALID_DAYS_PER_WEEK", "days_per_week cannot exceed the number of available days.")
    chosen, notes = _pick_days(clean, count, avoid_consecutive)
    schedule, items = _schedule_template(db, chosen)

    for old in db.scalars(select(WorkoutSplit).where(WorkoutSplit.member_user_id == member.id, WorkoutSplit.active.is_(True))).all():
        old.active = False

    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    name = f"{len(chosen)}-day {TEMPLATES[len(chosen)][0].title()} split"
    template_names = TEMPLATES[len(chosen)]
    summary = ", ".join(f"{day_names[d]}: {f}" for d, f in schedule)
    rules_note = " · ".join(
        [
            f"Frequencies: {', '.join(template_names)}",
            *notes,
            "Each major muscle group is trained at most twice per week with at least one rest day from direct loading in between where your schedule allows.",
        ]
    )
    split = WorkoutSplit(
        member_user_id=member.id,
        name=name,
        days_per_week=len(chosen),
        available_days=chosen,
        rules_note=rules_note,
        active=True,
    )
    db.add(split)
    db.flush()
    for it in items:
        it.split_id = split.id
        db.add(it)
    db.flush()

    today = ist_today()
    # Replace future un-started PLANNED sessions from today onward; keep history and explicit reschedules.
    db.execute(
        delete(WorkoutSession).where(
            WorkoutSession.member_user_id == member.id,
            WorkoutSession.planned_date >= today,
            WorkoutSession.status == "PLANNED",
        )
    )
    created = _create_sessions_for_range(db, member.id, split.id, dict(schedule), today, today + timedelta(days=6))
    write_audit(
        db,
        member,
        "workouts.split_generated",
        entity_type="workout_split",
        entity_id=split.id,
        after={"days_per_week": len(chosen), "available_days": chosen, "schedule": summary, "sessions_created": created},
        request_id=request_id,
        ip=ip,
    )
    db.flush()
    return {
        "split": split,
        "items": list(db.scalars(select(WorkoutPlanItem).where(WorkoutPlanItem.split_id == split.id).order_by(WorkoutPlanItem.day_of_week, WorkoutPlanItem.sort_order)).all()),
        "rules_applied": [summary, *notes, "Not medical advice."],
        "disclaimer": DISCLAIMER,
        "sessions_created": created,
    }


def _schedule_from_split(db: Session, split_id: uuid.UUID) -> dict[int, str]:
    items = db.scalars(select(WorkoutPlanItem).where(WorkoutPlanItem.split_id == split_id).order_by(WorkoutPlanItem.day_of_week, WorkoutPlanItem.sort_order)).all()
    schedule: dict[int, str] = {}
    for it in items:
        schedule.setdefault(it.day_of_week, it.focus)
    return schedule


def _create_sessions_for_range(db: Session, member_id: uuid.UUID, split_id: uuid.UUID, schedule: dict[int, str], start: date, end: date) -> int:
    existing = set(
        db.scalars(select(WorkoutSession.planned_date).where(WorkoutSession.member_user_id == member_id, WorkoutSession.planned_date >= start, WorkoutSession.planned_date <= end)).all()
    )
    created = 0
    day = start
    while day <= end:
        if day.weekday() in schedule and day not in existing and day.weekday() in schedule:
            db.add(WorkoutSession(member_user_id=member_id, split_id=split_id, planned_date=day, focus=schedule[day.weekday()], status="PLANNED"))
            created += 1
        day += timedelta(days=1)
    if created:
        db.flush()
    return created


def ensure_upcoming_sessions(db: Session, member_id: uuid.UUID, days: int = 7, today: date | None = None) -> int:
    today = today or ist_today()
    split = db.scalar(select(WorkoutSplit).where(WorkoutSplit.member_user_id == member_id, WorkoutSplit.active.is_(True)).order_by(WorkoutSplit.created_at.desc()).limit(1))
    if split is None:
        return 0
    schedule = _schedule_from_split(db, split.id)
    if not schedule:
        return 0
    created = 0
    existing = set(
        db.scalars(select(WorkoutSession.planned_date).where(WorkoutSession.member_user_id == member_id, WorkoutSession.planned_date >= today, WorkoutSession.planned_date <= today + timedelta(days=days - 1))).all()
    )
    for i in range(days):
        day = today + timedelta(days=i)
        if day.weekday() in schedule and day not in existing:
            db.add(WorkoutSession(member_user_id=member_id, split_id=split.id, planned_date=day, focus=schedule[day.weekday()], status="PLANNED"))
            existing.add(day)
            created += 1
    if created:
        db.flush()
    return created


def mark_missed_sessions(db: Session, now=None, member_id: uuid.UUID | None = None) -> int:
    today = ist_today(now)
    stmt = select(WorkoutSession).where(WorkoutSession.status == "PLANNED", WorkoutSession.planned_date < today)
    if member_id:
        stmt = stmt.where(WorkoutSession.member_user_id == member_id)
    rows = db.scalars(stmt).all()
    for s in rows:
        s.status = "MISSED"
    if rows:
        db.flush()
    return len(rows)


def list_splits(db: Session, member_id: uuid.UUID, *, include_inactive: bool = False) -> list[dict[str, Any]]:
    stmt = select(WorkoutSplit).where(WorkoutSplit.member_user_id == member_id)
    if not include_inactive:
        stmt = stmt.where(WorkoutSplit.active.is_(True))
    splits = list(db.scalars(stmt.order_by(WorkoutSplit.created_at.desc())).all())
    out = []
    for sp in splits:
        items = list(db.scalars(select(WorkoutPlanItem).where(WorkoutPlanItem.split_id == sp.id).order_by(WorkoutPlanItem.day_of_week, WorkoutPlanItem.sort_order)).all())
        out.append((sp, items))
    return out


def get_own_split(db: Session, member_id: uuid.UUID, split_id: uuid.UUID) -> tuple[WorkoutSplit, list[WorkoutPlanItem]]:
    sp = db.get(WorkoutSplit, split_id)
    if sp is None or sp.member_user_id != member_id:
        raise not_found("Workout split not found.")
    items = list(db.scalars(select(WorkoutPlanItem).where(WorkoutPlanItem.split_id == sp.id).order_by(WorkoutPlanItem.day_of_week, WorkoutPlanItem.sort_order)).all())
    return sp, items


def delete_split(db: Session, member: User, split_id: uuid.UUID, request_id: str | None = None, ip: str | None = None) -> None:
    sp, _ = get_own_split(db, member.id, split_id)
    sp.active = False
    today = ist_today()
    db.execute(delete(WorkoutSession).where(WorkoutSession.member_user_id == member.id, WorkoutSession.split_id == sp.id, WorkoutSession.planned_date >= today, WorkoutSession.status == "PLANNED"))
    write_audit(db, member, "workouts.split_deleted", entity_type="workout_split", entity_id=sp.id, after={"active": False}, request_id=request_id, ip=ip)
    db.flush()


def list_sessions(db: Session, member_id: uuid.UUID, *, date_from: date | None = None, date_to: date | None = None) -> list[WorkoutSession]:
    today = ist_today()
    mark_missed_sessions(db, now=None, member_id=member_id)
    ensure_upcoming_sessions(db, member_id, days=7, today=today)
    start = date_from or (today - timedelta(days=7))
    end = date_to or (today + timedelta(days=13))
    if start > end:
        raise unprocessable("INVALID_RANGE", "from must be before or equal to to.")
    if (end - start).days > 120:
        raise unprocessable("RANGE_TOO_LARGE", "Range cannot exceed 120 days.")
    rows = list(
        db.scalars(
            select(WorkoutSession)
            .where(WorkoutSession.member_user_id == member_id, WorkoutSession.planned_date >= start, WorkoutSession.planned_date <= end)
            .order_by(WorkoutSession.planned_date, WorkoutSession.created_at)
        ).all()
    )
    return rows


def get_own_session(db: Session, member_id: uuid.UUID, session_id: uuid.UUID, *, lock: bool = False) -> WorkoutSession:
    stmt = select(WorkoutSession).where(WorkoutSession.id == session_id)
    if lock:
        stmt = stmt.with_for_update()
    s = db.scalar(stmt)
    if s is None or s.member_user_id != member_id:
        raise not_found("Workout session not found.")
    return s


def complete_session(db: Session, member: User, session_id: uuid.UUID, notes: str | None = None, request_id: str | None = None, ip: str | None = None) -> WorkoutSession:
    today = ist_today()
    s = get_own_session(db, member.id, session_id, lock=True)
    if s.status == "COMPLETED":
        return s
    if s.status not in ("PLANNED", "RESCHEDULED"):
        raise conflict("INVALID_STATE", f"A {s.status.lower()} session cannot be completed. Reschedule it instead.")
    if s.planned_date > today:
        raise unprocessable("SESSION_NOT_DUE", "You can only complete a session on or after its planned date.")
    before = s.status
    s.status = "COMPLETED"
    s.completed_at = utcnow()
    if notes:
        s.notes = (s.notes + " | " if s.notes else "") + notes.strip()[:500]
    write_audit(db, member, "workouts.session_completed", entity_type="workout_session", entity_id=s.id, before={"status": before}, after={"status": "COMPLETED"}, request_id=request_id, ip=ip)
    db.flush()
    return s


def miss_session(
    db: Session,
    member: User,
    session_id: uuid.UUID,
    *,
    reschedule_to: date | None = None,
    request_id: str | None = None,
    ip: str | None = None,
) -> dict[str, Any]:
    today = ist_today()
    s = get_own_session(db, member.id, session_id, lock=True)
    if s.status not in ("PLANNED", "RESCHEDULED"):
        raise conflict("INVALID_STATE", f"This session is already {s.status.lower()}.")
    before = s.status
    created: WorkoutSession | None = None
    if reschedule_to is not None:
        if reschedule_to < today:
            raise unprocessable("INVALID_DATE", "Reschedule date cannot be in the past.")
        if reschedule_to > today + timedelta(days=30):
            raise unprocessable("INVALID_DATE", "Sessions can be rescheduled up to 30 days ahead.")
        if reschedule_to == s.planned_date:
            raise unprocessable("INVALID_DATE", "Choose a different date to reschedule this session.")
        s.status = "RESCHEDULED"
        s.notes = (s.notes + " | " if s.notes else "") + f"Rescheduled to {reschedule_to.isoformat()}"
        existing = db.scalar(
            select(WorkoutSession).where(
                WorkoutSession.member_user_id == member.id,
                WorkoutSession.planned_date == reschedule_to,
                WorkoutSession.focus == s.focus,
                WorkoutSession.status.in_(("PLANNED", "RESCHEDULED")),
            )
        )
        if existing is None:
            created = WorkoutSession(
                member_user_id=member.id,
                split_id=s.split_id,
                planned_date=reschedule_to,
                focus=s.focus,
                status="PLANNED",
                notes=f"Rescheduled from {s.planned_date.isoformat()}",
            )
            db.add(created)
            db.flush()
        else:
            created = existing
    else:
        s.status = "MISSED"
    write_audit(
        db,
        member,
        "workouts.session_rescheduled" if reschedule_to else "workouts.session_missed",
        entity_type="workout_session",
        entity_id=s.id,
        before={"status": before},
        after={"status": s.status, "reschedule_to": reschedule_to.isoformat() if reschedule_to else None, "new_session_id": str(created.id) if created else None},
        request_id=request_id,
        ip=ip,
    )
    db.flush()
    return {"session": s, "rescheduled_session": created}
