"""Workout splits, exercise library and session tracking (rule-based, not medical advice)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from rg_db.models import Exercise, WorkoutPlanItem, WorkoutSession, WorkoutSplit
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..common import write_audit
from ..db import get_db
from ..deps import AuthContext, client_ip, request_id, require_member
from ..errors import unprocessable
from ..serializers import session_out, split_out
from ..services import workouts as svc

router = APIRouter(tags=["workouts"])


@router.get("/me/exercises")
def list_exercises(ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    rows = db.scalars(select(Exercise).where(Exercise.active.is_(True)).order_by(Exercise.muscle_group, Exercise.name)).all()
    groups: dict[str, list[dict[str, Any]]] = {}
    for e in rows:
        groups.setdefault(e.muscle_group, []).append({"id": str(e.id), "name": e.name, "muscle_group": e.muscle_group, "equipment": e.equipment, "instructions": e.instructions})
    return {"data": [{"id": str(e.id), "name": e.name, "muscle_group": e.muscle_group, "equipment": e.equipment, "instructions": e.instructions} for e in rows], "groups": groups}


def _split_payload(sp: WorkoutSplit, items: list[WorkoutPlanItem]) -> dict[str, Any]:
    return split_out(sp, items)


@router.get("/me/workouts/splits")
def my_splits(ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    pairs = svc.list_splits(db, ctx.user.id)
    return {"data": [_split_payload(sp, items) for sp, items in pairs], "disclaimer": svc.DISCLAIMER}


class GenerateBody(BaseModel):
    available_days: list[int] = Field(min_length=1, max_length=7)
    days_per_week: int | None = Field(default=None, ge=1, le=7)
    avoid_consecutive_muscles: bool = True


@router.post("/me/workouts/splits/generate", status_code=201)
def generate_split(body: GenerateBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    result = svc.generate_split(
        db,
        ctx.user,
        available_days=body.available_days,
        days_per_week=body.days_per_week,
        avoid_consecutive=body.avoid_consecutive_muscles,
        request_id=request_id(request),
        ip=client_ip(request),
    )
    return {
        "split": _split_payload(result["split"], result["items"]),
        "rules_applied": result["rules_applied"],
        "disclaimer": result["disclaimer"],
        "sessions_created": result["sessions_created"],
    }


class CustomExercise(BaseModel):
    exercise_id: uuid.UUID | None = None
    exercise_name: str | None = Field(default=None, max_length=120)
    sets: int = Field(default=3, ge=1, le=10)
    reps: str = Field(default="8-12", max_length=20)


class CustomDay(BaseModel):
    weekday: int = Field(ge=0, le=6)
    focus: str = Field(min_length=2, max_length=60)
    exercises: list[CustomExercise] = Field(default_factory=list, max_length=20)


class CustomSplitBody(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    days: list[CustomDay] = Field(min_length=1, max_length=7)


@router.post("/me/workouts/splits", status_code=201)
def create_custom_split(body: CustomSplitBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    weekdays = [d.weekday for d in body.days]
    if len(set(weekdays)) != len(weekdays):
        raise unprocessable("DUPLICATE_DAY", "Each weekday can appear only once in a split.")
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    for old in db.scalars(select(WorkoutSplit).where(WorkoutSplit.member_user_id == ctx.user.id, WorkoutSplit.active.is_(True))).all():
        old.active = False
    sp = WorkoutSplit(
        member_user_id=ctx.user.id,
        name=body.name.strip(),
        days_per_week=len(body.days),
        available_days=sorted(weekdays),
        rules_note="Custom split created by member. Rule-based planning aid only; not medical advice.",
        active=True,
    )
    db.add(sp)
    db.flush()
    for day in sorted(body.days, key=lambda d: d.weekday):
        for idx, ex in enumerate(day.exercises):
            resolved: Exercise | None = None
            if ex.exercise_id is not None:
                resolved = db.get(Exercise, ex.exercise_id)
                if resolved is None or not resolved.active:
                    raise unprocessable("INVALID_EXERCISE", "One of the selected exercises no longer exists.")
            name = (ex.exercise_name or (resolved.name if resolved else "")).strip()
            if not name:
                raise unprocessable("EXERCISE_REQUIRED", "Choose an exercise for each row.")
            db.add(
                WorkoutPlanItem(
                    split_id=sp.id,
                    day_of_week=day.weekday,
                    focus=day.focus.strip().upper(),
                    exercise_name=name,
                    muscle_group=resolved.muscle_group if resolved else "OTHER",
                    sets=ex.sets,
                    reps=ex.reps.strip(),
                    sort_order=idx,
                )
            )
    db.flush()
    today = __import__("app.timeutil", fromlist=["ist_today"]).ist_today()
    db.execute(delete(WorkoutSession).where(WorkoutSession.member_user_id == ctx.user.id, WorkoutSession.planned_date >= today, WorkoutSession.status == "PLANNED"))
    schedule = {d.weekday: d.focus.strip().upper() for d in body.days}
    svc._create_sessions_for_range(db, ctx.user.id, sp.id, schedule, today, today + __import__("datetime").timedelta(days=6))
    items = list(db.scalars(select(WorkoutPlanItem).where(WorkoutPlanItem.split_id == sp.id).order_by(WorkoutPlanItem.day_of_week, WorkoutPlanItem.sort_order)).all())
    write_audit(db, ctx.user, "workouts.custom_split_created", entity_type="workout_split", entity_id=sp.id, after={"name": sp.name, "days": sorted(weekdays)}, request_id=request_id(request), ip=client_ip(request))
    return {"split": _split_payload(sp, items), "rules_applied": [f"Days: {', '.join(day_names[d] for d in sorted(weekdays))}"], "disclaimer": svc.DISCLAIMER}


class SplitPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    active: bool | None = None


@router.patch("/me/workouts/splits/{split_id}")
def patch_split(split_id: uuid.UUID, body: SplitPatch, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    sp, items = svc.get_own_split(db, ctx.user.id, split_id)
    if body.name is not None:
        sp.name = body.name.strip()
    if body.active is True:
        for old in db.scalars(select(WorkoutSplit).where(WorkoutSplit.member_user_id == ctx.user.id, WorkoutSplit.active.is_(True), WorkoutSplit.id != sp.id)).all():
            old.active = False
        sp.active = True
        svc.ensure_upcoming_sessions(db, ctx.user.id, days=7)
    elif body.active is False:
        sp.active = False
    db.flush()
    return _split_payload(sp, items)


@router.delete("/me/workouts/splits/{split_id}", status_code=204)
def delete_split(split_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> Response:
    svc.delete_split(db, ctx.user, split_id, request_id=request_id(request), ip=client_ip(request))
    return Response(status_code=204)


@router.get("/me/workouts/sessions")
def my_sessions(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    ctx: AuthContext = Depends(require_member),
    db: Session = Depends(get_db, scope="function"),
) -> dict[str, Any]:
    rows = svc.list_sessions(db, ctx.user.id, date_from=date_from, date_to=date_to)
    counts = {"planned": 0, "completed": 0, "missed": 0, "rescheduled": 0}
    for r in rows:
        counts[r.status.lower()] = counts.get(r.status.lower(), 0) + 1
    return {"data": [session_out(r) for r in rows], "counts": counts, "disclaimer": svc.DISCLAIMER}


class CompleteBody(BaseModel):
    notes: str | None = Field(default=None, max_length=500)


@router.post("/me/workouts/sessions/{session_id}/complete")
def complete_session(session_id: uuid.UUID, body: CompleteBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    ws = svc.complete_session(db, ctx.user, session_id, notes=body.notes, request_id=request_id(request), ip=client_ip(request))
    return {"session": session_out(ws)}


class MissBody(BaseModel):
    reschedule_to: date | None = None


@router.post("/me/workouts/sessions/{session_id}/miss")
def miss_session(session_id: uuid.UUID, body: MissBody, request: Request, ctx: AuthContext = Depends(require_member), db: Session = Depends(get_db, scope="function")) -> dict[str, Any]:
    result = svc.miss_session(db, ctx.user, session_id, reschedule_to=body.reschedule_to, request_id=request_id(request), ip=client_ip(request))
    return {"session": session_out(result["session"]), "rescheduled_session": session_out(result["rescheduled_session"]) if result["rescheduled_session"] else None}
