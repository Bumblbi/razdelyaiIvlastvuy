from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete, func, select

from app import repository
from app.analysis import AnalysisInput, Mode, Progress, Solution, Status, examples, solve
from app.auth import Owner
from app.common import DB, WRITE, ApiError
from app.db import Analysis, Step

router = APIRouter(tags=["Расчёты и история"])


class Options(BaseModel):
    algorithm: Literal["AES-128"] = "AES-128"
    key_size: int = 128
    block_size: int = 128
    rounds: list[int] = list(range(1, 10))
    groups: list[int] = [2, 4, 8]
    unknown_bits: list[int] = [8, 12, 16]
    encodings: list[str] = ["HEX", "Base64"]
    modes: list[Mode] = ["theoretical", "practical"]
    defaults: AnalysisInput = AnalysisInput()
    default_unknown_bits: int = 8
    warning: str = (
        "Используйте только учебные данные. Входные блоки и результаты сохраняются в истории."
    )


class Created(BaseModel):
    id: UUID
    status: Status


class Snapshot(Created):
    progress: Progress
    execution_time_ms: float | None


class Detail(Solution):
    id: UUID
    created_at: datetime
    completed_at: datetime | None


class Summary(Created):
    created_at: datetime
    completed_at: datetime | None
    algorithm: str
    mode: Mode
    rounds: int
    groups: int
    unknown_bits: int | None
    execution_time_ms: float | None


class Page(BaseModel):
    items: list[Summary]
    total: int
    page: int
    page_size: int


def dates(row: Analysis):
    return {
        "created_at": row.created_at.replace(tzinfo=UTC),
        "completed_at": row.completed_at.replace(tzinfo=UTC) if row.completed_at else None,
    }


@router.get("/analysis/parameters")
def parameters() -> Options:
    return Options()


@router.get("/analysis/examples")
def get_examples() -> list[AnalysisInput]:
    return examples()


@router.post("/analysis/estimate", dependencies=WRITE)
def estimate(data: AnalysisInput) -> Solution:
    if data.mode != "theoretical":
        raise ApiError(
            422, "theory_only", "Для практической задачи используйте POST /analysis.", "mode"
        )
    return solve(data, "completed")


@router.post("/analysis", dependencies=WRITE, status_code=201)
def create(data: AnalysisInput, request: Request, db: DB, user: Owner) -> Created:
    row = request.app.state.jobs.submit(db, user.id, data)
    return Created(id=row.id, status=row.status)


@router.get("/analysis/{id}/status")
def status(id: UUID, db: DB, user: Owner) -> Snapshot:
    row = repository.owned(db, user.id, str(id))
    return Snapshot(
        id=id,
        status=row.status,
        progress=row.result_json["progress"],
        execution_time_ms=row.execution_time_ms,
    )


@router.post("/analysis/{id}/cancel", dependencies=WRITE)
def cancel(id: UUID, request: Request, db: DB, user: Owner) -> Created:
    with request.app.state.jobs.guard:
        row = repository.owned(db, user.id, str(id))
        if row.status not in repository.ACTIVE:
            raise ApiError(409, "job_finished", "Эта задача уже завершена.")
        repository.interrupt(db, row, "cancelled")
        db.commit()
    return Created(id=id, status=row.status)


@router.get("/history")
def history(
    db: DB,
    user: Owner,
    page: int = Query(1, ge=1, le=1_000_000),
    page_size: int = Query(20, ge=1, le=100),
    sort: Literal["asc", "desc"] = "desc",
    rounds: int | None = Query(None, ge=1, le=9),
    mode: Mode | None = None,
    status: Status | None = None,
) -> Page:
    conditions = [Analysis.user_id == user.id]
    for column, value in (
        (Analysis.rounds, rounds),
        (Analysis.mode, mode),
        (Analysis.status, status),
    ):
        if value is not None:
            conditions.append(column == value)
    total = db.scalar(select(func.count(Analysis.id)).where(*conditions))
    order = Analysis.created_at.desc() if sort == "desc" else Analysis.created_at.asc()
    rows = db.scalars(
        select(Analysis)
        .where(*conditions)
        .order_by(order, Analysis.id)
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    items = [
        Summary(
            id=row.id,
            status=row.status,
            algorithm=row.algorithm,
            mode=row.mode,
            rounds=row.rounds,
            groups=row.groups,
            unknown_bits=row.unknown_bits,
            execution_time_ms=row.execution_time_ms,
            **dates(row),
        )
        for row in rows
    ]
    return Page(items=items, total=total, page=page, page_size=page_size)


@router.get("/analysis/{id}")
@router.get("/history/{id}")
def detail(id: UUID, db: DB, user: Owner) -> Detail:
    # One snapshot, even when the dispatcher updates steps during polling.
    pairs = db.execute(
        select(Analysis, Step)
        .join(Step)
        .where(Analysis.id == str(id), Analysis.user_id == user.id)
        .order_by(Step.step_number)
    ).all()
    if not pairs:
        raise ApiError(404, "not_found", "Решение не найдено.")
    row = pairs[0][0]
    steps = [
        {
            "number": s.step_number,
            "title": s.title,
            "description": s.description,
            "formula": s.formula,
            "result": s.result_json,
        }
        for _, s in pairs
    ]
    return Detail(id=id, input=row.parameters_json, steps=steps, **dates(row), **row.result_json)


@router.post("/history/{id}/repeat", dependencies=WRITE, status_code=201)
def repeat(id: UUID, request: Request, db: DB, user: Owner) -> Created:
    row = repository.owned(db, user.id, str(id))
    return create(AnalysisInput.model_validate(row.parameters_json), request, db, user)


@router.get("/history/{id}/export")
def export(id: UUID, response: Response, db: DB, user: Owner) -> Detail:
    response.headers["Content-Disposition"] = f'attachment; filename="cryptolab-{id}.json"'
    return detail(id, db, user)


@router.delete("/history/{id}", dependencies=WRITE, status_code=204)
def remove(id: UUID, request: Request, db: DB, user: Owner):
    with request.app.state.jobs.guard:
        db.delete(repository.owned(db, user.id, str(id)))
        db.commit()


@router.delete("/history", dependencies=WRITE, status_code=204)
def clear(request: Request, db: DB, user: Owner):
    with request.app.state.jobs.guard:
        db.execute(delete(Analysis).where(Analysis.user_id == user.id))
        db.commit()
