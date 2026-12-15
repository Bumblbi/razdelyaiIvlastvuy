"""Inputs and exact cost model for the educational AES-128 simulator."""

import base64
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from app.aes import encrypt_block

Mode = Literal["theoretical", "practical"]
Status = Literal["pending", "running", "completed", "failed", "cancelled", "timeout"]
Encoding = Literal["HEX", "Base64"]


def _decode(value: str, encoding: Encoding) -> bytes:
    if encoding == "HEX":
        if not re.fullmatch(r"[a-fA-F0-9]{32}", value):
            raise ValueError("Ожидается 32 шестнадцатеричных символа")
        return bytes.fromhex(value)
    try:
        block = base64.b64decode(value, validate=True)
    except ValueError:
        raise ValueError("Некорректная строка Base64") from None
    if len(block) != 16 or base64.b64encode(block).decode() != value:
        raise ValueError("Ожидается блок из 16 байт в формате Base64")
    return block


class AnalysisInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, validate_default=True)

    mode: Mode = "theoretical"
    rounds: int = Field(default=4, ge=1, le=9)
    groups: Literal[2, 4, 8] = 4
    encoding: Encoding = "HEX"
    unknown_bits: Literal[8, 12, 16] | None = None
    ciphertext: str | None = Field(default=None, max_length=32)
    plaintext: str | None = Field(default=None, max_length=32)
    key_template: str | None = Field(
        default=None,
        max_length=32,
        description="32 HEX-символа. Младшие неизвестные разряды замените нулями или знаками ?.",
    )

    @field_validator("groups", "unknown_bits", mode="before")
    @classmethod
    def integer_only(cls, value):
        if value is not None and type(value) is not int:
            raise ValueError("Ожидается целое число")
        return value

    @field_validator("unknown_bits")
    @classmethod
    def unknown_count(cls, value: int | None, info: ValidationInfo) -> int | None:
        if info.data.get("mode") == "practical":
            return value or 8
        if value is not None:
            raise ValueError("Неизвестные биты задаются только в практическом режиме")
        return None

    @field_validator("ciphertext", "plaintext", "key_template")
    @classmethod
    def normalize(cls, value: str | None, info: ValidationInfo) -> str | None:
        practical = info.data.get("mode") == "practical"
        if value is None:
            if practical:
                raise ValueError("Обязательное поле для практического режима")
            return None
        if not practical and info.field_name != "ciphertext":
            raise ValueError("Поле доступно только в практическом режиме")
        if info.field_name == "key_template":
            n = (info.data.get("unknown_bits") or 8) // 4
            prefix, suffix = value[:-n], value[-n:]
            if len(value) != 32 or not re.fullmatch(r"[a-fA-F0-9]+", prefix):
                raise ValueError("Шаблон должен содержать 32 позиции с известным HEX-префиксом")
            if suffix not in ("0" * n, "?" * n):
                raise ValueError(f"В конце шаблона укажите {n} нулей или знаков вопроса")
            return prefix.upper() + "0" * n
        encoding = info.data.get("encoding", "HEX")
        block = _decode(value, encoding)
        return block.hex().upper() if encoding == "HEX" else value

    def decode_block(self, value: str) -> bytes:
        return _decode(value, self.encoding)


class Parameters(BaseModel):
    rounds: int
    groups: int
    key_size: Literal[128] = 128
    block_size: Literal[128] = 128
    unknown_bits: int | None


class Complexity(BaseModel):
    total_keys: str
    keys_per_group: str
    full_complexity: str
    group_complexity: str
    ideal_speedup: int
    actual_speedup: float | None = None


class Step(BaseModel):
    number: int
    title: str
    description: str
    formula: str | None
    result: str


class Result(BaseModel):
    executed: bool
    candidates: list[str]
    checked_keys: int | None
    execution_time_ms: float | None


class GroupProgress(BaseModel):
    number: int
    start: str
    end_exclusive: str
    status: Status | None
    checked_keys: int | None
    percent: float | None
    matched: bool


class Progress(BaseModel):
    groups: list[GroupProgress]
    checked_keys: int | None
    percent: float | None


class Solution(BaseModel):
    mode: Mode
    status: Status
    algorithm: Literal["AES-128"] = "AES-128"
    input: AnalysisInput
    parameters: Parameters
    complexity: Complexity
    steps: list[Step]
    result: Result
    progress: Progress


def group_ranges(bits: int, groups: int) -> list[tuple[int, int]]:
    """Half-open intervals of unknown suffixes, or whole keys in theory."""
    width = (1 << bits) // groups
    return [(i * width, (i + 1) * width) for i in range(groups)]


