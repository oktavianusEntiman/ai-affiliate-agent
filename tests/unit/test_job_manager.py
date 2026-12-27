import threading
import time
from typing import Any

import pytest

from app.core.exceptions import JobExecutionError
from app.models.enums import JobStatus
from app.services.audit_service import AuditService
from app.services.job_manager import JobManager


class _FakeSheetsRepo:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {"JOB_EXECUTIONS": [], "AUDIT_LOG": []}

    def list_all(self, worksheet_name: str) -> list[dict[str, Any]]:
        return list(self.tables.get(worksheet_name, []))

    def insert_unique(self, worksheet_name: str, row: dict[str, Any]) -> None:
        self.tables.setdefault(worksheet_name, []).append(dict(row))

    def upsert(self, worksheet_name: str, row: dict[str, Any]) -> str:
        table = self.tables.setdefault(worksheet_name, [])
        pk = "job_id" if worksheet_name == "JOB_EXECUTIONS" else "audit_id"
        for idx, existing in enumerate(table):
            if existing.get(pk) == row.get(pk):
                table[idx] = dict(row)
                return "UPDATED"
        table.append(dict(row))
        return "INSERTED"


def test_duplicate_job_skipped_by_idempotency_key() -> None:
    repo = _FakeSheetsRepo()
    audit = AuditService(repository=repo)  # type: ignore[arg-type]
    manager = JobManager(repository=repo, audit_service=audit)  # type: ignore[arg-type]

    calls = 0

    def _work() -> str:
        nonlocal calls
        calls += 1
        return "ok"

    job1, res1 = manager.run_job(job_type="health_check", idempotency_key="idem-1", task=_work)
    assert job1.status == JobStatus.SUCCESS
    assert res1 == "ok"

    # Simulate fresh runner recovery with no local in-memory state
    recovered_manager = JobManager(repository=repo, audit_service=audit)  # type: ignore[arg-type]
    job2, res2 = recovered_manager.run_job(
        job_type="health_check", idempotency_key="idem-1", task=_work
    )
    assert job2.job_id == job1.job_id
    assert res2 is None
    assert calls == 1


def test_retry_exhaustion_marks_failed() -> None:
    manager = JobManager(max_retries=2)
    attempts = 0

    def _always_fail() -> None:
        nonlocal attempts
        attempts += 1
        raise RuntimeError("boom token=supersecret")

    with pytest.raises(JobExecutionError) as exc_info:
        manager.run_job(job_type="sync", idempotency_key="idem-fail", task=_always_fail)

    assert attempts == 3
    assert "supersecret" not in str(exc_info.value)


def test_job_timeout_raises_timeout_code() -> None:
    manager = JobManager(max_retries=0, timeout_seconds=0.1)

    def _slow() -> str:
        time.sleep(0.5)
        return "late"

    with pytest.raises(JobExecutionError) as exc_info:
        manager.run_job(job_type="slow_job", idempotency_key="idem-slow", task=_slow)

    assert exc_info.value.error_code == "JOB_TIMEOUT"


def test_concurrent_execution_conflict() -> None:
    manager = JobManager(max_retries=0, timeout_seconds=2.0)
    started = threading.Event()
    release = threading.Event()
    errors: list[Exception] = []

    def _blocking() -> str:
        started.set()
        release.wait(timeout=2.0)
        return "done"

    def _first() -> None:
        manager.run_job(job_type="long", idempotency_key="idem-race", task=_blocking)

    def _second() -> None:
        try:
            manager.run_job(job_type="long", idempotency_key="idem-race", task=lambda: "dup")
        except JobExecutionError as exc:
            errors.append(exc)

    t1 = threading.Thread(target=_first)
    t1.start()
    started.wait(timeout=1.0)

    t2 = threading.Thread(target=_second)
    t2.start()
    t2.join()

    release.set()
    t1.join()

    assert len(errors) == 1
    assert errors[0].error_code == "JOB_CONCURRENT_CONFLICT"  # type: ignore[attr-defined]
