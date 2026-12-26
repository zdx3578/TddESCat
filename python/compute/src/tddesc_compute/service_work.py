"""Telemetry belongs only to the current transport envelope."""
from contextvars import ContextVar

measured_work = ContextVar("measured_work", default=None)
