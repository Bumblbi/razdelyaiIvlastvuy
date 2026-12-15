import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from threading import BoundedSemaphore
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from argon2.low_level import Type
from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import APIKeyCookie
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictBool
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app.common import DB, WRITE, ApiError
from app.db import SessionToken, User, utcnow

router = APIRouter(tags=["Профиль"])
COOKIE = "cryptolab_session"
LIFETIME = timedelta(days=1)
POLICY = "1.0"
hasher = PasswordHasher(type=Type.ID, memory_cost=65536, time_cost=3, parallelism=2)
hash_slots = BoundedSemaphore(2)
cookie = APIKeyCookie(name=COOKIE, auto_error=False)
Password = Annotated[SecretStr, Field(min_length=12, max_length=128)]


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=r"^[a-zA-Z0-9_]{3,30}$")
    password: Password


class Register(Login):
    password_confirmation: Password
    consent: StrictBool
    consent_version: str


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: Password
    new_password: Password
    password_confirmation: Password


class Profile(BaseModel):
    username: str
    consent_version: str
    consent_at: datetime


class Privacy(BaseModel):
    version: str
    text: str


@router.get("/privacy")
def privacy() -> Privacy:
    return Privacy(
        version=POLICY,
        text=(
            "Проект политики для учебного стенда. Используйте псевдоним и только учебные блоки. "
            "Для входа и сохранения решений сервер хранит логин, хеш пароля, дату и версию согласия, "
            "параметры, блоки, шаблоны, найденные варианты и результаты в зашифрованной базе. "
            "Идентификатор сессии хранится в cookie до суток, его хеш на сервере удаляется при "
            "выходе или после истечения срока при следующем входе. Историю можно экспортировать "
            "по записям в JSON и удалять. Данные профиля хранятся до удаления аккаунта. Для отзыва "
            "согласия удалите аккаунт, вместе с ним удаляются история и сессии из рабочей базы. "
            "Резервные копии администратор должен удалять в течение 30 дней."
        ),
    )


def profile(user: User) -> Profile:
    return Profile(
        username=user.username,
        consent_version=user.consent_version,
        consent_at=user.consent_at.replace(tzinfo=UTC),
    )


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def current_user(db: DB, token: Annotated[str | None, Depends(cookie)]) -> User:
    if token:
        user = db.scalar(
            select(User)
            .join(SessionToken)
            .where(SessionToken.token_hash == digest(token), SessionToken.expires_at > utcnow())
        )
        if user:
            return user
    raise ApiError(401, "unauthorized", "Войдите в аккаунт.")


Owner = Annotated[User, Depends(current_user)]


def matching(password: SecretStr, confirmation: SecretStr):
    if password != confirmation:
        raise ApiError(422, "password_mismatch", "Пароли не совпадают.", "password_confirmation")


def verify(password_hash: str, password: SecretStr):
    try:
        hasher.verify(password_hash, password.get_secret_value())
    except VerifyMismatchError:
        raise ApiError(401, "invalid_credentials", "Неверный логин или пароль.") from None


def issue_session(request: Request, response: Response, db: DB, user: User) -> Profile:
    token = secrets.token_urlsafe(32)
    previous = request.cookies.get(COOKIE, "")
    db.execute(
        delete(SessionToken).where(
            (SessionToken.expires_at <= utcnow()) | (SessionToken.token_hash == digest(previous))
        )
    )
    # Recheck under the SQLite write lock. A concurrent password change
    # must not leave a valid new session based on the previous password.
    if db.scalar(select(User.password_hash).where(User.id == user.id)) != user.password_hash:
        raise ApiError(401, "credentials_changed", "Данные аккаунта изменились. Войдите заново.")
    db.add(SessionToken(user_id=user.id, token_hash=digest(token), expires_at=utcnow() + LIFETIME))
    db.commit()
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(LIFETIME.total_seconds()),
        secure=request.app.state.settings.production,
        httponly=True,
        samesite="strict",
        path="/",
    )
    return profile(user)


@router.post("/auth/register", dependencies=WRITE, status_code=201)
def register(body: Register, request: Request, response: Response, db: DB) -> Profile:
    matching(body.password, body.password_confirmation)
    if not body.consent or body.consent_version != POLICY:
        raise ApiError(
            422,
            "consent_required",
            "Примите действующую версию политики.",
            "consent" if not body.consent else "consent_version",
        )
    with hash_slots:
        password_hash = hasher.hash(body.password.get_secret_value())
    user = User(username=body.username, password_hash=password_hash, consent_version=POLICY)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        raise ApiError(409, "username_taken", "Логин занят.", "username") from None
    return issue_session(request, response, db, user)


@router.post("/auth/login", dependencies=WRITE)
def login(body: Login, request: Request, response: Response, db: DB) -> Profile:
    user = db.scalar(select(User).where(User.username == body.username))
    with hash_slots:
        if not user:
            hasher.hash(body.password.get_secret_value())
            raise ApiError(401, "invalid_credentials", "Неверный логин или пароль.")
        verify(user.password_hash, body.password)
    return issue_session(request, response, db, user)


@router.get("/auth/me")
def me(user: Owner) -> Profile:
    return profile(user)


@router.post("/auth/logout", dependencies=WRITE, status_code=204)
def logout(user: Owner, request: Request, response: Response, db: DB):
    db.execute(
        delete(SessionToken).where(SessionToken.token_hash == digest(request.cookies[COOKIE]))
    )
    db.commit()
    response.delete_cookie(COOKIE)


@router.patch("/users/me/password", dependencies=WRITE, status_code=204)
def change_password(body: PasswordChange, user: Owner, response: Response, db: DB):
    matching(body.new_password, body.password_confirmation)
    with hash_slots:
        verify(user.password_hash, body.current_password)
        new_hash = hasher.hash(body.new_password.get_secret_value())
    changed = db.execute(
        update(User)
        .where(User.id == user.id, User.password_hash == user.password_hash)
        .values(password_hash=new_hash)
    )
    if not changed.rowcount:
        raise ApiError(401, "credentials_changed", "Данные аккаунта изменились. Войдите заново.")
    db.execute(delete(SessionToken).where(SessionToken.user_id == user.id))
    db.commit()
    response.delete_cookie(COOKIE)


@router.delete("/users/me", dependencies=WRITE, status_code=204)
def delete_user(user: Owner, request: Request, response: Response, db: DB):
    with request.app.state.jobs.guard:
        db.delete(user)
        db.commit()
    response.delete_cookie(COOKIE)
