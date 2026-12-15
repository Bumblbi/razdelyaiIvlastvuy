import base64
import json
import secrets
from pathlib import Path
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import repository
from app.analysis import examples
from app.auth import COOKIE, digest
from app.config import Settings
from app.db import Analysis, SessionToken, Step, User, utcnow
from app.main import create_app

API = "/api/v1"
HEADERS = {"X-CSRF-Protection": "1"}
PASSWORD = "Secret_example_123"


@pytest.fixture
def settings(tmp_path):
    return Settings(db_key=secrets.token_hex(32), db_path=tmp_path / "test.db")


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings), headers=HEADERS) as test:
        yield test


def registration(username="Student"):
    return {
        "username": username,
        "password": PASSWORD,
        "password_confirmation": PASSWORD,
        "consent": True,
        "consent_version": "1.0",
    }


def register(client, name="Student"):
    r = client.post(API + "/auth/register", json=registration(name))
    assert r.status_code == 201, r.text
    return client.cookies[COOKIE]


def start(client, data):
    r = client.post(API + "/analysis", json=data)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def wait_for(client, uid, statuses=("completed",), timeout=15):
    until = monotonic() + timeout
    while monotonic() < until:
        response = client.get(f"{API}/analysis/{uid}/status")
        assert response.status_code == 200, response.text
        info = response.json()
        if info["status"] in statuses:
            return info
        assert info["status"] in ("pending", "running"), info
        sleep(0.05)
    pytest.fail("Истекло время ожидания задачи")


def test_openapi_contract(client):
    schema = client.get("/openapi.json").json()
    snapshot = Path(__file__).resolve().parents[1] / "openapi.json"
    assert schema == json.loads(snapshot.read_text(encoding="utf-8"))
    assert API + "/history/{id}/repeat" in schema["paths"]


