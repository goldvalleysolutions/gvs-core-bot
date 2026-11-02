"""In-process scheduler for bot ``jobs`` (contract: ``core.sdk.jobs``)."""

from core.jobs.runner import JobRunner, as_jobs

__all__ = ["JobRunner", "as_jobs"]
