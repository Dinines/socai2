"""Explicit lifecycle policy; no implicit environment or database fallback."""
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from .baseline_store import StoreError


@dataclass(frozen=True)
class AnalysisTaskPolicy:
    retry_limit: int
    retry_delay_seconds: int
    automatic_window_seconds: int
    incident_check_interval_seconds: int
    case_check_interval_seconds: int
    default_limit: int
    max_limit: int
    incident_initial_wait_seconds: int = 0
    incident_initial_urgent_severities: tuple[str, ...] = ()

    def __post_init__(self):
        values = asdict(self)
        wait = values.pop("incident_initial_wait_seconds")
        urgent = values.pop("incident_initial_urgent_severities")
        if (not isinstance(urgent, (list, tuple))
                or any(v not in ("info", "low", "medium", "high", "critical") for v in urgent)
                or len(urgent) != len(set(urgent)) or type(wait) is not int or wait < 0):
            raise ValueError("invalid incident initial wait policy")
        object.__setattr__(self, "incident_initial_urgent_severities", tuple(urgent))
        if (any(type(v) is not int or v < 0 for v in values.values())
                or any(values[k] == 0 for k in values if k not in {"retry_limit", "retry_delay_seconds"})
                or wait >= min(self.incident_check_interval_seconds, self.automatic_window_seconds)
                or self.default_limit > self.max_limit):
            raise ValueError("invalid analysis task policy")

    def validate_incident_deadline(self, *deadlines):
        if self.incident_initial_wait_seconds >= min(deadlines):
            raise ValueError("initial wait must be shorter than incident processing limits")

    @classmethod
    def load(cls):
        try:
            path = Path(os.environ["SOCAI2_ANALYSIS_TASKS_CONFIG_FILE"])
            if not path.is_absolute():
                raise ValueError("explicit absolute profile path required")
            return cls(**json.loads(path.read_text()))
        except (KeyError, OSError, ValueError, TypeError):
            raise StoreError("service_unavailable", 503) from None

    def page_size(self, requested):
        value = self.default_limit if requested is None else requested
        if type(value) is not int or not 1 <= value <= self.max_limit:
            raise StoreError("invalid_input", 422)
        return value
