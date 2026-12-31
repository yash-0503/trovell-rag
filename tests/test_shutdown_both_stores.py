import sqlite3
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from trovell import main, worker
from trovell.job_store import JobStore


@pytest.fixture
def api(monkeypatch, tmp_path):
    embedder = MagicMock()
    embedder.dimension = 8
    db = MagicMock()
    jobs = JobStore(db_path=str(tmp_path / "jobs.db"))
    monkeypatch.setattr(main, "embedder", embedder)
    monkeypatch.setattr(main, "db", db)
    monkeypatch.setattr(main, "job_store", jobs)
    yield db, jobs
    jobs.close()


def assert_closed(jobs):
    with pytest.raises(sqlite3.ProgrammingError):
        jobs._conn.execute("SELECT 1")


def test_api_shutdown_closes_both_stores(api):
    db, jobs = api
    with TestClient(main.app):
        pass
    db.close.assert_called_once_with()
    assert_closed(jobs)


def test_api_shutdown_closes_jobs_if_vector_store_fails(api):
    db, jobs = api
    db.close.side_effect = RuntimeError("vector close failed")
    with TestClient(main.app):
        pass
    assert_closed(jobs)


def test_api_shutdown_still_stops_preview_pool_if_jobs_fail(api, monkeypatch):
    db, jobs = api
    broken = MagicMock()
    broken.close.side_effect = RuntimeError("job close failed")
    monkeypatch.setattr(main, "job_store", broken)
    executor = MagicMock()
    with TestClient(main.app):
        monkeypatch.setattr(main, "_preview_executor", executor)
    db.close.assert_called_once_with()
    executor.shutdown.assert_called_once_with(wait=False)


def test_api_restart_reopens_the_job_store(api):
    _, jobs = api
    with TestClient(main.app):
        pass
    with TestClient(main.app):
        assert jobs._conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0
    assert_closed(jobs)


@pytest.fixture
def worker_stores(monkeypatch):
    db = MagicMock()
    jobs = MagicMock()
    embedder = MagicMock()
    monkeypatch.setattr(worker, "_build_parser_and_ocr", lambda: (MagicMock(), None, None))
    monkeypatch.setattr(worker, "_build_embedder", lambda: embedder)
    monkeypatch.setattr(worker, "_build_db", lambda: db)
    monkeypatch.setattr(worker, "_build_job_store", lambda: jobs)
    monkeypatch.setattr(worker, "_shutdown", True)
    return db, jobs, embedder


@pytest.mark.parametrize("case", ["normal", "db unhealthy", "embedder unhealthy", "exception"])
def test_worker_exit_closes_both_stores(worker_stores, case):
    db, jobs, embedder = worker_stores
    if case == "db unhealthy":
        db.health.return_value = False
    elif case == "embedder unhealthy":
        embedder.health.return_value = False
    elif case == "exception":
        db.ensure_collection.side_effect = RuntimeError("startup failed")

    if case == "exception":
        with pytest.raises(RuntimeError, match="startup failed"):
            worker.main()
    else:
        assert worker.main() == (0 if case == "normal" else 1)
    jobs.close.assert_called_once_with()
    db.close.assert_called_once_with()


def test_worker_closes_vector_store_if_job_store_close_fails(worker_stores):
    db, jobs, _ = worker_stores
    jobs.close.side_effect = RuntimeError("job close failed")
    with pytest.raises(RuntimeError, match="job close failed"):
        worker.main()
    db.close.assert_called_once_with()


def test_worker_closes_vector_store_if_job_store_cannot_open(worker_stores, monkeypatch):
    db, _, _ = worker_stores

    def fail():
        raise RuntimeError("cannot open jobs")

    monkeypatch.setattr(worker, "_build_job_store", fail)
    with pytest.raises(RuntimeError, match="cannot open jobs"):
        worker.main()
    db.close.assert_called_once_with()
