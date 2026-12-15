"""Один диспетчер на базу. Очередь хранится в analysis_history."""

import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from threading import Event, Lock, Thread
from time import monotonic

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app import repository
from app.aes import encrypt_block
from app.analysis import AnalysisInput, group_ranges, solve
from app.common import ApiError
from app.config import Settings
from app.db import Analysis


def _init_worker():
    os.environ.pop("DB_KEY", None)


def _batch(data: AnalysisInput, start: int, stop: int) -> list[str]:
    # Only the small synthetic suffix domain from the form is accepted.
    if (
        data.mode != "practical"
        or data.unknown_bits not in (8, 12, 16)
        or not 1 <= data.rounds <= 9
        or not 0 <= start < stop <= 1 << data.unknown_bits
    ):
        raise ValueError("Недопустимый диапазон учебной задачи.")
    plain = data.decode_block(data.plaintext)
    cipher = data.decode_block(data.ciphertext)
    prefix = int(data.key_template, 16)
    matches = []
    for suffix in range(start, stop):
        key = (prefix | suffix).to_bytes(16, "big")
        if encrypt_block(plain, key, data.rounds) == cipher:
            matches.append(key.hex().upper())
    return matches


class Jobs:
    def __init__(self, engine: Engine, settings: Settings):
        self.engine = engine
        self.limit = settings.max_jobs
        self.workers = settings.workers
        self.timeout = settings.timeout_seconds
        self.guard = Lock()
        self.wake = Event()
        self.stop = Event()
        self.thread = Thread(target=self._dispatch, daemon=True)
        self.pool = self._pool()

    def _pool(self):
        return ProcessPoolExecutor(
            self.workers, mp_context=multiprocessing.get_context("spawn"), initializer=_init_worker
        )

    def start(self):
        self._fail_unfinished()
        self.thread.start()

    def close(self):
        self.stop.set()
        self.wake.set()
        self.thread.join()
        self.pool.shutdown(cancel_futures=True)
        self._fail_unfinished()

    def _fail_unfinished(self):
        with Session(self.engine) as db, db.begin():
            for row in db.scalars(select(Analysis).where(Analysis.status.in_(repository.ACTIVE))):
                repository.interrupt(db, row, "failed")

    def submit(self, db: Session, owner: int, data: AnalysisInput) -> Analysis:
        with self.guard:
            if data.mode == "practical":
                active = select(func.count(Analysis.id)).where(
                    Analysis.status.in_(repository.ACTIVE)
                )
                if db.scalar(active.where(Analysis.user_id == owner)):
                    raise ApiError(409, "active_job", "У вас уже есть активная задача.")
                if db.scalar(active) >= self.limit:
                    raise ApiError(429, "queue_full", "Очередь заполнена. Повторите позже.")
            row = repository.add(db, owner, data)
            db.commit()
            if data.mode == "practical":
                self.wake.set()
            return row

    def _dispatch(self):
        while not self.stop.is_set():
            self.wake.wait()
            self.wake.clear()
            while not self.stop.is_set():
                with self.guard, Session(self.engine) as db, db.begin():
                    row = db.scalar(
                        select(Analysis)
                        .where(Analysis.status == "pending")
                        .order_by(Analysis.created_at)
                        .limit(1)
                    )
                    if row is None:
                        break
                    job_id = row.id
                    data = AnalysisInput.model_validate(row.parameters_json)
                    repository.save(db, row, solve(data, "running"))
                try:
                    self._run(job_id, data)
                except Exception as exc:
                    # Do not log worker inputs, keys or tracebacks containing parameters.
                    if isinstance(exc, BrokenProcessPool):
                        self.pool.shutdown(cancel_futures=True)
                        self.pool = self._pool()
                    with self.guard, Session(self.engine) as db, db.begin():
                        row = db.get(Analysis, job_id)
                        if row and row.status == "running":
                            repository.interrupt(db, row, "failed")

    def _run(self, job_id: str, data: AnalysisInput):
        ranges = group_ranges(data.unknown_bits, data.groups)
        width = ranges[0][1]
        counts = [0] * data.groups
        matches = []
        start = last_save = monotonic()
        # Bound outstanding work so cancellation never leaves a full search in the pool.
        chunks = (
            (i, lo + offset, min(hi, lo + offset + 512))
            for offset in range(0, width, 512)
            for i, (lo, hi) in enumerate(ranges)
        )
        while not self.stop.is_set():
            batch = []
            for _ in range(self.workers):
                part = next(chunks, None)
                if part is None:
                    break
                i, lo, hi = part
                batch.append((i, hi - lo, self.pool.submit(_batch, data, lo, hi)))
            remaining = max(0, self.timeout - (monotonic() - start))
            done, pending = wait([f for _, _, f in batch], timeout=remaining)
            for i, n, future in batch:
                if future in done:
                    matches.extend(future.result())
                    counts[i] += n
                else:
                    future.cancel()
            now = monotonic()
            status = "running"
            if pending or now - start >= self.timeout:
                status = "timeout"
            elif sum(counts) == 1 << data.unknown_bits:
                status = "completed"
            if status == "running" and now - last_save < 0.1:
                continue
            with self.guard, Session(self.engine) as db, db.begin():
                row = db.get(Analysis, job_id)
                if row is None or row.status != "running":
                    return
                snapshot = solve(
                    data, status, counts, sorted(matches), round((now - start) * 1000, 3)
                )
                repository.save(db, row, snapshot)
            if status != "running":
                return
            last_save = now
