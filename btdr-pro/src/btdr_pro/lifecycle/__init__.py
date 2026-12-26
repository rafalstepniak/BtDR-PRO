"""BtDR-PRO lifecycle management module."""

from btdr_pro.lifecycle.detect_stale_decisions import detect_stale_decisions
from btdr_pro.lifecycle.supersede_record import (
    LifecycleTransitionError,
    supersede_record,
    validate_transition,
)
from btdr_pro.lifecycle.sync_frontmatter import sync_frontmatter

__all__ = [
    "LifecycleTransitionError",
    "detect_stale_decisions",
    "supersede_record",
    "sync_frontmatter",
    "validate_transition",
]
