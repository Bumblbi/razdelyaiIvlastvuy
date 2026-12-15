"""Хранение снимка задачи. Транзакцией управляет вызывающая сторона."""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.analysis import AnalysisInput, Solution, solve
from app.common import ApiError
from app.db import Analysis, Step, utcnow

ACTIVE = ("pending", "running")


def owned(db: Session, owner: int, record_id: str) -> Analysis:
    row = db.scalar(select(Analysis).where(Analysis.id == record_id, Analysis.user_id == owner))
    if not row:
        raise ApiError(404, "not_found", "Решение не найдено.")
    return row


def add(db: Session, owner: int, data: AnalysisInput) -> Analysis:
    status = "pending" if data.mode == "practical" else "completed"
    row = Analysis(
        user_id=owner,
        status=status,
        mode=data.mode,
        rounds=data.rounds,
        groups=data.groups,
        ciphertext=data.ciphertext,
        plaintext=data.plaintext,
        unknown_bits=data.unknown_bits,
        parameters_json=data.model_dump(),
    )
    db.add(row)
    db.flush()
    save(db, row, solve(data, status))
    return row


def save(db: Session, row: Analysis, snapshot: Solution):
    row.status = snapshot.status
    row.result_json = snapshot.model_dump(exclude={"steps", "input"})
    row.execution_time_ms = snapshot.result.execution_time_ms
    if row.status not in ACTIVE:
        row.completed_at = utcnow()
    db.execute(delete(Step).where(Step.analysis_id == row.id))
    db.add_all(
        Step(
            analysis_id=row.id,
            step_number=s.number,
            title=s.title,
            description=s.description,
            formula=s.formula,
            result_json=s.result,
        )
        for s in snapshot.steps
    )


def interrupt(db: Session, row: Analysis, status: str):
    data = AnalysisInput.model_validate(row.parameters_json)
    saved = row.result_json
    counts = [g["checked_keys"] for g in saved["progress"]["groups"]]
    solution = solve(data, status, counts, saved["result"]["candidates"], row.execution_time_ms)
    if status == "failed":
        solution.steps[-1].result = "Задача прервана после сбоя или перезапуска. Повторите запуск."
    save(db, row, solution)