def _progress(
    data: AnalysisInput, status: Status, counts: list[int], matches: list[str]
) -> Progress:
    bits = data.unknown_bits or 128
    ranges = group_ranges(bits, data.groups)
    width = ranges[0][1]
    practical = data.mode == "practical"
    matched = {(int(key, 16) % (1 << bits)) // width for key in matches}
    groups = []
    for i, (start, end) in enumerate(ranges):
        n = counts[i]
        state = status
        if n == width:
            state = "completed"
        elif status == "running" and n == 0:
            state = "pending"
        groups.append(
            GroupProgress(
                number=i + 1,
                start=str(start),
                end_exclusive=str(end),
                status=state if practical else None,
                matched=i in matched,
                checked_keys=n if practical else None,
                percent=100 * n / width if practical else None,
            )
        )
    return Progress(
        groups=groups,
        checked_keys=sum(counts) if practical else None,
        percent=100 * sum(counts) / (1 << bits) if practical else None,
    )


_STATUS_TEXT = {
    "pending": "Задача ожидает запуска",
    "running": "Идёт проверка",
    "completed": "Проверка завершена",
    "cancelled": "Задача отменена",
    "timeout": "Истекло время выполнения",
    "failed": "Выполнение прервано",
}


def solve(
    data: AnalysisInput,
    status: Status,
    checked: list[int] | None = None,
    candidates: list[str] | None = None,
    elapsed_ms: float | None = None,
) -> Solution:
    """Describe a snapshot. Only the worker supplies observed metrics."""
    r, k, bits = data.rounds, data.groups, data.unknown_bits or 128
    total = 1 << bits
    width, work = total // k, total * r
    practical = data.mode == "practical"
    counts = checked if practical and checked is not None else [0] * k
    matches = (candidates or []) if practical else []
    progress = _progress(data, status, counts, matches)

    mode = "Теоретический режим"
    processing = "Проверки не запускались."
    merged = "Совпадения не проверялись."
    conclusion = "Разбиение сохраняет суммарную работу. Получена только теоретическая оценка."
    if practical:
        mode = f"Практический режим, b = {bits}"
        processing = f"{_STATUS_TEXT[status]}. Проверено {sum(counts)} из {total}."
        merged = "Итог поиска пока не установлен."
        if matches:
            merged = "Совпадения по заданной паре блоков — " + ", ".join(matches)
        elif status == "completed":
            merged = "Ключ не найден в заданном пространстве поиска"
        conclusion = (
            processing + " Результат относится только к учебному шаблону и одной паре блоков."
        )

    steps = [
        Step(
            number=1,
            title="Входные данные",
            description=f"{mode}. Размер ключа и блока AES-128 равен 128 битам.",
            formula=f"r = {r}, k = {k}",
            result=(f"Открытый блок — {data.plaintext}. " if practical else "")
            + f"Шифротекст — {data.ciphertext or 'не задан'}. Формат — {data.encoding}.",
        ),
        Step(
            number=2,
            title="Пространство поиска",
            description="Каждый неизвестный бит принимает одно из двух значений.",
            formula=f"N = 2^{bits}",
            result=str(total),
        ),
        Step(
            number=3,
            title="Разделение",
            description="Группы равны по размеру и не пересекаются.",
            formula=f"N / k = {total} / {k}",
            result=f"Размер группы — {width}.",
        ),
        Step(
            number=4,
            title="Сложность",
            description="Один раунд принят за единицу работы. Подготовка ключей и сравнение блоков исключены.",
            formula=f"W = {r} × {total} = {work}, W / k = {work} / {k}",
            result=f"Объём работы на группу — {work // k}.",
        ),
        Step(
            number=5,
            title="Обработка групп",
            description="Число групп может отличаться от числа исполнителей.",
            formula=None,
            result=processing,
        ),
        Step(
            number=6,
            title="Объединение",
            description="Кандидат подходит, если шифрование открытого блока даёт заданный шифротекст.",
            formula=None,
            result=merged,
        ),
        Step(
            number=7,
            title="Сравнение",
            description="Идеальная оценка предполагает одновременную работу одинаковых исполнителей.",
            formula=f"S = W / (W / k) = {k}",
            result=f"Идеальное ускорение ×{k}. Нет сопоставимых замеров для фактического ускорения.",
        ),
        Step(
            number=8,
            title="Вывод",
            description="Уменьшение числа раундов не меняет длину ключа AES-128.",
            formula=None,
            result=conclusion,
        ),
    ]
    return Solution(
        mode=data.mode,
        status=status,
        input=data,
        parameters=Parameters(rounds=r, groups=k, unknown_bits=data.unknown_bits),
        complexity=Complexity(
            total_keys=str(total),
            keys_per_group=str(width),
            full_complexity=str(work),
            group_complexity=str(work // k),
            ideal_speedup=k,
        ),
        steps=steps,
        progress=progress,
        result=Result(
            executed=practical and (status == "running" or sum(counts) > 0),
            candidates=matches,
            checked_keys=progress.checked_keys,
            execution_time_ms=elapsed_ms if practical else None,
        ),
    )


def examples() -> list[AnalysisInput]:
    block = bytes.fromhex("00112233445566778899AABBCCDDEEFF")
    key = bytes(range(16))
    return [
        AnalysisInput(),
        AnalysisInput(
            mode="practical",
            rounds=4,
            unknown_bits=8,
            plaintext=block.hex(),
            ciphertext=encrypt_block(block, key, 4).hex(),
            key_template=key[:-1].hex() + "??",
        ),
    ]
