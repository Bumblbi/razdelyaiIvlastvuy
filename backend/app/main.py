from contextlib import asynccontextmanager
from time import monotonic

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException

from app import auth, history
from app.common import DB, ApiError, Problem
from app.config import Settings
from app.db import make_engine, migrate
from app.jobs import Jobs

PREFIX = "/api/v1"
LIMIT = 16 * 1024


def problem(status: int, code: str, message: str, field: str | None = None):
    return JSONResponse(
        Problem(code=code, message=message, field=field).model_dump(), status_code=status
    )


def invalid_input(request: Request, exc: RequestValidationError):
    # Never echo the input, untrusted parameter names, passwords or validation context.
    error = exc.errors()[0]
    if error["loc"] == ("header", "x-csrf-protection"):
        return problem(403, "csrf", "Требуется заголовок X-CSRF-Protection со значением 1.")
    field = error["loc"][-1] if error["loc"] else None
    if not isinstance(field, str) or error["type"] == "extra_forbidden":
        field = None
    messages = {
        "username": "Логин должен содержать 3–30 латинских букв, цифр или знаков подчёркивания.",
        "password": "Длина пароля от 12 до 128 символов.",
        "new_password": "Длина пароля от 12 до 128 символов.",
        "password_confirmation": "Повторите пароль.",
        "rounds": "Укажите от 1 до 9 раундов.",
        "groups": "Выберите 2, 4 или 8 групп.",
        "unknown_bits": "Допустимы 8, 12 или 16 неизвестных бит.",
        "encoding": "Выберите HEX или Base64.",
        "mode": "Выберите theoretical или practical.",
    }
    message = messages.get(field, "Проверьте параметры запроса.")
    if error["type"] == "missing":
        message = "Обязательное поле."
    elif error["type"] == "value_error":
        message = error["msg"].removeprefix("Value error, ")
    return problem(422, "validation_error", message, field)


class RateLimit:
    def __init__(self):
        self.window = 0
        self.counts = {}

    def exceeded(self, request: Request, settings: Settings):
        minute = int(monotonic() // 60)
        if self.window != minute:
            self.window = minute
            self.counts.clear()
        ip = request.client.host if request.client else "local"
        path = request.url.path.rstrip("/")
        keys = [(ip, settings.requests_per_minute)]
        if path in {
            PREFIX + "/auth/login",
            PREFIX + "/auth/register",
            PREFIX + "/users/me/password",
        }:
            keys.append((ip + ":auth", settings.auth_per_minute))
        for key, limit in keys:
            self.counts[key] = self.counts.get(key, 0) + 1
            if self.counts[key] > limit:
                return True
        return False


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings.load()

    @asynccontextmanager
    async def lifespan(app):
        engine = make_engine(config.db_path, config.db_key.get_secret_value())
        try:
            migrate(engine)
            app.state.engine = engine
            jobs = app.state.jobs = Jobs(engine, config)
            jobs.start()
            try:
                yield
            finally:
                jobs.close()
        finally:
            engine.dispose()

    app = FastAPI(
        title="КриптоЛаб",
        version="1.0",
        lifespan=lifespan,
        description="Только учебные данные. Для POST, PATCH и DELETE нужен X-CSRF-Protection: 1.",
    )
    app.state.settings = config
    rate = RateLimit()
    app.add_exception_handler(RequestValidationError, invalid_input)

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        return JSONResponse(exc.problem.model_dump(), status_code=exc.status)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        return problem(
            exc.status_code,
            "http_error",
            {
                404: "Маршрут не найден.",
                405: "Метод не поддерживается.",
            }.get(exc.status_code, "Некорректный запрос."),
        )

    @app.middleware("http")
    async def protect(request: Request, call_next):
        origin = request.headers.get("origin")
        length = request.headers.get("content-length", "0")
        if config.production and request.url.scheme != "https" and request.url.path != "/health":
            response = problem(403, "https_required", "Используйте HTTPS.")
        elif origin and origin not in config.origins:
            response = problem(403, "origin", "Источник не разрешён.")
        elif rate.exceeded(request, config):
            response = problem(429, "rate_limit", "Слишком много запросов. Повторите через минуту.")
        elif (
            "transfer-encoding" in request.headers
            or not length.isdecimal()
            or len(length) > 8
            or int(length) > LIMIT
        ):
            response = problem(413, "body_limit", "Допускается до 16 КиБ без потоковой передачи.")
        else:
            try:
                response = await call_next(request)
            except Exception:
                # Do not let the ASGI server dump request or SQL context into logs.
                response = problem(500, "internal_error", "Ошибка сервера.")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        if request.url.path.startswith(PREFIX):
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; frame-ancestors 'none'"
            )
        if config.production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Protection"],
        expose_headers=["Content-Disposition"],
    )

    @app.get("/health")
    def health(db: DB):
        db.execute(text("SELECT 1"))
        if not app.state.jobs.thread.is_alive():
            raise ApiError(503, "queue_offline", "Диспетчер задач недоступен.")
        return {"status": "ok"}

    errors = {status: {"model": Problem} for status in (401, 403, 404, 409, 413, 422, 429, 500)}
    for router in (auth.router, history.router):
        app.include_router(router, prefix=PREFIX, responses=errors)
    return app