def test_guest(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/docs").status_code == 200
    assert client.get(API + "/analysis/parameters").json()["rounds"] == list(range(1, 10))
    assert client.get(API + "/privacy").json()["version"] == "1.0"
    assert client.get(API + "/history").status_code == 401
    assert client.post(API + "/analysis", json={}).status_code == 401
    before = monotonic()
    r = client.post(API + "/analysis/estimate", json={})
    assert monotonic() - before < 1
    assert r.status_code == 200, r.text
    assert r.json()["complexity"]["total_keys"] == str(2**128)
    assert r.json()["result"]["executed"] is False
    assert len(r.json()["steps"]) == 8
    for field, invalid in [
        ("rounds", 10),
        ("groups", 3),
        ("ciphertext", "1" * 31),
        ("unknown_bits", 12),
        ("mode", "other"),
    ]:
        r = client.post(API + "/analysis/estimate", json={field: invalid})
        assert r.status_code == 422
        assert r.json()["field"] == field
    demo = client.get(API + "/analysis/examples").json()[1]
    assert client.post(API + "/analysis/estimate", json=demo).status_code == 422
    assert client.post(API + "/analysis", json=demo).status_code == 401


def test_registration_and_session(client):
    for key, invalid in [
        ("password", "short"),
        ("consent", False),
        ("username", "<foo>"),
        ("consent_version", "old"),
        ("password_confirmation", "Wrong" + PASSWORD),
    ]:
        r = client.post(API + "/auth/register", json={**registration(), key: invalid})
        assert r.status_code == 422
        assert r.json()["field"] == key
        assert PASSWORD not in r.text
    token = register(client)
    r = client.post(API + "/auth/register", json=registration("STUDENT"))
    assert r.status_code == 409
    assert client.get(API + "/auth/me").json()["username"] == "Student"
    with Session(client.app.state.engine) as db:
        user = db.scalar(select(User))
        assert user.password_hash.startswith("$argon2id$")
        assert db.scalar(select(SessionToken.token_hash)) == digest(token)
    assert client.post(API + "/auth/logout").status_code == 204
    client.cookies.clear()
    client.cookies.set(COOKIE, token)
    assert client.get(API + "/auth/me").status_code == 401
    client.cookies.clear()
    r = client.post(API + "/auth/login", json={"username": "student", "password": PASSWORD})
    assert r.status_code == 200
    assert "HttpOnly" in r.headers["set-cookie"]
    assert "SameSite=strict" in r.headers["set-cookie"]
    with Session(client.app.state.engine) as db, db.begin():
        db.scalar(select(SessionToken)).expires_at = utcnow()
    assert client.get(API + "/auth/me").status_code == 401


def test_password_and_account(client):
    first = register(client)
    uid = start(client, {})
    client.cookies.clear()
    login = {"username": "Student", "password": PASSWORD}
    client.post(API + "/auth/login", json=login).raise_for_status()
    new = PASSWORD + "abc"
    body = {"current_password": PASSWORD, "new_password": new, "password_confirmation": new}
    assert client.patch(API + "/users/me/password", json=body).status_code == 204
    assert client.get(API + "/auth/me").status_code == 401
    client.cookies.set(COOKIE, first)
    assert client.get(API + "/auth/me").status_code == 401
    client.cookies.clear()
    assert client.post(API + "/auth/login", json=login).status_code == 401
    login["password"] = new
    assert client.post(API + "/auth/login", json=login).status_code == 200
    assert client.get(API + "/analysis/" + uid).status_code == 200
    assert client.delete(API + "/users/me").status_code == 204
    with Session(client.app.state.engine) as db:
        for model in (User, Analysis, Step, SessionToken):
            assert not db.scalar(select(func.count()).select_from(model))


def test_history_and_ownership(client):
    register(client)
    uid = start(client, {"rounds": 2})
    second = start(client, {})
    history = API + "/history"
    r = client.get(history, params={"page_size": 1, "page": 2, "sort": "asc"}).json()
    assert r["total"] == 2 and r["items"][0]["id"] == second
    assert client.get(history + "?mode=theoretical&rounds=2&status=completed").json()["total"] == 1
    path = history + "/" + uid
    detail = client.get(path).json()
    assert detail["created_at"].endswith("Z") and detail["input"]["rounds"] == 2
    export = client.get(path + "/export")
    assert export.json() == detail and "attachment" in export.headers["content-disposition"]
    repeat = client.post(path + "/repeat").json()["id"]
    assert repeat != uid
    assert client.get(history + "/" + repeat).json()["input"] == detail["input"]
    assert client.delete(history + "/" + repeat).status_code == 204
    assert client.get(history + "/" + repeat).status_code == 404
    register(client, "other")
    assert client.get(history).json()["total"] == 0
    analysis = API + "/analysis/" + uid
    for method, url in [
        ("GET", path),
        ("GET", path + "/export"),
        ("GET", analysis),
        ("GET", analysis + "/status"),
        ("POST", analysis + "/cancel"),
        ("POST", path + "/repeat"),
        ("DELETE", path),
    ]:
        assert client.request(method, url).status_code == 404
    assert client.delete(history).status_code == 204
    client.post(
        API + "/auth/login", json={"username": "Student", "password": PASSWORD}
    ).raise_for_status()
    assert client.get(history).json()["total"] == 2
    client.delete(history).raise_for_status()
    assert client.get(history).json()["total"] == 0


def test_examples_practical(client):
    register(client)
    demo = client.get(API + "/analysis/examples").json()[1]
    uid = start(client, demo)
    assert wait_for(client, uid)["progress"]["percent"] == 100
    detail = client.get(API + "/history/" + uid).json()
    assert detail["result"]["candidates"] == [bytes(range(16)).hex().upper()]
    assert detail["result"]["checked_keys"] == 256
    assert detail["result"]["execution_time_ms"] > 0
    assert detail["complexity"]["actual_speedup"] is None
    assert detail["result"]["executed"] is True
    assert len(detail["steps"]) == 8
    assert client.post(f"{API}/analysis/{uid}/cancel").status_code == 409
    other = start(client, {**demo, "ciphertext": "00" * 16})
    wait_for(client, other)
    r = client.get(API + "/analysis/" + other).json()
    assert r["result"]["candidates"] == []
    assert r["steps"][5]["result"] == "Ключ не найден в заданном пространстве поиска"


def test_cancel_limit_and_progress(settings):
    settings.max_jobs = 1
    with TestClient(create_app(settings), headers=HEADERS) as client:
        register(client)
        demo = dict(examples()[1].model_dump(), rounds=9, unknown_bits=16, key_template="0" * 32)
        uid = start(client, demo)
        wait_for(client, uid, ("running",))
        assert client.post(API + "/analysis", json=demo).status_code == 409
        assert client.get("/health").status_code == 200
        register(client, "other")
        assert client.post(API + "/analysis", json=demo).status_code == 429
        client.post(
            API + "/auth/login", json={"username": "Student", "password": PASSWORD}
        ).raise_for_status()
        assert client.post(f"{API}/analysis/{uid}/cancel").status_code == 200
        wait_for(client, uid, ("cancelled",))
        uid2 = start(client, examples()[1].model_dump())
        wait_for(client, uid2)
        wait_for(client, uid, ("cancelled",))


def test_timeout_and_recovery(settings):
    settings.timeout_seconds = 0.001
    with TestClient(create_app(settings), headers=HEADERS) as client:
        token = register(client)
        uid = start(client, examples()[1].model_dump())
        wait_for(client, uid, ("timeout",))
        engine = client.app.state.engine
    with Session(engine) as db, db.begin():
        interrupted = repository.add(db, 1, examples()[1])
        interrupted_id = interrupted.id
    engine.dispose()
    with TestClient(create_app(settings), headers=HEADERS) as client:
        client.cookies.set(COOKIE, token)
        wait_for(client, interrupted_id, ("failed",))
        wait_for(client, uid, ("timeout",))


def test_full_educational_limit_and_queue(client):
    register(client)
    sample = examples()[1]
    data = sample.model_dump()
    for field in ("plaintext", "ciphertext"):
        data[field] = base64.b64encode(bytes.fromhex(data[field])).decode()
    data.update(
        encoding="Base64", groups=8, unknown_bits=16, key_template=sample.key_template[:-4] + "????"
    )
    uid = start(client, data)
    register(client, "Assistant")
    queued = start(client, sample.model_dump())
    wait_for(client, queued)
    client.post(
        API + "/auth/login", json={"username": "Student", "password": PASSWORD}
    ).raise_for_status()
    info = wait_for(client, uid)
    assert info["progress"]["checked_keys"] == 65536
    assert all(g["checked_keys"] == 8192 for g in info["progress"]["groups"])
    solution = client.get(API + "/analysis/" + uid).json()
    assert solution["result"]["candidates"] == [bytes(range(16)).hex().upper()]


def test_missing_secret(monkeypatch):
    monkeypatch.delenv("DB_KEY", raising=False)
    with pytest.raises(RuntimeError, match="DB_KEY"):
        create_app()


def test_security_headers_and_limits(settings):
    settings.production = True
    settings.origins = ("https://lab.invalid",)
    settings.auth_per_minute = 1
    with TestClient(create_app(settings), base_url="https://lab.invalid") as client:
        path = API + "/analysis/estimate"
        assert client.post(path, json={}).status_code == 403
        assert (
            client.post(
                path, json={}, headers={**HEADERS, "Origin": "https://bad.invalid"}
            ).status_code
            == 403
        )
        assert client.post(path, headers=HEADERS, content=b"x" * 17000).status_code == 413
        r = client.post(API + "/auth/register", headers=HEADERS, json=registration())
        assert r.status_code == 201, r.text
        assert "Secure" in r.headers["set-cookie"]
        assert r.headers["cache-control"] == "no-store"
        assert client.post(API + "/auth/login", headers=HEADERS, json={}).status_code == 429
