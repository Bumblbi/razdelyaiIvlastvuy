from typing import Annotated

from fastapi import Depends, Header, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session


class Problem(BaseModel):
    code: str
    message: str
    field: str | None = None


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, field: str | None = None):
        self.status = status
        self.problem = Problem(code=code, message=message, field=field)


def session(request: Request):
    with Session(request.app.state.engine, expire_on_commit=False) as db:
        yield db


DB = Annotated[Session, Depends(session)]


def csrf(
    x_csrf_protection: Annotated[
        str, Header(description="Для изменяющих запросов передайте значение 1.", examples=["1"])
    ],
):
    # A non-simple header requires a preflight. Cross-origin access is allowlisted.
    if x_csrf_protection != "1":
        raise ApiError(403, "csrf", "Требуется заголовок X-CSRF-Protection со значением 1.")


WRITE = [Depends(csrf)]
