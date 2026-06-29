"""Global EventBus singleton.

Capabilities import ``get_event_bus()`` to publish events. The Historian
(Phase 3) will subscribe to this same instance. Keeping the bus in its own
module avoids circular imports between capabilities and the historian service.
"""

from __future__ import annotations

from agent.historian.events import EventBus

_bus: EventBus | None = None


def get_event_bus() -> EventBus:
    """Return the process-wide EventBus, creating it on first call."""
    global _bus
    if _bus is None:
        _bus = EventBus()
    return _bus


def reset_event_bus() -> None:
    """Replace the global bus with a fresh instance (for tests)."""
    global _bus
    _bus = EventBus()
