"""Read-only Fusion comparison and the pure rules shared with ingestion."""

from .decision import decide_membership
from .policy import MembershipPolicy
from .snapshot import Snapshot, capture_snapshot

__all__ = ["MembershipPolicy", "Snapshot", "capture_snapshot", "decide_membership"]
