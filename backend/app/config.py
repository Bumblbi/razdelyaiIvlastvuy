import os
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator


class Settings(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)
    db_path: Path = Path("data/cryptolab.db")
    db_key: SecretStr
    production: bool = False
    origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://localhost:8000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:8000",
    )
    workers: int = Field(2, ge=1, le=8)
    max_jobs: int = Field(8, ge=1, le=100)
    timeout_seconds: float = Field(30, gt=0, le=600)
    requests_per_minute: int = Field(240, ge=1)
    auth_per_minute: int = Field(10, ge=1)

    @model_validator(mode="after")
    def check_origins(self):
        for origin in self.origins:
            url = urlsplit(origin)
            if (
                not url.hostname
                or url.username
                or origin != f"{url.scheme}://{url.netloc}"
                or url.scheme not in ("http", "https")
                or (self.production and url.scheme != "https")
            ):
                raise ValueError(
                    "Укажите разрешённые источники без пути, в production только HTTPS"
                )
        return self

    @classmethod
    def load(cls):
        values = {k: os.environ[k.upper()] for k in cls.model_fields if k.upper() in os.environ}
        if "origins" in values:
            values["origins"] = tuple(item.strip() for item in values["origins"].split(","))
        if not values.get("db_key"):
            raise RuntimeError("Задайте DB_KEY для SQLCipher.")
        return cls(**values)
