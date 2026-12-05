"""Consistency of writes when several users / requests work on the same data."""

import io

import pandas as pd
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.api import model, transactions
from backend.api.admin import router as admin_router
from backend.api.database import commit_or_conflict, get_db
from backend.api.referential import router as referential_router
from backend.api.transactions import router as transactions_router

PORTFOLIO = {"name": "Core", "start_date": "2024-01-01"}


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    model.Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False)

    with TestingSession() as db:
        db.add(model.Assets(symbol="CW8.PA", isin="FR0010315770", name="Amundi MSCI World", currency="EUR", fees=0.0038))
        db.commit()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app = FastAPI()
    app.include_router(admin_router)
    app.include_router(transactions_router)
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c


# --- Optimistic locking over HTTP: two users edit the same portfolio -----------------

def test_update_based_on_a_stale_read_is_refused(client):
    pid = client.post("/admin/portfolio", json=PORTFOLIO).json()["id"]
    alice = client.get(f"/admin/portfolio/{pid}").json()
    bob = client.get(f"/admin/portfolio/{pid}").json()

    resp = client.put(f"/admin/portfolio/{pid}", json={**bob, "description": "Bob's note"})
    assert resp.status_code == 200

    # Alice still holds version 1: her full replacement would erase Bob's description
    resp = client.put(f"/admin/portfolio/{pid}", json={**alice, "name": "Core EU"})
    assert resp.status_code == 409

    current = client.get(f"/admin/portfolio/{pid}").json()
    assert current["description"] == "Bob's note"
    assert current["name"] == "Core"

    # After reloading, her update goes through
    resp = client.put(f"/admin/portfolio/{pid}", json={**current, "name": "Core EU"})
    assert resp.status_code == 200
    assert resp.json() | {"version": None} == {**current, "name": "Core EU", "version": None}
    assert resp.json()["version"] == current["version"] + 1


def test_update_requires_the_version(client):
    pid = client.post("/admin/portfolio", json=PORTFOLIO).json()["id"]
    assert client.put(f"/admin/portfolio/{pid}", json=PORTFOLIO).status_code == 422


def test_delete_checks_the_version_when_given(client):
    pid = client.post("/admin/portfolio", json=PORTFOLIO).json()["id"]
    client.put(f"/admin/portfolio/{pid}", json={**PORTFOLIO, "description": "edited", "version": 1})

    assert client.delete(f"/admin/portfolio/{pid}", params={"version": 1}).status_code == 409
    assert client.get(f"/admin/portfolio/{pid}").status_code == 200
    assert client.delete(f"/admin/portfolio/{pid}", params={"version": 2}).status_code == 200


# --- Concurrent change between a request's read and its write -------------------------

def test_change_committed_between_read_and_write_gives_409(tmp_path):
    # A file database: each session gets its own connection, as with PostgreSQL
    engine = create_engine(f"sqlite:///{tmp_path / 'kitt.db'}")
    model.Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        db.add(model.Portfolio(name="Core", start_date=pd.Timestamp("2024-01-01").date()))
        db.commit()

    with Session() as request_a, Session() as request_b:
        portfolio_a = request_a.get(model.Portfolio, 1)  # request A reads version 1

        request_b.get(model.Portfolio, 1).description = "B"  # request B updates meanwhile
        commit_or_conflict(request_b)

        portfolio_a.description = "A"
        with pytest.raises(HTTPException) as exc:
            commit_or_conflict(request_a)  # UPDATE ... WHERE version = 1 matches no row
        assert exc.value.status_code == 409

    with Session() as db:
        assert db.get(model.Portfolio, 1).description == "B"


# --- Positions view releases its DB connection before calling Yahoo --------------------

def test_positions_view_works_on_detached_objects(client, monkeypatch):
    def fake_prices(symbols):
        return {"CW8.PA": 500.0}, {}, None

    monkeypatch.setattr(transactions, "_fetch_last_prices", fake_prices)
    pid = client.post("/admin/portfolio", json=PORTFOLIO).json()["id"]
    tx = {"symbol": "CW8.PA", "date": "2024-02-01", "side": "BUY", "quantity": 2, "price": 400.0}
    client.post(f"/portfolios/{pid}/transactions", json=tx)

    resp = client.get(f"/portfolios/{pid}/positions-view")

    assert resp.status_code == 200
    (row,) = resp.json()["rows"]
    assert row["name"] == "Amundi MSCI World"  # asset read after the session was closed
    assert row["market_value"] == pytest.approx(1000.0)
    assert row["estimated_ter_cost_annual"] == pytest.approx(3.8)


# --- Excel upsert: one row per symbol, in a stable order ------------------------------

class _RecordingSession:
    """Stands in for a session: keeps the executed statement, commits nothing."""

    def __init__(self):
        self.statement = None

    def execute(self, statement):
        self.statement = statement

        class _Result:
            rowcount = 0

        return _Result()

    def commit(self):
        pass


def test_upload_dedupes_and_sorts_symbols():
    session = _RecordingSession()
    app = FastAPI()
    app.include_router(referential_router)
    app.dependency_overrides[get_db] = lambda: session

    buffer = io.BytesIO()
    pd.DataFrame({"symbol": ["ZZZ", "AAA", "ZZZ"], "name": ["old", "a", "new"]}).to_excel(buffer, index=False)
    files = {"file": ("assets.xlsx", buffer.getvalue(), "application/octet-stream")}

    resp = TestClient(app).post("/referential/upload-excel", files=files)

    assert resp.status_code == 200
    params = session.statement.compile(dialect=postgresql.dialect()).params
    rows = [(params[f"symbol_m{i}"], params[f"name_m{i}"]) for i in range(2)]
    assert rows == [("AAA", "a"), ("ZZZ", "new")]
    assert "symbol_m2" not in params
