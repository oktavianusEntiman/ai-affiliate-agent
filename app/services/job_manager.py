import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import TypeVar

from app.core.exceptions import AffiliateAgentError, JobExecutionError
from app.core.logging import configure_logging, redact_secrets
from app.core.timezone import now_jakarta_iso
from app.models.enums import JobStatus
from app.models.job import JobExecution
from app.repositories.sheets_repository import SheetsRepository
from app.services.audit_service import AuditService

T = TypeVar("T")


class JobManager:
    """Manages job lifecycle, idempotency, retries, timeouts, and audit trails.

    Delivery semantics & limitations:
    - Within a single Python process, a threading.Lock prevents concurrent runs
      of the same idempotency_key.
    - Across ephemeral GitHub Actions runners backed by Google Sheets, storage
      is NOT transactional. Therefore delivery semantics are best-effort
      at-most-once per runner rather than distributed exactly-once.
    """

    def __init__(
        self,
        *,
        repository: SheetsRepository | None = None,
        audit_service: AuditService | None = None,
        max_retries: int = 3,
        timeout_seconds: float = 120.0,
        log_level: str = "INFO",
    ) -> None:
        self._repository = repository
        self._audit = audit_service or AuditService(log_level=log_level)
        self.max_retries = max_retries
        self.timeout_seconds = timeout_seconds
        self._logger = configure_logging(log_level)
        self._lock = threading.Lock()
        self._active_keys: set[str] = set()
        self._jobs_by_idempotency: dict[str, JobExecution] = {}

    def _load_existing_by_idempotency_key(self, idempotency_key: str) -> JobExecution | None:
        if idempotency_key in self._jobs_by_idempotency:
            return self._jobs_by_idempotency[idempotency_key]

        if self._repository is None:
            return None

        for row in self._repository.list_all("JOB_EXECUTIONS"):
            if str(row.get("idempotency_key", "")) == idempotency_key:
                job = JobExecution.model_validate(row)
                self._jobs_by_idempotency[idempotency_key] = job
                return job
        return None

    def _persist_job(self, job: JobExecution) -> None:
        self._jobs_by_idempotency[job.idempotency_key] = job
        if self._repository is not None:
            self._repository.upsert("JOB_EXECUTIONS", job.model_dump())

    def _execute_with_timeout(self, fn: Callable[[], T], timeout_seconds: float) -> T:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(fn)
            try:
                return future.result(timeout=timeout_seconds)
            except FuturesTimeoutError as exc:
                future.cancel()
                raise JobExecutionError(
                    f"Job exceeded timeout of {timeout_seconds}s",
                    error_code="JOB_TIMEOUT",
                    details={"timeout_seconds": timeout_seconds},
                ) from exc

    def run_job(
        self,
        *,
        job_type: str,
        idempotency_key: str,
        task: Callable[[], T],
        max_retries: int | None = None,
        timeout_seconds: float | None = None,
        actor: str = "system",
    ) -> tuple[JobExecution, T | None]:
        """Run a job with idempotency check, retry limit, timeout, and audit logging."""
        retries_allowed = self.max_retries if max_retries is None else max_retries
        timeout_limit = self.timeout_seconds if timeout_seconds is None else timeout_seconds

        with self._lock:
            existing = self._load_existing_by_idempotency_key(idempotency_key)
            if existing is not None and existing.status == JobStatus.SUCCESS:
                self._audit.record(
                    actor=actor,
                    action="job_skipped_duplicate",
                    resource_type="job",
                    resource_id=existing.job_id,
                    result="SKIPPED",
                    metadata={"idempotency_key": idempotency_key},
                )
                return existing, None

            if idempotency_key in self._active_keys:
                raise JobExecutionError(
                    f"Job with idempotency_key '{idempotency_key}' is already running",
                    error_code="JOB_CONCURRENT_CONFLICT",
                    details={"idempotency_key": idempotency_key},
                )
            self._active_keys.add(idempotency_key)

        job = JobExecution(
            job_id=f"JOB-{uuid.uuid4().hex[:10].upper()}",
            idempotency_key=idempotency_key,
            job_type=job_type,
            execution_id=f"EXEC-{uuid.uuid4().hex[:10].upper()}",
            status=JobStatus.PENDING,
            started_at=now_jakarta_iso(),
        )
        self._persist_job(job)
        started_perf = time.perf_counter()

        try:
            attempt = 0
            while True:
                job.status = JobStatus.RUNNING
                job.retry_count = attempt
                self._persist_job(job)

                try:
                    result = self._execute_with_timeout(task, timeout_limit)
                    job.status = JobStatus.SUCCESS
                    job.completed_at = now_jakarta_iso()
                    job.duration_seconds = round(time.perf_counter() - started_perf, 4)
                    job.error_code = ""
                    job.error_message = ""
                    self._persist_job(job)
                    self._audit.record(
                        actor=actor,
                        action="job_completed",
                        resource_type="job",
                        resource_id=job.job_id,
                        result="SUCCESS",
                        metadata={
                            "job_type": job_type,
                            "idempotency_key": idempotency_key,
                            "retry_count": job.retry_count,
                        },
                    )
                    return job, result
                except AffiliateAgentError as exc:
                    job.error_code = exc.error_code
                    job.error_message = redact_secrets(exc.message)
                except Exception as exc:  # noqa: BLE001
                    job.error_code = "JOB_UNHANDLED_ERROR"
                    job.error_message = redact_secrets(str(exc))

                if attempt >= retries_allowed:
                    job.status = JobStatus.FAILED
                    job.completed_at = now_jakarta_iso()
                    job.duration_seconds = round(time.perf_counter() - started_perf, 4)
                    self._persist_job(job)
                    self._audit.record(
                        actor=actor,
                        action="job_failed",
                        resource_type="job",
                        resource_id=job.job_id,
                        result="FAILED",
                        metadata={
                            "job_type": job_type,
                            "error_code": job.error_code,
                            "retry_count": job.retry_count,
                        },
                    )
                    raise JobExecutionError(
                        f"Job '{job.job_id}' failed after {attempt + 1} attempt(s): "
                        f"{job.error_message}",
                        error_code=job.error_code,
                        details={"job_id": job.job_id, "retry_count": job.retry_count},
                    )

                attempt += 1
                job.status = JobStatus.RETRY
                job.retry_count = attempt
                self._persist_job(job)
        finally:
            with self._lock:
                self._active_keys.discard(idempotency_key)
